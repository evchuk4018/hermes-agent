"""Exercise the production package on a temporary loopback origin."""
import os
import shutil
import tempfile
import threading
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from playwright.sync_api import sync_playwright, expect


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()


def exercise(browser, root, origin):
    context = browser.new_context(viewport={"width": 390, "height": 844}, is_mobile=True, has_touch=True)
    page = context.new_page()
    page.set_default_timeout(6000)
    errors = []
    page.on("pageerror", lambda error: errors.append(str(error)))
    cdp = context.new_cdp_session(page)
    page.goto(origin)
    page.wait_for_function("navigator.serviceWorker.controller !== null", timeout=15000)
    assert not cdp.send("Page.getAppManifest")["errors"]
    install = cdp.send("Page.getInstallabilityErrors")
    print("Chromium", browser.version, "manifest parsed", install)
    assert not install["installabilityErrors"]
    assert page.get_by_role("tab").count() == 2
    expect(page.get_by_role("tab", name="Agent")).to_have_attribute("aria-selected", "true")

    def shot(name):
        page.wait_for_timeout(550)
        if folder := os.getenv("STALKER_CAPTURES"):
            page.screenshot(path=str(Path(folder) / (name + ".png")))

    def click(name):
        page.get_by_role("button", name=name, exact=True).click()

    def draft():
        return page.get_by_role("textbox", name="Message", exact=True)

    shot("launch")
    click("Open Activity")
    shot("activity")
    click("Close Activity")
    click("Open chat history")
    shot("history")
    click("Settings")
    page.locator(".stalker-install summary").click()
    expect(page.locator(".stalker-install")).to_contain_text("Offline shell ready")
    shot("install")
    click("Mint")
    click("Close settings")
    click("Close chat history")
    page.get_by_role("tab", name="Chat").click()
    assert page.url.endswith("#chat")
    draft().fill("Compare two sample itineraries")
    page.wait_for_timeout(300)
    context.set_offline(True)
    cdp.send("Network.overrideNetworkState", {"offline": True, "latency": 0, "downloadThroughput": 0, "uploadThroughput": 0})
    expect(page.locator(".stalker-network")).to_have_text("Offline")
    page.reload()
    assert not page.evaluate("navigator.onLine")
    expect(draft()).to_have_value("Compare two sample itineraries")
    expect(page.locator(".stalker-network")).to_have_text("Offline")
    shot("chat")
    page.get_by_role("tab", name="Agent").click()
    draft().fill("Plan a sunny weekend")
    page.wait_for_timeout(300)
    page.reload()
    assert not page.evaluate("navigator.onLine")
    expect(draft()).to_have_value("Plan a sunny weekend")
    shot("offline")
    context.set_offline(False)
    cdp.send("Network.overrideNetworkState", {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1})
    expect(page.locator(".stalker-network")).to_have_text("Online")
    shot("reconnect")
    expect(draft()).to_have_value("Plan a sunny weekend")
    click("Quick demos")
    expect(page.get_by_role("button", name="Quick demos")).to_have_attribute("aria-pressed", "true")
    shot("question")
    print("Tabs, Activity, Settings, question, offline drafts, reconnect passed")
    for width, height in [(360, 780), (844, 390), (1280, 900), (390, 844)]:
        page.set_viewport_size({"width": width, "height": height})
        page.wait_for_timeout(250)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(draft()).to_be_in_viewport()
        shot(str(width))
    cdp.send("Emulation.setSafeAreaInsetsOverride", {"insets": {"top": 47, "bottom": 34}})
    assert page.get_by_label("Open chat history").bounding_box()["y"] >= 47
    shot("safe-area")
    draft().focus()
    page.evaluate("""() => {
      Object.defineProperty(visualViewport, 'height', {value: innerHeight - 310})
      visualViewport.dispatchEvent(new Event('resize'))
    }""")
    shot("keyboard")
    box = draft().bounding_box()
    assert box["y"] + box["height"] <= 844 - 310
    print("360, landscape, desktop, safe area and simulated keyboard passed")
    keys = page.evaluate("caches.keys()")
    assert len(keys) == 1
    urls = page.evaluate("async () => (await (await caches.open((await caches.keys())[0])).keys()).map(r=>r.url)")
    assert set(urls) == {origin + str(f.relative_to(root)) for f in root.rglob("*")
                         if f.is_file() and f.name != "sw.js"}
    print("Verified exact shell", len(urls), "files")
    probe = """async () => {
      await (await caches.open('other-app')).put("/sentinel",new Response("keep"))
      await Promise.all(['/api/private','/index.html?demo=1','/elsewhere'].map(path => fetch(path)))
      await fetch('/index.html', {headers:{Authorization:'Bearer synthetic'}})
      await fetch('/api/test', {method:'POST'})
    }"""
    page.evaluate(probe)
    context.set_offline(True)
    cdp.send("Network.overrideNetworkState", {"offline": True, "latency": 0, "downloadThroughput": 0, "uploadThroughput": 0})
    for path in ["/api/private", "/index.html?demo=1", "/elsewhere"]:
        assert page.evaluate("path => fetch(path).then(()=>false,()=>true)", path)
    context.set_offline(False)
    cdp.send("Network.overrideNetworkState", {"offline": False, "latency": 0, "downloadThroughput": -1, "uploadThroughput": -1})
    sw = root / "sw.js"
    original = sw.read_text()
    sw.write_text(original.replace("const version = ", "const version = 'next-' + "))
    page.evaluate("async () => (await navigator.serviceWorker.getRegistration()).update()")
    for _ in range(100):
        if page.evaluate("async () => !!(await navigator.serviceWorker.getRegistration()).waiting"):
            break
        page.wait_for_timeout(100)
    else:
        raise AssertionError("New worker did not reach the waiting state")
    assert len(page.evaluate("caches.keys()")) == 3
    print("Waiting before close",page.evaluate("async () => (await navigator.serviceWorker.ready).waiting?.state"))
    page.close()
    page = context.new_page()
    page.goto(origin)
    page.evaluate("""async () => {
      const reg = await navigator.serviceWorker.ready
      if (reg.active.state !== 'activated') await new Promise(resolve =>
        reg.active.addEventListener('statechange', resolve, {once: true}))
    }""")
    print("Waiting after close",page.evaluate("async () => (await navigator.serviceWorker.ready).waiting?.state"))
    updated = page.evaluate("caches.keys()")
    print("Active caches", updated)
    assert len(updated) == 2 and "other-app" in updated and keys[0] not in updated
    assert page.evaluate("JSON.parse(localStorage['stalker.preferences.v1']).accent") == "#79D9B5"
    page.goto(origin + "#chat")
    expect(draft()).to_have_value("Compare two sample itineraries")
    print("Update waited for close, preserved Chat and theme, removed only old shell")
    # A non-shell URL must not turn into an offline copy of the app.
    context.set_offline(True)
    from playwright.sync_api import Error
    try:
        page.goto(origin + "unrelated")
    except Error as error:
        assert "ERR_INTERNET_DISCONNECTED" in str(error)
    else:
        raise AssertionError("Unexpected offline navigation fallback")
    assert not errors, errors
    context.close()


with tempfile.TemporaryDirectory() as tmp, sync_playwright() as playwright:
    root = Path(tmp) / "site"
    shutil.copytree(Path(__file__).parent / "dist", root)
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=root)) as server:
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = playwright.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        origin = f"http://127.0.0.1:{server.server_port}/"
        exercise(browser, root, origin)
        nested = root / "preview"
        shutil.copytree(Path(__file__).parent / "dist", nested)
        context = browser.new_context()
        page = context.new_page()
        page.goto(origin + "preview/#chat")
        scope = page.evaluate("async () => (await navigator.serviceWorker.ready).scope")
        assert scope == origin + "preview/"
        context.set_offline(True)
        page.reload()
        expect(page.get_by_role("tab", name="Chat")).to_have_attribute("aria-selected", "true")
        context.close()
        print("Offline unrelated navigation blocked and scoped /preview/#chat reload passed")
        browser.close()
        server.shutdown()
