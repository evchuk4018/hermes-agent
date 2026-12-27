"""Behavior of the authenticated edge with the actual Hermes HTTP handlers and DB.

The provider's run method alone is deterministic; no network provider, account,
tool execution or homelab is used.
"""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from gateway.config import PlatformConfig
from gateway.platforms.api_server import APIServerAdapter
from gateway.stalker_history import History, Conflict, Missing
from gateway.stalker_lifecycle import Runs
from gateway.stalker_routes import register
from gateway.stalker_session_remote import SessionRemote
from hermes_state import SessionDB
from tests.gateway.test_session_api import _create_session_app


KEY = 'local-only-test-credential-key'
LOCK = {'provider':'nous','model':'test/local','require_model_lock':True}


@asynccontextmanager
async def pair(tmp_path, generate, *, recall_enabled=False):
    db = SessionDB(tmp_path/'state.db')
    adapter = APIServerAdapter(PlatformConfig(enabled=True, extra={'key':KEY}))
    adapter._session_db = db
    adapter._resolve_route = lambda _: None
    async def run(**kwargs):
        assert kwargs['confirmed_runtime_lock'] is True
        return await generate(adapter, db, kwargs)
    adapter._run_agent = run
    upstream = _create_session_app(adapter)
    upstream.router.add_get('/v1/runs/{run_id}',adapter._handle_get_run)
    upstream.router.add_post('/v1/runs/{run_id}/stop',adapter._handle_stop_run)
    try:
        async with TestServer(upstream) as server, aiohttp.ClientSession(trust_env=False) as http:
            config = SimpleNamespace(upstream=str(server.make_url('')).rstrip('/'),key=KEY,timeout=10)
            remote = SessionRemote(SimpleNamespace(http=http, config=config))
            @web.middleware
            async def test_auth(req, handler):
                if req.headers.get('Authorization') not in ('Bearer a','Bearer b'):
                    raise web.HTTPUnauthorized()
                req['owner'] = req.headers['Authorization'][-1]
                return await handler(req)
            async def admit(req, row, selected):
                assert row['owner'] == req['owner'] and not selected
                return LOCK
            app = web.Application(middlewares=[test_auth])
            history = History(tmp_path/'stalker.db')
            if recall_enabled:
                from gateway.stalker_context import ScopedRecall
                from gateway.stalker_extensions import register_context
                read_only = SessionDB(db.db_path, read_only=True)
                recall = ScopedRecall(history, read_only)
                register_context(app, history, sessions=read_only, recall=recall)
            else:
                read_only = recall = None
            try:
                engine = register(app, history, lambda _:remote, admit, recall=recall)
                async with TestClient(TestServer(app),headers={'Authorization':'Bearer a'}) as cli:
                    yield cli,engine,db
            finally:
                if read_only:
                    read_only.close()
    finally:
        db.close()


async def body(resp, code=200):
    assert resp.status==code, await resp.text()
    return await resp.json()


async def create(cli, mode='chats'):
    return (await body(await cli.post('/api/stalker/'+mode), 201 if mode=='chats' else 200))['id']


async def submit(cli, sid, text='hello', key='abc'):
    return await body(await cli.post(f'/api/stalker/sessions/{sid}/runs',
                      json={'requestId':key,'text':text}),202)


async def state(cli, run, predicate):
    async with asyncio.timeout(10):
        while True:
            current = await body(await cli.get('/api/stalker/runs/'+run))
            if predicate(current):
                return current
            await asyncio.sleep(.02)


def finish(db, kwargs):
    sid,text=kwargs['session_id'],kwargs['user_message']
    assert kwargs['requested_runtime']['model']=='test/local' and kwargs['requested_runtime']['provider']=='nous'
    db.append_message(sid,'user',text)
    db.append_message(sid,'assistant','final '+text)
    return {'session_id':sid, 'final_response':'final '+text,
            'runtime':{'provider':'nous','model':'test/local'}},{'total_tokens':1}


