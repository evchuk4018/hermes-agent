"""Loopback-only browser → actual Hermes → synthetic streaming provider; no paid keys.

Run after `npm run build:stalker -- --live` with a local Chromium executable.
Exercises the approved mobile shell through the same edge auth & lifecycle routers.
"""
import argparse
import asyncio
import json
from pathlib import Path
import secrets
import tempfile
from contextlib import suppress

from bridge_check import ROOT, isolate, free_port


async def check(home, chrome):
    import aiohttp
    from aiohttp import web
    from playwright.async_api import async_playwright
    from gateway.config import PlatformConfig
    from gateway.platforms.api_server import APIServerAdapter
    from gateway.stalker_bridge import Config, HERMES, create_app
    from gateway.stalker_history import History
    from gateway.stalker_routes import register
    from gateway.stalker_session_remote import SessionRemote

    calls=[]
    release=asyncio.Event()
    async def completion(req):
        body=await req.json()
        assert body['model']=='stalker-check' and not body.get('tools')
        prompt=[m['content'] for m in body['messages'] if m['role']=='user'][-1]
        calls.append(prompt)
        def payload(delta, reason=None):
            return {'id':'local-fixture','model':'stalker-check','created':1,'object':'chat.completion.chunk',
                    'choices':[{'index':0,'delta':delta,'finish_reason':reason}]}
        answer='Receipt '+prompt
        if not body.get('stream'):
            return web.json_response({'id':'local-fixture','model':'stalker-check','created':1,'object':'chat.completion',
                'choices':[{'index':0,'message':{'role':'assistant','content':answer},'finish_reason':'stop'}]})
        res=web.StreamResponse(headers={'Content-Type':'text/event-stream'});await res.prepare(req)
        async def chunk(item):
            await res.write(('data: '+json.dumps(item)+'\n\n').encode())
        with suppress(ConnectionError):
            await chunk(payload({'role':'assistant','content':'Receipt '}))
            if prompt.startswith('pause') or prompt.startswith('cancel'):
                await asyncio.wait_for(release.wait(),40)
            await chunk(payload({'content':prompt}))
            await chunk(payload({},'stop'))
            await res.write(b'data: [DONE]\n\n')
        return res
    provider=web.Application();provider.router.add_post('/v1/chat/completions',completion)
    fixture=web.AppRunner(provider,access_log=None);await fixture.setup()
    provider_port=free_port()
    await web.TCPSite(fixture,'127.0.0.1',provider_port).start()
    (home/'config.yaml').write_text(json.dumps({'model':{'provider':'custom','default':'stalker-check',
        'base_url':f'http://127.0.0.1:{provider_port}/v1','context_length':131072},
        'security':{'allow_lazy_installs':False},'platform_toolsets':{'api_server':[]},'mcp_servers':{},
        'memory':{'memory_enabled':False,'user_profile_enabled':False},'auxiliary':{'title_generation':{'enabled':False}},
        'fallback_providers':[],'agent':{'max_turns':2}}))
    key,password=secrets.token_urlsafe(32),secrets.token_urlsafe(32)
    port=free_port();origin=f'http://127.0.0.1:{free_port()}'
    config=Config(origin,f'http://127.0.0.1:{port}','custom','stalker-check',password,key)
    async def start():
        adapter=APIServerAdapter(PlatformConfig(enabled=True,extra={'host':'127.0.0.1','port':port,'key':key}))
        assert await adapter.connect()
        shell=create_app(config, ROOT/'web/stalker-pwa/dist-live',development_probe=True)
        # Compose the production edge middleware, allowlisted shell and transport
        # with this feature's registered routes; no broad model tool authority.
        app=web.Application(middlewares=list(shell.middlewares),client_max_size=32768)
        app.cleanup_ctx.extend(shell.cleanup_ctx)
        async def admit(req,thread,route):
            assert thread['owner']==req['owner'] and route is None
            return {'provider':'custom','model':'stalker-check','require_model_lock':True}
        from gateway.stalker_extensions import register_context
        from gateway.stalker_activity_routes import register as register_activity
        history=History(home/'stalker-state.db')
        register(app,history,lambda req:SessionRemote(req.app[HERMES]),admit)
        register_context(app,history)
        register_activity(app,history)
        for route in shell.router.routes():
            if route.resource.canonical=='/{name}' and route.method=='GET':
                app.router.add_get('/{name:.*}',route.handler);break
        else:
            raise AssertionError('Missing approved static shell')
        runner=web.AppRunner(app,access_log=None);await runner.setup()
        await web.TCPSite(runner,'127.0.0.1',int(origin.rsplit(':',1)[1])).start()
        return adapter,runner
    adapter,edge=await start()
    try:
        async with async_playwright() as pw:
            browser=await pw.chromium.launch(executable_path=chrome,args=['--disable-background-networking',
                '--disable-component-update','--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
            context=await browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,
                http_credentials={'username':'owner','password':password,'origin':origin})
            await context.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin+'/') else r.abort())
            page=await context.new_page()
            await page.goto(origin)
            async def type_send(text):
                field=page.locator('textarea:visible')
                await field.fill(text)
                await page.get_by_role('button',name='Send message',exact=True).click()
            async def match(text):
                await page.get_by_text(text,exact=True).first.wait_for(timeout=35000)
            async def new_chat():
                await page.get_by_role('button',name='Open chat history').click()
                await page.get_by_role('button',name='New chat').click()
                await page.get_by_placeholder('Message Chat').wait_for()
            await type_send('home one');await match('Receipt home one')
            await new_chat();await type_send('pause first')
            # Observe a genuine partial assistant delta before releasing provider.
            await page.locator('.stalker-richtext').filter(has_text='Receipt').first.wait_for(timeout=35000)
            await context.set_offline(True);await asyncio.sleep(.2);await context.set_offline(False)
            release.set();await match('Receipt pause first')
            await new_chat();await type_send('second chat');await match('Receipt second chat')
            release.clear();await type_send('cancel now')
            await page.locator('.stalker-message-feed').filter(has_text='cancel now').first.wait_for(timeout=10000)
            # The send row morphs into the stop row. Target the actual visible
            # control after its entrance transition, not the inert duplicate.
            stop=page.locator('[data-expanded="false"] .stalker-main-right [aria-label="Stop generating"]')
            await page.wait_for_function('''() => {
                const b=document.querySelector('[data-expanded="false"] .stalker-main-right button[aria-label="Stop generating"]');
                if(!b)return false;const r=b.getBoundingClientRect();
                return b.contains(document.elementFromPoint(r.x+r.width/2,r.y+r.height/2))
            }''')
            await stop.click(timeout=5000)
            await asyncio.sleep(.25);release.set()
            await match('Stopped')
            await page.get_by_placeholder('Message Chat').fill('my draft')
            await edge.cleanup();await adapter.disconnect()
            adapter,edge=await start()
            await page.reload()
            await page.get_by_placeholder('Message Chat').wait_for()
            assert await page.get_by_placeholder('Message Chat').input_value()=='my draft'
            await match('Receipt second chat')
            assert not await page.get_by_text('Receipt pause first',exact=True).count()
            await page.get_by_role('button',name='Open chat history').click()
            await page.get_by_role('button',name='pause first',exact=False).first.click()
            await match('Receipt pause first')
            assert len(calls)==4,calls
            await browser.close()
            print('PASS: 390x844 live PWA + native Hermes/AIAgent, Agent + two Chat histories, partial streaming, offline/online, stop, durable restart + draft. Four local model turns, no replay.')
    finally:
        release.set()
        await edge.cleanup();await adapter.disconnect();await fixture.cleanup()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--chromium',required=True)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as d:
        home=Path(d);isolate(home);asyncio.run(check(home,args.chromium))
