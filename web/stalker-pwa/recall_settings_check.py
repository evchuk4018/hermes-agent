"""Explicit memory consent E2E: real built PWA, native SessionDB, synthetic owner data."""
import argparse
import asyncio
from pathlib import Path
import secrets
import tempfile
from bridge_check import ROOT,free_port,isolate


async def check(home,chromium):
    from aiohttp import web
    from aiohttp.test_utils import TestServer
    from playwright.async_api import async_playwright
    from gateway.config import PlatformConfig
    from gateway.platforms.api_server import APIServerAdapter
    from gateway.stalker_bridge import Config,HERMES,create_app
    from gateway.stalker_extensions import register_context
    from gateway.stalker_history import History
    from gateway.stalker_routes import register
    from gateway.stalker_session_remote import SessionRemote
    from hermes_state import SessionDB
    from tests.gateway.test_session_api import _create_session_app
    history=History(home/'registry');writer=SessionDB(home/'state.db')
    reader=SessionDB(home/'state.db',read_only=True);sid={}
    for mode,title in [('agent','Agent'),('chat','Training notes'),('chat','Private notes')]:
        row=history.allocate('owner',mode)
        sid[title]=row['id'];writer.create_session(row['id'],'hermes_browser');history.mark_ready('owner',row['id'])
        if mode=='chat':history.title('owner',row['id'],title)
    writer.append_message(sid['Training notes'],'user','Use a concise training log')
    writer.append_message(sid['Private notes'],'user','Keep private training notes here')
    password,key=secrets.token_urlsafe(32),secrets.token_urlsafe(32)
    upstream=APIServerAdapter(PlatformConfig(enabled=True,extra={'key':key}));upstream._session_db=writer
    async with TestServer(_create_session_app(upstream)) as native:
        port=free_port();origin='http://127.0.0.1:'+str(port)
        cfg=Config(origin,str(native.make_url('')).rstrip('/'),'custom','local-test',password,key)
        shell=create_app(cfg,ROOT/'web/stalker-pwa/dist-live')
        app=web.Application(middlewares=list(shell.middlewares),client_max_size=32768)
        app.cleanup_ctx.extend(shell.cleanup_ctx)
        async def deny(*args):raise web.HTTPForbidden()
        register(app,history,lambda req:SessionRemote(req.app[HERMES]),deny)
        register_context(app,history,sessions=reader)
        for route in shell.router.routes():
            if route.resource.canonical=='/{name}' and route.method=='GET':
                app.router.add_get('/{name:.*}',route.handler);break
        else:raise AssertionError('Missing built shell')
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
                await page.get_by_text('No matching shared messages.').wait_for()
                await close();await training();await settings()
                shared=page.get_by_role('checkbox',name='Share this chat with Agent')
                assert not await shared.is_checked()
                await shared.click()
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
                await settings()
                await page.get_by_role('button',name='Forget training-style').click()
                await page.get_by_role('button',name='Forget training-style').wait_for(state='detached')
                await close();await training();await settings();await shared.click()
                await page.get_by_role('combobox',name='Source message').wait_for(state='detached')
                await close();await page.reload();await page.get_by_placeholder('Message Chat').wait_for();await settings()
                assert not await shared.is_checked()
                await close();await agent();await settings();await search()
                await page.get_by_text('No matching shared messages.').wait_for()
                await browser.close()
                print('PASS: 390x844 live PWA, scoped private & shared Chat history, explicit opt-in, pin, source search, forget, revocation after reload; zero model calls.')
        finally:
            await server.cleanup()
    reader.close();writer.close()


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--chromium',required=True)
    with tempfile.TemporaryDirectory() as d:
        home=Path(d);isolate(home);asyncio.run(check(home,p.parse_args().chromium))