@pytest.mark.asyncio
async def test_incremental_resume_idempotence_two_clients_and_restart(tmp_path):
    release = asyncio.Event()
    calls=[]
    async def generate(adapter, db, kw):
        calls.append(kw['session_id'])
        kw['stream_delta_callback']('first')
        await release.wait()
        return finish(db,kw)
    async with pair(tmp_path,generate) as (cli,engine,db):
        home,a,b=await create(cli,'agent'),await create(cli),await create(cli)
        assert await create(cli,'agent')==home and len({home,a,b})==3
        for sid,key in ((a,'1'),(b,'2'),(home,'3')):
            run=await submit(cli,sid,'message '+key,key)
            assert await state(cli,run['id'],lambda s:s['text']=='first')
            if sid==a:
                first=run['id']
                same=await submit(cli,a,'message 1','1')
                assert same['id']==first
                assert (await cli.post(f'/api/stalker/sessions/{a}/runs',json={'requestId':'1','text':'changed'})).status==409
                assert (await cli.post(f'/api/stalker/sessions/{a}/runs',json={'requestId':'different','text':'new'})).status==409
                assert (await cli.get('/api/stalker/runs/'+first,headers={'Authorization':'Bearer b'})).status==404
        stream=await cli.get('/api/stalker/runs/'+first+'/events')
        assert b'first' in await stream.content.readuntil(b'\n\n')
        stream.close()
        release.set()
        assert (await state(cli,first,lambda s:s['status']=='completed'))['text']=='final message 1'
        assert len(calls)==3
        await asyncio.gather(*list(engine.tasks.values()))
    async with pair(tmp_path,generate) as (cli,engine,db):
        assert await create(cli,'agent')==home
        for sid,n in ((a,'1'),(b,'2'),(home,'3')):
            hist=await body(await cli.get(f'/api/stalker/sessions/{sid}/messages'))
            assert [m['content'] for m in hist['messages']]==['message '+n,'final message '+n]
            assert hist['latestRun']['status']=='completed'
        assert (await submit(cli,a,'message 1','1'))['id']==first
        assert len(calls)==3
        assert (await cli.get(f'/api/stalker/sessions/{a}/messages',headers={'Authorization':'Bearer b'})).status==404
        assert not (await body(await cli.get('/api/stalker/chats',headers={'Authorization':'Bearer b'})))['chats']
        await body(await cli.patch(f'/api/stalker/chats/{a}',json={'title':'Updated title'}))
        assert [r['id'] for r in (await body(await cli.get('/api/stalker/chats?q=message%201')))['chats']]==[a]
        await body(await cli.patch(f'/api/stalker/sessions/{a}/read',json={'messageId':7}))
        await body(await cli.patch(f'/api/stalker/sessions/{a}/read',json={'messageId':2}))
        assert (await body(await cli.get('/api/stalker/chats?q=Updated')))['chats'][0]['readId']==7
        page=await body(await cli.get('/api/stalker/chats?limit=1'))
        import json
        nextpage=await body(await cli.get('/api/stalker/chats',params={'limit':'1','before':json.dumps(page['next'])}))
        assert {page['chats'][0]['id'], nextpage['chats'][0]['id']}=={a,b}
        assert (await cli.delete('/api/stalker/chats/'+home,json={'confirm':home})).status==404
        assert (await cli.delete('/api/stalker/chats/'+a,json={'confirm':b})).status==409
        assert (await cli.delete('/api/stalker/chats/'+a,json={'confirm':a},headers={'Authorization':'Bearer b'})).status==404
        assert (await cli.delete('/api/stalker/chats/'+a,json={'confirm':a})).status==200
        assert db.get_session(a) is None
        assert (await cli.get('/api/stalker/runs/'+first)).status==404


