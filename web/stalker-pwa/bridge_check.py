"""Synthetic, loopback-only E2E. Launch via the repository venv after a live build."""
import argparse
import asyncio
import ipaddress
import json
import os
from pathlib import Path
import secrets
import shutil
import socket
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))


def isolate(home):
    # Never inherit an owner's provider/account credentials or configuration.
    path = os.environ.get('PATH', '')
    os.environ.clear()
    os.environ.update(HOME=str(home), HERMES_HOME=str(home), PATH=path, NO_PROXY='*',
                      CUSTOM_API_KEY='local-test-only', HERMES_DISABLE_LAZY_INSTALLS='1', NO_COLOR='1', DO_NOT_TRACK='1')
    def local_only(event, args):
        if event in ('socket.connect', 'socket.getaddrinfo', 'socket.gethostbyname'):
            addr = args[1] if event == 'socket.connect' else args[0]
            if event == 'socket.connect':
                if not isinstance(addr, tuple):  # Chromium driver local pipe/socket
                    return
                addr = addr[0]
            if addr not in ('localhost', None, '', b'localhost'):
                try:
                    if ipaddress.ip_address(addr).is_loopback:
                        return
                except ValueError:
                    pass
                raise PermissionError('External network disabled in local Stalker check')
    sys.addaudithook(local_only)


def free_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


def private_test_profile(home, provider_port, workspace):
    """Only an isolated loopback provider is approved for either smoke test."""
    profile = {
        'model': {'provider':'custom','default':'stalker-check','base_url':f'http://127.0.0.1:{provider_port}/v1','context_length':131072},
        'security':{'allow_lazy_installs':False}, 'platform_toolsets':{'api_server':[]}, 'mcp_servers':{}, 'memory':{'memory_enabled':False,'user_profile_enabled':False},
        'auxiliary':{'title_generation':{'enabled':False}}, 'fallback_providers':[], 'agent':{'max_turns':2}
    }
    aliases = {}
    if workspace:
        named = {'name':'fixture','base_url':f'http://127.0.0.1:{provider_port}/v1','model':'stalker-check',
                 'api_key':'synthetic-local-key-only', 'models':['stalker-check']}
        profile['custom_providers'] = [named]
        profile['model']['provider'] = 'custom:fixture'
        aliases = {'local-fixture':{'provider':'custom:fixture','model':'stalker-check'}}
        profile['platforms'] = {'api_server':{'enabled': True,'extra':{'model_routes':aliases}}}
        profile['stalker'] = {'allowed_routes':list(aliases), 'route_defaults':{'agent':'local-fixture','chat':'local-fixture'}}
    (home/'config.yaml').write_text(json.dumps(profile))
    return aliases


