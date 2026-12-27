"""Exercise scoped browser facade against the exact native API contract on loopback.

The native dispatcher's execution/SQLite tests live with the dispatcher. This
test verifies edge-to-native HTTP bytes, mapping and refusal to replay decisions.
"""
import json
from types import SimpleNamespace

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from gateway.stalker_history import History
from gateway.stalker_routes import Engine
from gateway.stalker_session_remote import SessionRemote
from gateway.stalker_native_approval_routes import register_native_approvals


@pytest.mark.asyncio
async def test_exact_native_proposal_scoped_owner_and_explicit_once(tmp_path):
    engine=Engine(History(tmp_path/'state'))
    sid=engine.history.mark_ready('a',engine.history.allocate('a','agent')['id'])['id']
    row,_=engine.runs.reserve('a',sid,'req','hello','route')
    rid,upstream,request=row['id'],'run_'+'1'*32,'2'*32
    engine.runs.update('a',rid,status='running',upstream=upstream)
    enabled=False;accepted=[];forwarded=[]
    async def caps(req):
        assert 'X-Stalker-Bridge-Token' not in req.headers
        return web.json_response({'features':{'stalker_private_admission':True,'stalker_native_todo':enabled}})
    async def native(req):
        assert req.headers['Authorization']=='Bearer test-upstream'
        assert req.headers['X-Stalker-Bridge-Token']=='z'*40
        assert json.loads(req.headers['X-Stalker-Scope'])=={'owner':'a','session_id':sid,'run_id':rid,'mode':'agent'}
        forwarded.append(req.method)
        if req.method=='GET':
            return web.json_response({'approvals':[{'request_id':request,'tool':'todo',
                'description':"Read this run's in-memory Hermes task list.",'destination':'This conversation',
                'choices':['once','deny'],'debug':'not for browser'}]})
        if accepted: raise web.HTTPConflict()
        assert await req.json()=={'choice':'once'}
        accepted.append(request)
        return web.json_response({'accepted':True,'debug':'never returned'})
    dest=f'/api/stalker-private/sessions/{sid}/runs/{upstream}/approvals'
    native_app=web.Application()
    native_app.router.add_get('/v1/capabilities',caps)
    native_app.router.add_get(dest,native);native_app.router.add_post(dest+'/'+request,native)
    async with TestServer(native_app) as server,aiohttp.ClientSession() as http:
        cfg=SimpleNamespace(upstream=str(server.make_url('')).rstrip('/'),timeout=1,key='test-upstream',stalker_bridge_token='z'*40)
        remote=SessionRemote(SimpleNamespace(config=cfg,http=http))
        @web.middleware
        async def auth(req,handler):
            if req.headers.get('Authorization') in ('Bearer a','Bearer b'):
                req['owner']=req.headers['Authorization'][-1]
            return await handler(req)
        edge=web.Application(middlewares=[auth])
        register_native_approvals(edge,engine,lambda req:remote)
        async with TestClient(TestServer(edge)) as browser:
            base='/api/stalker/runs/'+rid+'/approvals'
            a,b={'Authorization':'Bearer a'},{'Authorization':'Bearer b'}
            assert (await browser.get(base)).status==401
            assert (await browser.get(base,headers=b)).status==404
            assert (await browser.get(base,headers=a)).status==503 and not forwarded
            enabled=True
            proposal=await (await browser.get(base,headers=a)).json()
            assert proposal['approvals'][0]['request_id']==request and 'debug' not in proposal['approvals'][0]
            path=base+'/'+request
            assert (await browser.post(path,headers=b,json={'choice':'once'})).status==404
            assert (await browser.post(path,headers=a,json={'choice':'always'})).status==400
            assert (await browser.post(path,headers=a,json={'choice':'once','scope':'a'})).status==400
            assert not accepted
            assert await (await browser.post(path,headers=a,json={'choice':'once'})).json()=={'accepted':True}
            assert (await browser.post(path,headers=a,json={'choice':'once'})).status==409
            engine.runs.update('a',rid,status='completed')
            assert (await browser.get(base,headers=a)).status==409
            assert accepted==[request]