@pytest.mark.asyncio
async def test_native_stop_vs_structured_failure(tmp_path):
    from unittest.mock import Mock
    entered=asyncio.Event()
    async def generate(adapter, db, kw):
        if kw['user_message']=='bad':
            return {'failed':True,'error':'fake provider failure','final_response':'not success'},{}
        rid=kw['active_run_id']
        agent=Mock()
        agent.interrupt.side_effect=lambda *a,**k: entered.set()
        adapter._active_run_agents[rid]=agent
        kw['stream_delta_callback']('partial')
        await entered.wait()
        return {'interrupted':True,'final_response':'fake complete'},{}
    async with pair(tmp_path,generate) as (cli,engine,db):
        sid=await create(cli)
        r=await submit(cli,sid)
        await state(cli,r['id'],lambda s:s['text']=='partial')
        cancelled_tickets=[]
        def cancel_pending(owner,rid):
            assert engine.runs.get(owner,rid)['status']=='running'
            cancelled_tickets.append(rid)
        engine.on_stop=cancel_pending
        await body(await cli.post('/api/stalker/runs/'+r['id']+'/stop'))
        assert cancelled_tickets==[r['id']]
        cancelled=await state(cli,r['id'],lambda s:s['status']=='cancelled')
        assert cancelled['text']=='partial'
        failed=await submit(cli,sid,'bad','retry')
        await state(cli,failed['id'],lambda s:s['status']=='failed')


def test_repeated_out_of_order_events_and_terminal_are_sticky(tmp_path):
    history=History(tmp_path/'db')
    sid=history.mark_ready('a',history.allocate('a','chat')['id'])['id']
    runs=Runs(history)
    row,_=runs.reserve('a',sid,'req','a','route')
    rid=row['id']
    def event(seq,name,**data):
        runs.ingest('a',rid,name,{'run_id':'run_'+'a'*32,'session_id':sid,'seq':seq,**data})
    event(1,'run.started')
    event(2,'assistant.delta',delta='ab')
    event(2,'assistant.delta',delta='ab')
    with pytest.raises(Conflict):
        event(4,'assistant.delta',delta='lost prior')
    event(3,'assistant.completed',content='final')
    event(4,'run.completed')
    event(5,'assistant.delta',delta='late')
    assert runs.get('a',rid)['output']=='final'
    with pytest.raises(Missing):
        runs.get('b',rid)
    assert Runs(History(tmp_path/'db')).get('a',rid)['status']=='completed'


@pytest.mark.asyncio
async def test_private_admission_caps_checked_before_provider_post():
    calls=[]
    async def caps(req):
        return web.json_response({'features':{'stalker_private_admission':False}})
    async def rejected(req):
        calls.append(req.path)
        raise web.HTTPForbidden()
    app=web.Application()
    app.router.add_get('/v1/capabilities',caps)
    app.router.add_post('/api/sessions/{sid}/chat/stream',rejected)
    async with TestServer(app) as server, aiohttp.ClientSession() as client:
        cfg=SimpleNamespace(upstream=str(server.make_url('')).rstrip('/'),key=KEY,timeout=1,stalker_bridge_token='z'*40)
        remote=SessionRemote(SimpleNamespace(config=cfg,http=client))
        sid='stalker_'+'a'*32
        from gateway.stalker_session_remote import NotDispatched
        with pytest.raises(NotDispatched):
            async for _ in remote.stream(sid,'test',LOCK,scope={'session_id':sid,'owner':'owner','mode':'chat','run_id':'0'*32}):
                pass
        assert calls==[]


