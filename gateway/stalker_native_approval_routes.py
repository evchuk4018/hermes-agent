"""First-party UI facade for one typed gateway proposal; never dispatch a model tool.

Register instead of the local-only approval test routes (identical browser paths).
A request cannot select an upstream, principal, immutable mode or tool arguments.
"""
import asyncio
from aiohttp import web

from gateway.stalker_history import Missing
from gateway.stalker_session_remote import RemoteError


def register_native_approvals(app, engine, remote_for):
    async def bound(req):
        owner=req.get('owner')
        if not owner:
            raise web.HTTPUnauthorized()
        try:
            row=await asyncio.to_thread(engine.runs.get,owner,req.match_info['rid'])
            thread=await asyncio.to_thread(engine.history.require,owner,row['thread'])
        except Missing:
            raise web.HTTPNotFound() from None
        if row['status']!='running' or not row['upstream']:
            raise web.HTTPConflict()
        return ({'owner':owner,'session_id':thread['id'],'run_id':row['id'],'mode':thread['mode']},row['upstream'])

    def failure(exc):
        if exc.status==404:
            return web.HTTPNotFound()
        if exc.status==409:
            return web.HTTPConflict()
        return web.HTTPServiceUnavailable()

    async def pending(req):
        scope,upstream=await bound(req)
        try:
            rows=await remote_for(req).pending_approvals(scope,upstream)
        except RemoteError as e:
            raise failure(e) from None
        return web.json_response({'approvals':rows})

    async def decide(req):
        scope,upstream=await bound(req)
        if req.content_type!='application/json':
            raise web.HTTPUnsupportedMediaType()
        try:
            body=await req.json()
            if not isinstance(body,dict) or set(body)!={'choice'} or body['choice'] not in ('once','deny'):
                raise ValueError()
            await remote_for(req).decide_approval(scope,upstream,req.match_info['request'],body['choice'])
        except (ValueError,UnicodeError,RecursionError):
            raise web.HTTPBadRequest() from None
        except RemoteError as e:
            raise failure(e) from None
        return web.json_response({'accepted':True})

    base='/api/stalker/runs/{rid}/approvals'
    app.router.add_get(base,pending);app.router.add_post(base+'/{request}',decide)
