"""390x844 production live shell check against deterministic loopback API.

No provider, homelab, remote requests or paid model calls.
Run after building the live PWA; supply a Chromium binary.
"""
import argparse
import asyncio
from pathlib import Path

from aiohttp import web
from playwright.async_api import async_playwright, expect

DIST = Path(__file__).resolve().parent / "dist-live"


async def check(chrome, captures):
    healthy = True
    calls = []
    thread = {"id": "stalker_" + "1" * 32, "mode": "agent", "title": "Agent", "readId": 0}

    async def api(req):
        nonlocal healthy
        path = req.match_info["path"]
        calls.append((req.method, path))
        if path == "status":
            await asyncio.sleep(.24)
            return web.json_response({"ready": healthy}, status=200 if healthy else 503)
        if path == "agent":
            return web.json_response(thread)
        if path == "chats":
            return web.json_response({"chats": [], "next": None})
        if path == "providers":
            return web.json_response({
                "routes": [{"id": "desk", "provider": "custom:desk", "model": "fixture",
                            "status": "configured", "capabilities": []}],
                "defaults": {"agent": "desk", "chat": "desk"},
            })
        if path.endswith("/messages"):
            return web.json_response({"messages": [], "nextOffset": None})
        if path.endswith("/files"):
            return web.json_response({"files": []})
        if path.endswith("/activity") or path.startswith("activity"):
            return web.json_response({"items": [], "cursor": None, "revision": 0})
        return web.json_response({"error": "fixture_unhandled"}, status=404)

    async def index(req):
        return web.FileResponse(DIST / "index.html")

    app = web.Application()
    app.router.add_route("*", "/api/stalker/{path:.*}", api)
    app.router.add_static("/assets/", DIST / "assets")
    app.router.add_get("/", index)
    app.router.add_static("/", DIST)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    origin = f"http://127.0.0.1:{port}"
    try:
        async with async_playwright() as pw:
            browser = await pw.chromium.launch(executable_path=chrome,
                                               args=["--no-sandbox", "--disable-background-networking"])
            context = await browser.new_context(viewport={"width":390, "height":844}, is_mobile=True,
                                                has_touch=True, device_scale_factor=1)
            await context.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())
            page = await context.new_page()
            await page.goto(origin)
            draft = page.get_by_placeholder("Message Agent")
            await expect(draft).to_be_visible()
            retry = page.get_by_role("button", name="Retry connection")
            notice = page.locator(".stalker-disconnected")
            await expect(notice).to_have_count(0)
            if captures:
                await page.screenshot(path=str(captures / "28-connected.png"))
            await draft.fill("Retain this draft")
            await draft.blur()
            # Browser network loss suspends sends. An explicit retry may probe but never sends.
            await context.set_offline(True)
            await expect(notice).to_be_visible()
            await expect(retry).to_be_enabled()
            await retry.click()
            await expect(notice).to_be_visible()
            await expect(draft).to_have_value("Retain this draft")
            await expect(page.get_by_role("button", name="Send message")).to_be_disabled()
            if captures:
                await page.screenshot(path=str(captures / "28-disconnected.png"))
            # Back online, but the upstream health check still fails.
            healthy = False
            await context.set_offline(False)
            await expect(retry).to_be_enabled()
            await page.wait_for_timeout(450)
            await expect(notice).to_be_visible()
            # Retry verifies readiness, then removes the entire fallback affordance.
            healthy = True
            await retry.click()
            await expect(retry).to_be_disabled()
            if captures:
                await page.screenshot(path=str(captures / "28-reconnecting.png"))
            await expect(notice).to_have_count(0)
            await expect(draft).to_have_value("Retain this draft")
            await expect(page.get_by_role("button", name="Send message")).to_be_enabled()
            assert not any(method == "POST" and path.endswith("/runs") for method, path in calls)
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if captures:
                await page.screenshot(path=str(captures / "28-recovered.png"))
            await browser.close()
            print("PASS: 390x844 live shell; quiet healthy state, offline disabled send, upstream still down after online, retry spinner, verified recovery, draft retained, no replay.")
    finally:
        await runner.cleanup()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--chromium", required=True)
    parser.add_argument("--captures", type=Path)
    args = parser.parse_args()
    if args.captures:
        args.captures.mkdir(parents=True, exist_ok=True)
    asyncio.run(check(args.chromium, args.captures))
