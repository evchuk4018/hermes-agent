import asyncio, hmac, os, tempfile, secrets, subprocess, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from aiohttp import web, BasicAuth
from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))


async def main():
    with tempfile.TemporaryDirectory(prefix="stalker25-browser-home-") as home:
        # Set a fresh profile before importing any Hermes code.
        from pathlib import Path

        assets = Path(home) / "qa-build"
        subprocess.run(
            [
                str(ROOT / "node_modules/.bin/esbuild"),
                str(ROOT / "docs/stalker/reviews/backend-25-browser-qa.tsx"),
                "--bundle",
                "--jsx=automatic",
                "--loader:.woff2=file",
                "--loader:.woff=file",
                "--loader:.ttf=file",
                "--outdir=" + str(assets),
            ],
            cwd=ROOT,
            check=True,
        )
        os.environ["HERMES_HOME"] = home
        os.environ["HERMES_TIMEZONE"] = "UTC"
        from gateway import stalker_history as history_module
        from cron import jobs, scheduler
        from gateway.stalker_activity import Activity
        from gateway import stalker_activity as mod
        from gateway.stalker_activity_routes import register
        from hermes_time import reset_cache

        reset_cache()
        activity = Activity()
        history = history_module.History(Path(home) / "local-history.db")
        sid = history.allocate("owner", "agent")["id"]
        history.mark_ready("owner", sid)
        password = secrets.token_urlsafe(24)
        expected = BasicAuth("owner", password).encode()
        origin = ""

        @web.middleware
        async def auth(req, handler):
            if not hmac.compare_digest(req.headers.get("Authorization", ""), expected):
                return web.Response(
                    status=401,
                    headers={"WWW-Authenticate": 'Basic realm="activity-test"'},
                )
            if req.method != "GET" and req.headers.get("Origin") != origin:
                raise web.HTTPForbidden()
            req["owner"] = "owner"
            return await handler(req)

        app = web.Application(middlewares=[auth])
        register(app, history, activity)

        async def shell(req):
            return web.Response(
                text='<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="stylesheet" href="/backend-25-browser-qa.css"><div id="root"></div><script type="module" src="/backend-25-browser-qa.js"></script>',
                content_type="text/html",
            )

        app.router.add_get("/", shell)

        for file in ("backend-25-browser-qa.js", "backend-25-browser-qa.css"):

            async def asset(req, file=file):
                return web.FileResponse(assets / file)

            app.router.add_get("/" + file, asset)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        origin = "http://127.0.0.1:" + str(site._server.sockets[0].getsockname()[1])
        try:
            async with async_playwright() as p:
                browser = await p.chromium.launch(
                    executable_path=os.environ.get("STALKER_QA_CHROMIUM"),
                    args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu"],
                )
                context = await browser.new_context(
                    http_credentials={"username": "owner", "password": password},
                    viewport={"width": 390, "height": 844},
                    timezone_id="UTC",
                )
                page = await context.new_page()
                errors = []
                page.on("pageerror", lambda error: errors.append(str(error)))
                url = f"{origin}/?sid={sid}"
                await page.goto(url)
                await page.get_by_role("button", name="Open Activity").click()
                await page.get_by_role("button", name="Activity options").click()
                await page.get_by_role("button", name="New reminder").click()
                await page.get_by_label("Reminder", exact=True).fill(
                    "Local browser check"
                )
                until = (datetime.now(timezone.utc) + timedelta(minutes=10)).strftime(
                    "%Y-%m-%dT%H:%M"
                )
                await page.get_by_label("Date and time").fill(until)
                await page.get_by_role("button", name="Schedule", exact=True).click()
                await page.get_by_role("heading", name="Local browser check").wait_for(
                    timeout=10000
                )
                await page.close()

                def tick():
                    with jobs.use_cron_store(home):
                        active = jobs.list_jobs()
                        assert len(active) == 1
                        assert jobs.trigger_job(active[0]["id"])
                        assert scheduler.tick(verbose=False, sync=True) == 1

                await asyncio.to_thread(tick)
                # Exercise the same real ledger after quiet-hours release using a fixed policy clock.
                mod._now = lambda: datetime.now(timezone.utc).replace(hour=12)
                page = await context.new_page()
                await page.goto(url)
                await page.get_by_text("Local browser check", exact=True).wait_for()
                notice = await page.locator("[data-message-id]").all()
                assert len(notice) == 1
                message_id = await notice[0].get_attribute("data-message-id")
                await page.reload()
                await page.locator(f'[data-message-id="{message_id}"]').wait_for()
                assert await page.locator("[data-message-id]").count() == 1
                await page.get_by_role("button", name="Open Activity").click()
                await page.get_by_role("button", name="Activity options").click()
                await page.get_by_role("button", name="New reminder").click()
                await page.get_by_label("Reminder", exact=True).fill(
                    "Cancel in browser"
                )
                await page.get_by_label("Date and time").fill(until)
                await page.get_by_role("button", name="Schedule", exact=True).click()
                await page.get_by_role("heading", name="Cancel in browser").wait_for()
                page.on("dialog", lambda d: d.accept())
                # Current detail offers cancel action; confirm through native UI.
                await page.get_by_role("button", name="Cancel", exact=True).click()
                await page.locator(
                    '.activity-status[data-status="canceled"]'
                ).wait_for()
                assert not errors, errors
                await browser.close()
                print(
                    "PASS: existing Activity 390x844 real browser scheduling, disconnect, native cron dispatch, stable notification after reload, and cancellation; actual #20 History + test-only auth middleware."
                )
        finally:
            await runner.cleanup()


asyncio.run(main())