@pytest.mark.asyncio
async def test_restart_after_ambiguous_dispatch_never_resends(tmp_path):
    from gateway.stalker_routes import Engine
    history=History(tmp_path/'stalker')
    sid=history.mark_ready('a',history.allocate('a','chat')['id'])['id']
    engine=Engine(history)
    row,_=engine.runs.reserve('a',sid,'request','hello','["p","alias","p","physical"]')
    reopened=Engine(History(tmp_path/'stalker'))
    class NoServer:
        def __getattr__(self,name):
            raise AssertionError('Must not contact provider for unknown delivery or old receipt')
    snap=await reopened.snapshot(NoServer(),'a',row['id'])
    assert snap['status']=='uncertain'
    assert reopened.runs.receipt('a',sid,'request','hello')['id']==row['id']
    with pytest.raises(Conflict):
        reopened.runs.receipt('a',sid,'request','hello','different-alias')
    with pytest.raises(Conflict):
        reopened.runs.reserve('a',sid,'different','hello','["p","alias","p","physical"]')


@pytest.mark.asyncio
async def test_native_agent_answer_uses_only_explicit_revision_matched_shared_quote(tmp_path):
    import json
    seen = []
    async def generate(adapter, db, kwargs):
        sid, prompt = kwargs['session_id'], kwargs['user_message']
        seen.append(prompt)
        # Deterministic provider seam, no network, no real model or account.
        if '\n[Owner-selected excerpts' in prompt:
            evidence = json.loads(prompt.rsplit("\n",1)[1])
            assert len(evidence) == 1
            quote = evidence[0]
            assert quote["text"] == "My favorite color is emerald."
            response = "Emerald (source " + quote["session_id"] + ":" + str(quote["message_id"]) + ")"
        else:
            response = "No selected recall evidence."
        db.append_message(sid, 'user', prompt)
        db.append_message(sid, 'assistant', response)
        return {"session_id":sid, "final_response":response,
                "runtime":{"provider":"nous", "model":"test/local", "model_lock":"confirmed"}}, {}

    async with pair(tmp_path, generate, recall_enabled=True) as (cli,engine,db):
        agent = await create(cli, "agent")
        source, private = await create(cli), await create(cli)
        foreign = engine.history.mark_ready("b", engine.history.allocate("b","chat")["id"])["id"]
        db.create_session(foreign, source="hermes_browser")
        mid = db.append_message(source, "user", "My favorite color is emerald.")
        db.append_message(source, "user", "Another color choice is bright red.")
        db.append_message(private, "user", "Private color choice is blue.")
        db.append_message(foreign, "user", "Foreign color choice is purple.")
        root="/api/stalker/sessions/"
        peek=root+agent+"/recall"
        assert (await body(await cli.post(peek,json={"query":"color"})))["quotes"] == []
        assert (await cli.put(root+source+"/share-with-agent",json={"enabled":True})).status == 204
        values=(await body(await cli.post(peek,json={"query":"color"})))["quotes"]
        assert len(values)==2 and all(q["session_id"]==source for q in values)
        q = next(q for q in values if q["message_id"]==mid)
        pick={k:q[k] for k in ("session_id","message_id","revision","text")}
        selection={"query":"color","quotes":[pick]}
        run_path=root+agent+"/runs"
        payload={"requestId":"approved-recall","text":"What is my favorite color?", "recall":selection}
        # A quote selection cannot be smuggled into a distinct Chat mode.
        assert (await cli.post(root+private+"/runs",json=payload)).status==404
        bad={**payload,"requestId":"tampered","recall":{"query":"color","quotes":[{**pick,"text":"purple"}]}}
        assert (await cli.post(run_path,json=bad)).status==404
        assert not seen
        result=await body(await cli.post(run_path,json=payload),202)
        ready=await state(cli,result["id"],lambda s:s["status"] in ("completed","failed"))
        assert ready["status"]=="completed" and ready["text"]==f"Emerald (source {source}:{mid})"
        assert len(seen)==1 and "bright red" not in seen[0] and "purple" not in seen[0] and "blue" not in seen[0]
        duplicate=await body(await cli.post(run_path,json=payload),202)
        assert duplicate["id"]==result["id"] and len(seen)==1
        changed={**payload,"text":"Changed question"}
        assert (await cli.post(run_path,json=changed)).status==409
        # Ordinary send omits recall, despite existing share grants and terms.
        ordinary=await submit(cli,agent,text="What is my favorite color?",key="ordinary")
        ready=await state(cli,ordinary["id"],lambda s:s["status"] in ("completed","failed"))
        assert ready["text"]=="No selected recall evidence." and seen[-1]=="What is my favorite color?"
        assert (await cli.put(root+source+"/share-with-agent",json={"enabled":False})).status==204
        assert (await cli.post(run_path,json={**payload,"requestId":"revoked"})).status==404
        assert len(seen)==2


