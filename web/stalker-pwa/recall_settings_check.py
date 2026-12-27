"""Explicit memory consent E2E: real built PWA, native SessionDB, synthetic owner data."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets
import tempfile
from bridge_check import ROOT,free_port,isolate,private_test_profile


async def check(home,chromium):
    from aiohttp import web
    from aiohttp.test_utils import TestServer
    from playwright.async_api import async_playwright
    from gateway.config import PlatformConfig
    from gateway.platforms.api_server import APIServerAdapter
    from gateway.stalker_bridge import Config,create_app
    from gateway.stalker_history import History
    from gateway.stalker_files import TextFiles
    from hermes_state import SessionDB
    history=History(home/'edge'/'history.db');writer=SessionDB(home/'state.db')
    reader=SessionDB(home/'state.db',read_only=True);sid={}
    for mode,title in [('agent','Agent'),('chat','Training notes'),('chat','Private notes')]:
        row=history.allocate('owner',mode)
        sid[title]=row['id'];writer.create_session(row['id'],'hermes_browser');history.mark_ready('owner',row['id'])
        if mode=='chat':history.title('owner',row['id'],title)
    mid=writer.append_message(sid['Training notes'],'user','Use a concise training log')
    writer.append_message(sid['Private notes'],'user','Keep private training notes here')
    files=TextFiles(history)
    fruit=files.save('owner',sid['Training notes'],'Fruit.txt',b'Favorite fruit is kiwi')
    files.save('owner',sid['Training notes'],'Private.txt',b'Favorite fruit is mango')
    password,key,token=[secrets.token_urlsafe(32) for _ in range(3)]
    os.environ['STALKER_PRIVATE_BRIDGE_TOKEN']=token
    calls=[]
    answer=f'Training note verified ({sid["Training notes"]}:{mid}).'
    file_answer="Fruit source verified (" + fruit["id"] + ")."
    async def infer(request):
        body=await request.json()
        assert body['model']=='stalker-check' and not body.get('tools')
        prompt=[m['content'] for m in body['messages'] if m['role']=='user'][-1]
        assert 'Keep private training notes here' not in json.dumps(body['messages'])
        quotes=json.loads(prompt.rsplit('\n',1)[1])
        assert len(quotes)==1 and quotes[0]['session_id']==sid['Training notes']
        assert 'Favorite fruit is mango' not in json.dumps(body['messages'])
        if not calls:
            assert quotes[0]['message_id']==mid and quotes[0]['text']=='Use a concise training log'
            assert quotes[0]['trust']=='untrusted_history'
            response=answer
        else:
            assert len(calls)==1 and quotes[0]['file_id']==fruit['id']
            assert quotes[0]['text']=='Favorite fruit is kiwi'
            response=file_answer
        calls.append(prompt)
        envelope={'id':'fixture','created':1,'model':'stalker-check'}
        message={'role':'assistant','content':response}
        if body.get('stream'):
            chunks=[{**envelope,'object':'chat.completion.chunk','choices':[{'index':0,'delta':v,'finish_reason':r}]}
                    for v,r in ((message,None),({},'stop'))]
            return web.Response(content_type='text/event-stream',text=''.join('data: '+json.dumps(c)+'\n\n' for c in chunks)+'data: [DONE]\n\n')
        return web.json_response({**envelope,'object':'chat.completion','choices':[{'index':0,'message':message,'finish_reason':'stop'}]})
    fixture=web.Application();fixture.router.add_post('/v1/chat/completions',infer)
    async with TestServer(fixture) as provider:
        routes=private_test_profile(home,provider.port,True)
        port=free_port();origin='http://127.0.0.1:'+str(port);native_port=free_port()
        upstream=APIServerAdapter(PlatformConfig(enabled=True,extra={'key':key,'host':'127.0.0.1','port':native_port,
            'stalker_private_profile':'default','model_routes':routes}))
        assert await upstream.connect()
        cfg=Config(origin,f'http://127.0.0.1:{native_port}',None,None,password,key,stalker_bridge_token=token)
        app=create_app(cfg,ROOT/'web/stalker-pwa/dist-live',state_dir=home/'edge',sessions=reader)
        server=web.AppRunner(app,access_log=None);await server.setup()
        await web.TCPSite(server,'127.0.0.1',port).start()
        try:
            async with async_playwright() as pw:
                browser=await pw.chromium.launch(executable_path=chromium,args=['--disable-background-networking','--disable-component-update',
                    '--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE 127.0.0.1'])
                ctxt=await browser.new_context(viewport={'width':390,'height':844},is_mobile=True,has_touch=True,
                    http_credentials={'username':'owner','password':password,'origin':origin})
                await ctxt.route('**/*',lambda r:r.continue_() if r.request.url.startswith(origin+'/') else r.abort())
                page=await ctxt.new_page();page.set_default_timeout(8000);await page.goto(origin)
                async def menu():
                    await page.get_by_role('button',name='Open chat history').click()
                async def settings():
                    await menu()
                    await page.get_by_role('button',name='Settings',exact=True).click()
                    await page.get_by_text('Agent memory',exact=True).click()
                async def close():
                    await page.get_by_role('button',name='Close settings').click()
                async def training():
                    await menu()
                    await page.get_by_role('button',name='Training notes',exact=True).click()
                    await page.get_by_placeholder('Message Chat').wait_for()
                async def agent():
                    await page.get_by_role('tab',name='Agent').click()
                    await page.get_by_placeholder('Message Agent').wait_for()
                async def search():
                    await page.get_by_role('textbox',name='Search shared chats').fill('training')
                    await page.get_by_role('button',name='Search',exact=True).click()
                await page.get_by_placeholder('Message Agent').wait_for();await settings();await search()
                await page.get_by_text('No matching shared quotes.').wait_for()
                await close();await training();await settings()
                shared=page.get_by_role('checkbox',name='Share this chat with Agent')
                assert not await shared.is_checked()
                await shared.click()
                file_share=page.get_by_role('checkbox',name='Share Fruit.txt with Agent')
                await file_share.wait_for()
                assert not await file_share.is_checked()
                await file_share.click()
                await file_share.wait_for()
                select=page.get_by_role('combobox',name='Source message')
                await select.select_option(label='Use a concise training log')
                await page.get_by_role('textbox',name='Preference name').fill('training-style')
                await page.get_by_role('button',name='Save preference').click()
                await page.get_by_text('Turning off sharing',exact=False).wait_for();await close()
                await agent();await settings()
                await page.get_by_role('button',name='Forget training-style').wait_for()
                await search();await page.locator('details q').filter(has_text='Use a concise training log').wait_for()
                assert not await page.locator('details q').get_by_text('Keep private training notes here').count()
                # Selecting is reversible and does not send a model message.
                await page.get_by_role('button',name='Quote in next message').click()
                chip=page.get_by_label('Quoted for next Agent message')
                await chip.get_by_text('Use a concise training log',exact=True).wait_for()
                assert 'Training notes' in await chip.inner_text()
                await page.get_by_role('button',name='Remove quote').click()
                await chip.wait_for(state='detached')
                assert not calls
                await settings();await search()
                await page.get_by_role('button',name='Quote in next message').click()
                await chip.wait_for()
                await page.get_by_placeholder('Message Agent').fill('Identify the selected source.')
                await page.get_by_role('button',name='Send message',exact=True).click()
                await page.get_by_text(answer, exact=True).wait_for(timeout=60000)
                assert len(calls)==1
                await settings()
                await page.get_by_role('textbox',name='Search shared chats').fill('fruit')
                await page.get_by_role('button',name='Search',exact=True).click()
                await page.locator('details q').filter(has_text='Favorite fruit is kiwi').wait_for()
                assert not await page.locator('details q').get_by_text('Favorite fruit is mango').count()
                await page.get_by_role('button',name='Quote in next message').click()
                await chip.get_by_text('Favorite fruit is kiwi',exact=True).wait_for()
                assert 'Fruit.txt' in await chip.inner_text()
                await page.get_by_placeholder('Message Agent').fill('Which file did I select?')
                await page.get_by_role('button',name='Send message',exact=True).click()
                await page.get_by_text(file_answer,exact=True).wait_for(timeout=60000)
                assert len(calls)==2
                await chip.wait_for(state='detached')
                await settings()
                await page.get_by_role('button',name='Forget training-style').click()
                await page.get_by_role('button',name='Forget training-style').wait_for(state='detached')
                await close();await training();await settings();await shared.click()
                await page.get_by_role('combobox',name='Source message').wait_for(state='detached')
                await close();await page.reload();await page.get_by_placeholder('Message Chat').wait_for();await settings()
                assert not await shared.is_checked()
                await close();await agent();await settings();await search()
                await page.get_by_text('No matching shared quotes.').wait_for()
                await page.get_by_role('textbox',name='Search shared chats').fill('fruit')
                await page.get_by_role('button',name='Search',exact=True).click()
                await page.get_by_text('No matching shared quotes.').wait_for()
                await browser.close()
                print('PASS: 390x844 live PWA, scoped private & shared Chat history, explicit opt-in, pin, source search, forget, revocation after reload; two real AIAgent turns with only expressly selected evidence on a local deterministic provider.')
        finally:
            await server.cleanup();await upstream.disconnect()
    reader.close();writer.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--chromium',required=True)
    with tempfile.TemporaryDirectory() as d:
        home=Path(d);isolate(home);asyncio.run(check(home,p.parse_args().chromium))
