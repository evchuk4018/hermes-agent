"""Register authenticated Stalker history/run routes BEFORE the static catch-all.

The caller supplies the authenticated principal, fixed Hermes transport and
server-side admission/model selection. No default authentication or model.
"""
import asyncio
import json
from contextlib import suppress

from aiohttp import web

from gateway.stalker_history import Conflict, Missing
from gateway.stalker_lifecycle import Runs, TERMINAL
from gateway.stalker_session_remote import NotDispatched, RemoteError


def view(row):
    return {'id':row['id'], 'sessionId':row['thread'], 'requestId':row['request'],
            'prompt':row['prompt'], 'afterMessageId':str(row['baseline']),
            'usage':json.loads(row['usage_json']) if row['usage_json'] else None,
            'status':row['status'], 'revision':row['revision'], 'text':row['output']}


def thread(row):
    return {'id':row['id'], 'mode':row['mode'], 'title':row['title'], 'readId':row['read_id']}


def _pins(lock):
    return (lock.get('_runtimeProvider') or lock['provider'],lock.get('_runtimeModel') or lock['model'])


def _confirmed(runtime, expected):
    return isinstance(runtime,dict) and runtime.get('model_lock')=='confirmed' and (
        runtime.get('provider'),runtime.get('model'))==tuple(expected)


class Engine:
    def __init__(self, history, summarize=None):
        self.history, self.runs, self.summarize = history, Runs(history), summarize
        self.tasks, self.stops = {}, {}
        self.on_stop = None

    async def provision(self, remote, owner, mode):
        row = await asyncio.to_thread(self.history.allocate, owner, mode)
        if row['state'] != 'ready':
            await remote.create(row['id'])
            row = await asyncio.to_thread(self.history.mark_ready, owner, row['id'])
        return thread(row)

    async def start(self, remote, owner, sid, request, text, lock, *, preflight=None):
        if not isinstance(lock,dict) or not lock.get('model') or not lock.get('provider') or lock.get('require_model_lock') is not True:
            raise ValueError('A confirmed, server-selected model route is required')
        route = json.dumps([lock['provider'], lock['model'], *_pins(lock)], separators=(',', ':'))
        baseline = await remote.baseline(sid)
        if preflight is not None:
            await preflight()
        row, new = await asyncio.to_thread(self.runs.reserve, owner, sid, request, text, route, baseline)
        if new:
            rid = row['id']
            task = asyncio.create_task(self.consume(remote, owner, rid, sid, text, lock, preflight=preflight))
            self.tasks[rid] = task
            task.add_done_callback(lambda _: self.tasks.pop(rid, None))
        return view(row)

    async def consume(self, remote, owner, rid, sid, text, lock, *, preflight=None):
        try:
            bound = await asyncio.to_thread(self.history.require, owner, sid)
            scope = {'owner':owner, 'run_id':rid, 'session_id':sid, 'mode':bound['mode']}
            if preflight is not None:
                try:
                    await preflight()
                except (Missing, Conflict, ValueError):
                    # No upstream invocation occurred.
                    raise NotDispatched(409) from None
            async for name,event in remote.stream(sid, text, lock, scope=scope):
                # The first authoritative runtime observation must agree with
                # Hermes' locked-session contract, never trust user fields.
                if name == 'assistant.completed':
                    runtime = event.get('runtime') or {}
                    if not _confirmed(runtime, _pins(lock)):
                        await asyncio.to_thread(self.runs.update, owner, rid, status='failed', output='')
                        return
                summary = (self.summarize(event.get('runtime'), event.get('usage'), cost=event.get('cost'))
                           if self.summarize and name=='run.completed' else None)
                await asyncio.to_thread(self.runs.ingest, owner, rid, name, event, usage=summary)
            row = await asyncio.to_thread(self.runs.get, owner, rid)
            if row['status'] not in TERMINAL:
                await self.reconcile(remote, owner, rid)
        except asyncio.CancelledError:
            raise
        except NotDispatched:
            await asyncio.to_thread(self.runs.update, owner, rid, status='failed')
        except (RemoteError, Conflict, ValueError, KeyError, TypeError, OSError):
            # Lost receipt ≠ failed execution. Read-only reconciliation only.
            await self.reconcile(remote, owner, rid)

    async def reconcile(self, remote, owner, rid):
        row = await asyncio.to_thread(self.runs.get, owner, rid)
        if row['status'] in TERMINAL:
            return row
        if row['upstream']:
            try:
                status = await remote.status(row['upstream'])
            except RemoteError as exc:
                # 404 can follow Hermes restart/status expiry, not necessarily
                # failed execution. Never infer a successful run from its text.
                if exc.status == 404:
                    await asyncio.to_thread(self.runs.update, owner, rid, status='interrupted')
                elif row['status'] != 'uncertain':
                    await asyncio.to_thread(self.runs.update, owner, rid, status='uncertain')
            else:
                if status.get('session_id') == row['thread'] and status.get('run_id') == row['upstream']:
                    value = status.get('status')
                    if value=='completed' and not _confirmed(status.get('runtime'), json.loads(row['route_id'])[-2:]):
                        await asyncio.to_thread(self.runs.update, owner, rid, status='interrupted', output='')
                    elif value in TERMINAL:
                        await asyncio.to_thread(self.runs.update, owner, rid, status=value,
                                                output=status.get('output') if value=='completed' else None)
                    elif value in ('queued','running','stopping'):
                        if row['status'] != 'uncertain':
                            await asyncio.to_thread(self.runs.update, owner, rid, status='uncertain')
        elif row['status'] != 'uncertain':
            await asyncio.to_thread(self.runs.update, owner, rid, status='uncertain')
        return await asyncio.to_thread(self.runs.get, owner, rid)

    async def snapshot(self, remote, owner, rid):
        row = await asyncio.to_thread(self.runs.get, owner, rid)
        if rid not in self.tasks and row['status'] not in TERMINAL:
            row = await self.reconcile(remote, owner, rid)
        return view(row)

    async def stop(self, remote, owner, rid):
        row = await asyncio.to_thread(self.runs.get, owner, rid)
        if row['status'] in TERMINAL:
            return view(row)
        if not row['upstream'] and rid not in self.tasks:
            raise Conflict('No stop target; inspect history before retrying')
        if self.on_stop is not None:
            await asyncio.to_thread(self.on_stop, owner, rid)
        await asyncio.to_thread(self.runs.update, owner, rid, status='stopping')
        if rid not in self.stops:
            async def send():
                # Run ID arrives before Hermes registers its interruptible agent.
                for _ in range(40):
                    current = await asyncio.to_thread(self.runs.get, owner, rid)
                    if current['status'] in TERMINAL:
                        return
                    if current['upstream']:
                        try:
                            await remote.stop(current['upstream'])
                        except RemoteError as exc:
                            if exc.status != 404:
                                break
                        else:
                            return
                    await asyncio.sleep(.25)
                await asyncio.to_thread(self.runs.update, owner, rid, status='uncertain')
            obj = asyncio.create_task(send())
            self.stops[rid] = obj
            obj.add_done_callback(lambda _: self.stops.pop(rid, None))
        return view(await asyncio.to_thread(self.runs.get, owner, rid))

    async def close(self):
        tasks = [*self.tasks.values(), *self.stops.values()]
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)