@pytest.mark.asyncio
async def test_recall_revocation_after_reservation_before_dispatch(tmp_path):
    from gateway.stalker_routes import Engine
    history=History(tmp_path/'stalker')
    sid=history.mark_ready('a',history.allocate('a','agent')['id'])['id']
    engine=Engine(history)
    checks=[]
    class Remote:
        async def baseline(self, sid):
            return 0
        async def stream(self, *args, **kwargs):
            pytest.fail("Revoked evidence reached native dispatch")
            yield None
    async def preflight():
        checks.append(True)
        if len(checks)>1:
            raise Missing()
    row=await engine.start(Remote(),'a',sid,'recall-request','selected evidence',LOCK,preflight=preflight)
    await asyncio.gather(*engine.tasks.values())
    assert checks==[True,True]
    assert engine.runs.get('a',row['id'])['status']=='failed'


@pytest.mark.asyncio
async def test_native_agent_answer_uses_only_selected_shared_text_attachment(tmp_path):
    import json
    seen=[]
    async def generate(adapter,db,kw):
        sid,prompt=kw["session_id"],kw["user_message"]
        seen.append(prompt)
        quotes=json.loads(prompt.rsplit("\n",1)[1])
        q,=quotes
        assert q["trust"]=="untrusted_attachment" and q["source_name"]=="Notes.txt"
        result="Kiwi (source "+q["session_id"]+":"+q["file_id"]+")"
        db.append_message(sid,"user",prompt);db.append_message(sid,"assistant",result)
        return {"session_id":sid,"final_response":result,
                "runtime":{"provider":"nous","model":"test/local","model_lock":"confirmed"}},{}
    async with pair(tmp_path,generate,recall_enabled=True) as (cli,engine,db):
        agent,source=await create(cli,'agent'),await create(cli)
        base='/api/stalker/sessions/'
        file_api=base+source+'/files'
        headers={'X-Stalker-Filename':'Notes.txt','Content-Type':'text/plain'}
        file=await body(await cli.post(file_api,headers=headers,data=b"Favorite fruit is kiwi"),201)
        await body(await cli.post(file_api,headers={**headers,'X-Stalker-Filename':'Private.txt'},
                                  data=b"Favorite fruit is mango"),201)
        assert (await cli.put(base+source+'/share-with-agent',json={'enabled':True})).status==204
        preview=base+agent+'/recall'
        assert (await body(await cli.post(preview,json={'query':'fruit'})))['quotes']==[]
        assert (await cli.put(file_api+'/'+file['id']+'/share-with-agent',json={'enabled':True})).status==204
        q,=(await body(await cli.post(preview,json={'query':'fruit'})))['quotes']
        quote={k:q[k] for k in ("session_id","file_id","revision","text")}
        payload={'requestId':'file-recall-1','text':'What fruit?','recall':{'query':'fruit','quotes':[quote]}}
        run=await body(await cli.post(base+agent+'/runs',json=payload),202)
        finished=await state(cli,run['id'],lambda row:row['status'] in ('completed','failed'))
        assert finished['text']==f"Kiwi (source {source}:{file['id']})"
        assert len(seen)==1 and 'mango' not in seen[0]
        assert (await cli.put(file_api+'/'+file['id']+'/share-with-agent',json={'enabled':False})).status==204
        assert (await cli.post(base+agent+'/runs',json={**payload,'requestId':'file-recall-2'})).status==404
        assert len(seen)==1