async def main(home, args):
    from aiohttp import web
    from gateway.config import PlatformConfig
    from gateway.platforms.api_server import APIServerAdapter
    from gateway.stalker_bridge import Config, create_app

    calls = []
    nonce = secrets.token_hex(5)
    question = 'Read back the test receipt for ' + nonce
    answer = 'Local receipt confirmed: ' + nonce

    async def completion(request):
        body = await request.json()
        assert body.get('model') == 'stalker-check'
        decision = args.decision
        if decision:
            assert [t['function']['name'] for t in body.get('tools', [])] == ['todo']
        else:
            assert not body.get('tools'), 'The synthetic profile must have no model tools'
        assert any(m.get('role') == 'user' and question in str(m.get('content')) for m in body['messages'])
        calls.append(body['model'])
        message = {'role': 'assistant', 'content': answer}
        envelope = {'id': 'local-test', 'model': 'stalker-check', 'created': 1}
        reason = 'stop'
        if decision:
            results = [m for m in body['messages'] if m.get('role') == 'tool']
            if not results:
                assert len(calls) == 1
                message = {'role':'assistant','tool_calls':[{'id':'local-approval-'+nonce,'type':'function',
                           'function':{'name':'todo','arguments':'{}'}}]}
                reason = 'tool_calls'
            else:
                assert len(calls) == 2 and results[-1]['tool_call_id'] == 'local-approval-'+nonce
                value = results[-1]['content']
                if decision == 'once':
                    assert json.loads(value)['summary']['total'] == 0
                else:
                    assert 'private Stalker tool policy' in value and 'summary' not in value
        if body.get('stream'):
            if 'tool_calls' in message:
                message = {**message,'tool_calls':[{**message['tool_calls'][0], 'index':0}]}
            chunks = [{**envelope, 'object':'chat.completion.chunk','choices':[{'index':0,'delta':message,'finish_reason':None}]},
                      {**envelope, 'object':'chat.completion.chunk','choices':[{'index':0,'delta':{},'finish_reason':reason}]}]
            return web.Response(content_type='text/event-stream', text=''.join('data: '+json.dumps(c)+'\n\n' for c in chunks)+'data: [DONE]\n\n')
        return web.json_response({**envelope, 'object':'chat.completion', 'choices':[{'index':0,'message':message,'finish_reason':reason}],
                                  'usage':{'prompt_tokens':10,'completion_tokens':5,'total_tokens':15}})
    fixture = web.Application()
    fixture.router.add_post('/v1/chat/completions', completion)
    provider = web.AppRunner(fixture, access_log=None)
    await provider.setup()
    provider_port = free_port()
    await web.TCPSite(provider,'127.0.0.1',provider_port).start()
    aliases = private_test_profile(home, provider_port, args.workspace)
    key, password, token = [secrets.token_urlsafe(32) for _ in range(3)]
    if args.workspace:
        os.environ["STALKER_PRIVATE_BRIDGE_TOKEN"] = token
    port = free_port()
    adapter = APIServerAdapter(PlatformConfig(enabled=True, extra={'host':'127.0.0.1','port':port,'key':key,'model_routes':aliases,'stalker_private_profile':'default' if args.workspace else None, 'stalker_native_todo_enabled':bool(args.decision)}))
    assert await adapter.connect()
    edge_port = free_port()
    origin = f'http://127.0.0.1:{edge_port}'
    config = Config(origin,f'http://127.0.0.1:{port}','custom','stalker-check',password,key, stalker_bridge_token=token if args.workspace else None)
    edge = web.AppRunner(create_app(config, ROOT/'web/stalker-pwa/dist-live', state_dir=home/'stalker-edge' if args.workspace else None, development_probe=not args.workspace),access_log=None)
    await edge.setup()
    await web.TCPSite(edge,'127.0.0.1',edge_port).start()
    try:
        if args.http_only:
            import aiohttp, uuid
            async with aiohttp.ClientSession(auth=aiohttp.BasicAuth('owner',password)) as client:
                if args.workspace:
                    async def call(method,path,**kwargs):
                        async with client.request(method,origin+'/api/stalker'+path,headers={'Origin':origin},**kwargs) as res:
                            value = await res.json()
                            assert res.status in (200,201,202), (path,res.status,value)
                            return value
                    providers = await call('GET','/providers')
                    assert any(r['id']=='local-fixture' and r['status']=='configured' for r in providers['routes']), providers
                    thread = await call('POST','/agent',json={})
                    payload={'text':question,'requestId':str(uuid.uuid4())}
                    run = await call('POST','/sessions/'+thread['id']+'/runs',json=payload)
                    for _ in range(300):
                        snapshot = await call('GET','/runs/'+run['id'])
                        if snapshot['status'] in ('completed','failed','interrupted','uncertain'):
                            break
                        await asyncio.sleep(.2)
                    assert snapshot['status']=='completed' and snapshot['text']==answer, snapshot
                    again = await call('POST','/sessions/'+thread['id']+'/runs',json=payload)
                    assert again['id']==run['id']
                    history=await call('GET','/sessions/'+thread['id']+'/messages')
                    assert [r['content'] for r in history['messages']][-1]==answer
                else:
                    async with client.post(origin + '/api/stalker/messages',headers={'Origin':origin},json={'text':question,'requestId':str(uuid.uuid4())}) as response:
                        result = await response.json()
                        assert response.status == 200 and result['text'] == answer, (response.status, result)
            assert len(calls) == 1
            print('PASS: Stalker HTTP → native Hermes session + AIAgent → one local provider call → verified reply')
            return
        from playwright.async_api import async_playwright
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(executable_path=args.chromium or shutil.which('chromium'),
                                                args=['--disable-background-networking','--disable-component-update',
                                                      '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
            context = await browser.new_context(viewport={'width':390,'height':844}, is_mobile=True, has_touch=True,
                                                http_credentials={'username':'owner','password':password,'origin':origin})
            await context.route('**/*', lambda route: route.continue_() if route.request.url.startswith(origin+'/') else route.abort())
            page=await context.new_page()
            # An isolated LAN can be reachable even with no default Internet route.
            # The OS heuristic must never suppress a real same-origin health probe.
            await context.add_init_script("Object.defineProperty(navigator,'onLine',{get:()=>false})")
            await page.goto(origin)
            await page.get_by_role('textbox',name='Message',exact=True).fill(question)
            await page.get_by_role('button',name='Send message',exact=True).click()
            if args.decision:
                control=page.get_by_role('button',name='Approve once' if args.decision=='once' else 'Reject',exact=True)
                await control.wait_for(timeout=40000)
                assert len(calls)==1 and not await page.get_by_text(answer,exact=True).count()
                await control.click()
            await page.get_by_text(answer,exact=True).wait_for(timeout=65000)
            assert len(calls) == (2 if args.decision else 1)
            assert not await page.get_by_text('Fixture details').count()
            assert not await page.get_by_text('Connected', exact=True).count()
            if args.capture:
                await page.screenshot(path=args.capture)
            if args.decision:
                print('PASS: 390x844 live PWA → scoped native todo → '+args.decision+' → verified real tool result → final reply. Two local provider calls.')
            else:
                print('PASS: 390x844 existing composer → authenticated Stalker → native Hermes session + AIAgent → one local provider call → verified reply')
            await browser.close()
    finally:
        await edge.cleanup()
        await adapter.disconnect()
        await provider.cleanup()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--capture', type=Path)
    parser.add_argument('--chromium')
    parser.add_argument('--http-only',action='store_true')
    parser.add_argument('--workspace',action='store_true',help='Test the fully composed authenticated workspace, rather than the original development probe')
    parser.add_argument('--decision',choices=['once','deny'],help='Exercise local-only real native todo with a browser approval decision')
    args=parser.parse_args()
    if args.decision and (not args.workspace or args.http_only):
        parser.error('Approval requires --workspace and a browser')
    if not args.workspace and not args.http_only:
        parser.error('The reviewed workspace UI requires --workspace. Use --http-only for the first-turn probe.')
    with tempfile.TemporaryDirectory() as temp:
        home=Path(temp)
        isolate(home)
        asyncio.run(main(home,args))
