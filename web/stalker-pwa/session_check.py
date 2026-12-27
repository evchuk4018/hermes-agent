"""Loopback-only browser → actual Hermes → synthetic streaming provider; no paid keys.

Run after `npm run build:stalker -- --live` with a local Chromium executable.
Exercises the approved mobile shell through the same edge auth & lifecycle routers.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import tempfile
from contextlib import suppress

from bridge_check import ROOT, isolate, free_port, private_test_profile


async def check(home, chrome):
    from aiohttp import web
    from playwright.async_api import async_playwright
    from gateway.config import PlatformConfig
    from gateway.platforms.api_server import APIServerAdapter
    from gateway.stalker_bridge import Config, create_app

    calls=[]
    release=asyncio.Event()
    async def completion(req):
        body=await req.json()
        assert body['model']=='stalker-check' and not body.get('tools')
        prompt=[m['content'] for m in body['messages'] if m['role']=='user'][-1]
        assert 'Local measurement fixture.' not in json.dumps(body['messages'])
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
    aliases = private_test_profile(home, provider_port, workspace=True)
    key, password, token = [secrets.token_urlsafe(32) for _ in range(3)]
    os.environ['STALKER_PRIVATE_BRIDGE_TOKEN'] = token
    port=free_port();origin=f'http://127.0.0.1:{free_port()}'
    config=Config(origin,f'http://127.0.0.1:{port}',None,None,password,key,stalker_bridge_token=token)
    async def start():
        adapter=APIServerAdapter(PlatformConfig(enabled=True,extra={
            'host':'127.0.0.1','port':port,'key':key,'model_routes':aliases,'stalker_private_profile':'default'}))
        assert await adapter.connect()
        app=create_app(config, ROOT/'web/stalker-pwa/dist-live',state_dir=home/'stalker-edge')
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
            await new_chat()
            # Explicit files belong only to this Chat. Creating/downloading an
            # artifact must not leak its source bytes into the model prompt.
            await page.get_by_label('Attach files', exact=True).set_input_files({
                'name':'counts.txt','mimeType':'text/plain','buffer':b'Local measurement fixture.\nTwo lines.\n'})
            source=page.get_by_role('group',name='counts.txt',exact=True)
            await source.get_by_role('button',name='Summarize counts.txt').click()
            artifact=page.get_by_role('group',name='Text summary.pdf',exact=True)
            async with page.expect_download() as pending_download:
                await artifact.get_by_role('link').click()
            downloaded=await pending_download.value
            assert downloaded.suggested_filename=='Text summary.pdf'
            assert Path(await downloaded.path()).read_bytes().startswith(b'%PDF-')
            assert len(calls)==1
            await type_send('pause first')
            # Observe a genuine partial assistant delta before releasing provider.
            await page.locator('.stalker-richtext').filter(has_text='Receipt').first.wait_for(timeout=35000)
            await context.set_offline(True);await asyncio.sleep(.2);await context.set_offline(False)
            release.set();await match('Receipt pause first')
            await new_chat()
            assert not await page.get_by_role('group',name='counts.txt',exact=True).count()
            await type_send('second chat');await match('Receipt second chat')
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
            await page.get_by_role('group',name='Text summary.pdf',exact=True).wait_for()
            assert len(calls)==4,calls
            await browser.close()
            print('PASS: 390x844 live PWA + native Hermes/AIAgent, Agent + two Chat histories, partial streaming, offline/online, stop, durable restart + draft + session-scoped downloadable PDF. Four local model turns, no replay.')
    finally:
        release.set()
        await edge.cleanup();await adapter.disconnect();await fixture.cleanup()


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--chromium',required=True)
    args=parser.parse_args()
    with tempfile.TemporaryDirectory() as d:
        home=Path(d);isolate(home);asyncio.run(check(home,args.chromium))
