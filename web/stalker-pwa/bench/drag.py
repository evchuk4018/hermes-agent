import sys
import os
import threading
from playwright.sync_api import sync_playwright
from bench import Handler, ThreadingHTTPServer, partial

with (
    sync_playwright() as pw,
    ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=sys.argv[1])) as server,
):
    threading.Thread(target=server.serve_forever, daemon=True).start()
    b = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
    c = b.new_context(
        viewport=dict(width=390, height=844), is_mobile=True, has_touch=True, device_scale_factor=2
    )
    p = c.new_page()
    d = c.new_cdp_session(p)
    p.goto(f"http://127.0.0.1:{server.server_port}/#chat")
    p.wait_for_function("!!navigator.serviceWorker.controller")
    p.evaluate("""()=>{
 window.events=[]
 for(let k of ['pointerdown','pointerup','pointercancel','click','touchend','touchcancel','touchstart','lostpointercapture'])addEventListener(k,e=>{
  events.push([k,Math.round(e.timeStamp),e.target.closest('button')?.ariaLabel,e.pointerId,e.defaultPrevented,e.target.nodeName])
 },true)
 }""")

    def touch(kind, x):
        d.send(
            "Input.dispatchTouchEvent",
            dict(type="touch" + kind, touchPoints=[] if kind == "End" else [dict(x=x, y=350)]),
        )

    for wait in [120, 200, 250, 400, 600]:
        p.wait_for_timeout(550)
        p.evaluate("events=[]")
        touch("Start", 9)
        for i in range(1, 13):
            touch("Move", 9 + 390 * 0.067 * i)
        touch("End", 0)
        p.wait_for_function('!document.querySelector("[data-settling]")')
        p.wait_for_timeout(wait)
        p.get_by_role("button", name="Search chats", exact=True).tap()
        p.wait_for_timeout(350)
        print(
            wait,
            p.get_by_label("Back from chat search").count(),
            p.evaluate("events.slice(-9)"),
            flush=True,
        )
        p.get_by_role("button", name="Close chat history", exact=True).tap()
    b.close()