def register(app, history, remote_for, admit, *, summarize=None, recall=None):
    """admit(request, authorized_thread, route_id) -> awaitable frozen lock fields."""
    engine = Engine(history, summarize)
    async def cleanup(_app):
        await engine.close()
    app.on_cleanup.append(cleanup)

    def route(method, path):
        def wrap(fn):
            async def handle(req):
                if not req.get('owner'):
                    raise web.HTTPUnauthorized()
                try:
                    return await fn(req, req['owner'], remote_for(req))
                except Missing:
                    return web.json_response({'error':'not_found'}, status=404)
                except Conflict:
                    return web.json_response({'error':'conflict'}, status=409)
                except RemoteError:
                    return web.json_response({'error':'gateway_unavailable'}, status=503)
                except (ValueError, TypeError, KeyError, UnicodeError):
                    return web.json_response({'error':'invalid_request'}, status=400)
            app.router.add_route(method, '/api/stalker'+path, handle)
            return fn
        return wrap

    async def json_body(req, required, optional=()):
        if req.content_type != 'application/json':
            raise ValueError()
        body = await req.json()
        if not isinstance(body,dict) or not set(required)<=body.keys() or body.keys()-set(required)-set(optional):
            raise ValueError()
        return body

    @route('POST','/agent')
    async def agent(req, owner, remote):
        return web.json_response(await engine.provision(remote, owner, 'agent'))

    @route('POST','/chats')
    async def create(req, owner, remote):
        return web.json_response(await engine.provision(remote, owner, 'chat'), status=201)

    @route('GET','/chats')
    async def index(req, owner, remote):
        raw = req.query.get('before')
        cursor = json.loads(raw) if raw else None
        if cursor is not None and (not isinstance(cursor,list) or len(cursor)!=2 or
                                   not str(cursor[0]).isdigit() or not isinstance(cursor[1],str)):
            raise ValueError()
        page, cursor = await asyncio.to_thread(history.chats, owner, req.query.get('q',''),
                                               int(req.query.get('limit','30')), cursor)
        return web.json_response({'chats':[{**thread(row),'updated':row['updated']} for row in page],'next':cursor})

    @route('PATCH','/chats/{sid}')
    async def title(req, owner, remote):
        data = await json_body(req, ['title'])
        await asyncio.to_thread(history.title, owner, req.match_info['sid'], data['title'])
        return web.json_response({'updated':True})

    @route('DELETE','/chats/{sid}')
    async def delete(req, owner, remote):
        sid = req.match_info['sid']
        data = await json_body(req, ['confirm'])
        if data['confirm'] != sid:
            raise Conflict('Explicit confirmation required')
        await asyncio.to_thread(engine.runs.delete_chat, owner, sid)
        await remote.remove(sid)
        await asyncio.to_thread(engine.runs.finish_delete, owner, sid)
        return web.json_response({'deleted':True})

    @route('GET','/sessions/{sid}/messages')
    async def messages(req, owner, remote):
        sid = req.match_info['sid']
        await asyncio.to_thread(history.require, owner, sid)
        offset,limit = int(req.query.get('offset','0')),int(req.query.get('limit','50'))
        if not 0<=offset<=1_000_000 or not 1<=limit<=100:
            raise ValueError()
        page = await remote.messages(sid, offset, limit)
        with history.db() as db:
            row = db.execute('SELECT r.*,t.prompt FROM stalker_runs r JOIN stalker_text t ON r.id=t.turn AND r.thread=t.thread WHERE r.owner=? AND r.thread=? ORDER BY r.rowid DESC LIMIT 1',
                             (owner,sid)).fetchone()
        if row:
            page['latestRun'] = view(row)
        return web.json_response(page)

    @route('PATCH','/sessions/{sid}/read')
    async def read(req, owner, remote):
        data = await json_body(req, ['messageId'])
        await asyncio.to_thread(history.read, owner, req.match_info['sid'], data['messageId'])
        return web.json_response({'updated':True})

    @route('POST','/sessions/{sid}/runs')
    async def start(req, owner, remote):
        sid = req.match_info['sid']
        row = await asyncio.to_thread(history.require, owner, sid)
        data = await json_body(req, ['text','requestId'], ['routeId','recall'])
        text = data['text']
        if 'recall' in data:
            if recall is None:
                raise web.HTTPServiceUnavailable(reason="Recall is unavailable")
            if row['mode'] != 'agent':
                raise Missing()
            text = await asyncio.to_thread(recall.selected_prompt, owner, sid, text, data['recall'])
        seen = await asyncio.to_thread(engine.runs.receipt, owner, sid, data['requestId'], text,data.get('routeId'))
        if seen:
            return web.json_response(view(seen),status=202)
        # Browser may specify only an operator-approved catalog ID; tool policy
        # is applied by admission on the server, never via client instructions.
        lock = await admit(req, row, data.get('routeId'))
        preflight = None
        if 'recall' in data:
            async def preflight():
                # Admission and baseline can await: revalidate at reservation
                # and again immediately before native dispatch.
                checked = await asyncio.to_thread(recall.selected_prompt, owner, sid, data['text'], data['recall'])
                if checked != text:
                    raise Conflict('Recall evidence changed')
        return web.json_response(await engine.start(remote, owner, sid, data['requestId'], text, lock,
                                                    preflight=preflight),status=202)

    @route('GET','/runs/{rid}')
    async def get(req, owner, remote):
        return web.json_response(await engine.snapshot(remote, owner, req.match_info['rid']))

    @route('POST','/runs/{rid}/stop')
    async def stop(req, owner, remote):
        return web.json_response(await engine.stop(remote, owner, req.match_info['rid']))

    @route('GET','/runs/{rid}/events')
    async def subscribe(req, owner, remote):
        rid = req.match_info['rid']
        current = await engine.snapshot(remote, owner, rid)
        response = web.StreamResponse(headers={'Content-Type':'text/event-stream','Cache-Control':'no-store',
                                              'X-Accel-Buffering':'no','Vary':'Authorization'})
        await response.prepare(req)
        # Snapshots replace, not append; on reconnect/out-of-order arrival the
        # client accepts only a higher revision for this exact session/run.
        with suppress(ConnectionError, BrokenPipeError):
            revision = -1
            ticks = 0
            while True:
                if current['revision'] != revision:
                    revision = current['revision']
                    await response.write(f"id: {revision}\ndata: {json.dumps(current)}\n\n".encode())
                if current['status'] in TERMINAL or current['status']=='uncertain':
                    break
                await asyncio.sleep(.12)
                ticks += 1
                if ticks % 150 == 0:
                    await response.write(b': keepalive\n\n')
                current = await engine.snapshot(remote, owner, rid)
        return response
    return engine
