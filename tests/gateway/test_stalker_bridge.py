import asyncio
import secrets
import uuid
from contextlib import asynccontextmanager
from dataclasses import replace

import aiohttp
import pytest
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer

from gateway.stalker_bridge import Config, create_app


@asynccontextmanager
async def edge(tmp, failure=None, *, native_gate=False):
    key, password = secrets.token_urlsafe(24), secrets.token_urlsafe(24)
    seen = []
    async def handler(request):
        assert request.headers.get('Authorization') == 'Bearer ' + key
        assert 'Cookie' not in request.headers and password not in str(request.headers)
        data = await request.json() if request.method == "POST" else None
        path = request.path
        seen.append((path,data))
        if path == '/health':
            return web.json_response({'platform':'hermes-agent','status':'ok'})
        if path == '/v1/capabilities':
            if failure == 'auth':
                return web.Response(status=401, text=key + password)
            return web.json_response({'object':'hermes.api_server.capabilities','platform':'hermes-agent','model':'hermes',
                                      'auth':{'type':'bearer','required':failure != 'public'},
                                      'features':{k:True for k in ('session_resources','session_chat','session_model_lock')}})
        if path == '/v1/toolsets':
            return web.json_response({'platform':'api_server','data':[{'enabled':failure=='tools'}]})
        if path == '/v1/models':
            return web.json_response({'data':[{'id':'hermes'}]})
        if path == '/api/sessions':
            return web.json_response({'object':'hermes.session','session':{'id':data['id']}},status=201)
        if failure == 'slow':
            await asyncio.sleep(1.2)
        if failure == 'broken':
            return web.json_response({'internal':key},status=500)
        if failure == 'redirect':
            raise web.HTTPFound('/health')
        return web.json_response({'session_id':path.split('/')[3], 'message':{'role':'assistant','content':key if failure=='leak' else 'receipt'},
                                  'runtime':{'provider':'local','model':'other' if failure=='model' else 'deterministic','model_lock':'confirmed'}})
    hermes = web.Application()
    hermes.router.add_route('*','/{tail:.*}',handler)
    async with TestServer(hermes) as target:
        (tmp/'index.html').write_text('<meta name="stalker-mode" content="live">')
        upstream = str(target.make_url('/')).rstrip('/')
        # HTTP Host must match configuration, independently of the ephemeral test port.
        origin='http://127.0.0.1:4174'
        config=Config(origin,upstream,'local','deterministic',password,key,timeout=1 if failure=='slow' else 60,
                      stalker_bridge_token=secrets.token_urlsafe(32) if native_gate else None)
        auth=aiohttp.BasicAuth('owner',password)
        async with TestClient(TestServer(create_app(config,tmp,development_probe=True))) as browser:
            headers={'Host':'127.0.0.1:4174','Origin':origin}
            yield browser, headers, auth, seen, config


def payload(text='one message'):
    return {'text':text,'requestId':str(uuid.uuid4())}


@pytest.mark.asyncio
async def test_authenticated_roundtrip_and_idempotency(tmp_path):
    async with edge(tmp_path) as (browser,h,auth,seen,c):
        req = payload()
        status=await browser.get('/api/stalker/status',auth=auth,headers=h)
        assert await status.json() == {'ready':True}
        assert set(p for p,_ in seen)=={'/health','/v1/capabilities'}
        for _ in range(2):
            reply=await browser.post('/api/stalker/messages',json=req,auth=auth,headers=h)
            assert reply.status == 200
            assert await reply.json() == {'text':'receipt','requestId':req['requestId']}
            assert reply.headers['Cache-Control']=='no-store'
        chats = [(p,b) for p,b in seen if p.endswith('/chat')]
        creates = [b for p,b in seen if p=='/api/sessions']
        assert len(chats)==len(creates)==1
        assert creates[0]['id'] in chats[0][0]
        assert chats[0][1] == {'message':req['text'],'model':c.model,'provider':c.provider,'require_model_lock':True}
        reply=await browser.post('/api/stalker/messages',json={**req,'text':'changed'},auth=auth,headers=h)
        assert reply.status==409


@pytest.mark.asyncio
async def test_readiness_requires_native_private_admission_when_configured(tmp_path):
    async with edge(tmp_path, native_gate=True) as (browser,h,auth,seen,cfg):
        response = await browser.get('/api/stalker/status', auth=auth, headers=h)
        assert response.status == 503
        assert (await response.json())['error'] == 'incompatible'
        assert not any(path.startswith('/api/sessions') for path, _ in seen)


@pytest.mark.asyncio
async def test_guards_precede_any_private_request(tmp_path):
    async with edge(tmp_path) as (b,h,auth,seen,c):
        for req,headers,authorization,expected in [
            (payload(),h,None,401),(payload(),h,aiohttp.BasicAuth('owner','wrong'),401),
            (payload(),{**h,'Origin':'https://elsewhere.invalid'},auth,403),
            (payload(),{'Host':h['Host']},auth,403),(payload(),{**h,'Host':'elsewhere.invalid'},auth,403),
            ({**payload(),'upstream':'http://elsewhere.invalid'},h,auth,400),
            ({**payload(),'session_id':'unrelated'},h,auth,400),
            ({**payload(),'model':'some-other-model'},h,auth,400),(payload(' '),h,auth,400),
        ]:
            r=await b.post('/api/stalker/messages',json=req,headers=headers,auth=authorization)
            assert r.status == expected
        assert seen==[]
        denied=await b.get('/config.yaml',headers=h,auth=auth)
        assert denied.status==404 and seen==[]


@pytest.mark.asyncio
@pytest.mark.parametrize('failure,expected,code',[('auth',502,'upstream_auth'),('public',503,'incompatible'),
                         ('tools',503,'tools_enabled'),('model',502,'bad_response'),('broken',502,'upstream_failed'),('redirect',502,'upstream_failed'),
                         ('slow',504,'timeout'),('leak',502,'bad_response')])
async def test_upstream_failures_are_bounded_and_never_leak_or_repeat(tmp_path,failure,expected,code):
    async with edge(tmp_path,failure) as (b,h,auth,seen,c):
        req=payload()
        for _ in range(2):
            r=await b.post('/api/stalker/messages',json=req,auth=auth,headers=h)
            assert r.status==expected and await r.json()=={'error':code}
        assert sum(p.endswith('/chat') for p,_ in seen)==(0 if failure in ('auth','public','tools') else 1)


def test_no_untrusted_upstream_or_weak_setup(tmp_path):
    c=Config('http://127.0.0.1:4174','http://127.0.0.1:8642','local','model',secrets.token_urlsafe(),secrets.token_urlsafe())
    for args in ({'upstream':'https://example.org'}, {'upstream':'http://localhost:8642'},
                 {'upstream':'http://user@127.0.0.1'}, {'upstream':'http://127.0.0.1/api'},
                 {'origin':'http://public.example'}, {'password':c.key}, {'key':''}):
        with pytest.raises(ValueError):
            replace(c,**args)
    (tmp_path/'index.html').write_text('<title>Demo</title>')
    with pytest.raises(ValueError,match='live'):
        create_app(c,tmp_path,development_probe=True)
