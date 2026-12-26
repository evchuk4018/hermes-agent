"""Run with Python Playwright, e.g. CHROMIUM=/tmp/chromium python bench.py dist out 5."""

import base64
import gzip
import json
import os
import platform
import sys
import threading
from functools import partial
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from playwright.sync_api import sync_playwright


class Handler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    request_queue_size = 64


INIT = """
window.SpeechRecognition=class { start(){setTimeout(()=>this.onstart?.(),10)} abort(){} stop(){this.onend?.()} }
window.sample={frames:[],tasks:[],shifts:[],inputs:[],scroll:[],events:[],animations:[]}
window.phase='launch'
for (let [kind,key] of [['longtask','tasks'],['layout-shift','shifts'],['event','events']])
 new PerformanceObserver(l=>l.getEntries().forEach(e=>sample[key].push([phase,e.name,e.startTime,e.duration,e.value,e.hadRecentInput]))).observe({type:kind,buffered:true,durationThreshold:16})
let last
function frame(t){
 if(last)sample.frames.push([phase,t,t-last])
 last=t;requestAnimationFrame(frame)
}
requestAnimationFrame(frame)
for(let kind of ['pointerdown','click','keydown','input','focusin','inset','pointermove'])
 addEventListener(kind,e=>{
   let name=phase,start=e.timeStamp, entered=performance.now()
   requestAnimationFrame(()=>setTimeout(()=>sample.inputs.push([name,kind,start,entered-start,performance.now()-start]),0))
 },true)
for(let kind of ['transitionend','animationend'])addEventListener(kind,e=>sample.animations.push([phase,e.propertyName||e.animationName,e.timeStamp,e.elapsedTime]))
addEventListener('scroll',e=>{if(e.target.classList?.contains('stalker-panel-scroll')) sample.scroll.push([phase,e.timeStamp,e.target.scrollTop])},true)
let obs=new MutationObserver(()=>{
 if(!sample.mount && document.querySelector('[data-active=true] textarea')){
    sample.mount=performance.now()
    requestAnimationFrame(()=>setTimeout(()=>sample.ready=performance.now(),0))
 }
 if(phase==='send'||phase==='stopSend'){
   let word=document.querySelector('[data-active=true] [data-message-status=generating] .stalker-flow-word')
   if(word && !sample[phase])sample[phase]=performance.now()
   if(phase==='send' && word) sample.lastWord=performance.now()
   if(phase==='send' && sample.send && !word && !sample.complete)sample.complete=performance.now()
 }
})
obs.observe(document,{childList:true,subtree:true,attributes:true,attributeFilter:['data-message-status']})
"""


def history():
    return dict(
        version=1,
        selected="thread0",
        threads=[
            dict(
                id=f"thread{i}",
                title=f"Garden notes {i}",
                pinned=i == 0,
                updatedAt=100 - i,
                modelId="fixture-flash",
                messages=[
                    dict(
                        id=f"thread{i}-msg-{j}",
                        role="assistant" if j % 2 else "user",
                        status="completed",
                        content=f"Plan {i + 1}, entry {j + 1}. "
                        + (
                            "Grow **blue flowers** in a bright spot and water regularly."
                            if j % 2
                            else "How much light will the seedlings need?"
                        ),
                    )
                    for j in range(80 if not i else 12)
                ],
                draft="",
                attachments=[],
                scrollTop=None,
            )
            for i in range(24)
        ],
    )


def run(browser, url, width, height, rate, large, mode):
    c = browser.new_context(
        viewport=dict(width=width, height=height),
        is_mobile=True,
        has_touch=True,
        device_scale_factor=2,
        permissions=["clipboard-write", "clipboard-read"],
    )
    p = c.new_page()
    p.set_default_timeout(18000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    d = c.new_cdp_session(p)
    d.send("Emulation.setCPUThrottlingRate", dict(rate=rate))
    d.send("Performance.enable")

    def perf():
        return {
            m["name"]: m["value"]
            for m in d.send("Performance.getMetrics")["metrics"]
            if m["name"]
            in [
                "Nodes",
                "LayoutCount",
                "RecalcStyleCount",
                "LayoutDuration",
                "RecalcStyleDuration",
                "ScriptDuration",
                "TaskDuration",
                "JSHeapUsedSize",
            ]
        }

    p.add_init_script(INIT)

    def launch():
        p.wait_for_function("!!window.sample?.ready")
        return (
            p.evaluate(
                """()=>({ready:sample.ready,mount:sample.mount,fcp:performance.getEntriesByName('first-contentful-paint')[0]?.startTime,tasks:sample.tasks,assets:performance.getEntriesByType('resource').map(e=>[e.name.split('/').pop(),e.decodedBodySize]),dpr:devicePixelRatio,zoom:visualViewport.scale,panels:document.querySelectorAll('[data-stalker-panel]').length})"""
            )
            | perf()
        )

    p.goto(url)
    p.wait_for_function("navigator.serviceWorker.controller !== null", timeout=20000)
    cold = launch()
    if large:
        p.evaluate("h=>sessionStorage.seed=JSON.stringify(h)", history())
        p.add_init_script(
            "if(sessionStorage.seed){localStorage['stalker-chat-history-v1']=sessionStorage.seed;delete sessionStorage.seed}"
        )
    p.add_init_script("""addEventListener('scroll',e=>{
        if(e.target.matches?.('[data-active=true] .stalker-panel-scroll'))
            (sample.visibleScroll??=[]).push([phase,e.timeStamp,e.target.scrollTop])
        },true)""")
    p.reload()
    warm = launch()
    if large:
        assert (
            p.evaluate("JSON.parse(localStorage['stalker-chat-history-v1']).threads.length") == 24
        )
    pause = p.wait_for_timeout
    pause(520)
    if mode == "trace":
        chunks = []
        d.on("Tracing.dataCollected", lambda e: chunks.extend(e["value"]))
        d.send(
            "Tracing.start",
            dict(
                categories="devtools.timeline,blink.user_timing,cc,loading",
                transferMode="ReportEvents",
            ),
        )
    if mode == "film":

        def save(e):
            d.send("Page.screencastFrameAck", {"sessionId": e["sessionId"]})
            (out / f"{e['metadata']['timestamp']:.5f}.jpg").write_bytes(base64.b64decode(e["data"]))

        d.on("Page.screencastFrame", save)
        d.send(
            "Page.startScreencast", dict(format="jpeg", quality=94, maxWidth=780, maxHeight=1688)
        )
        pause(2000)

    def shot(tag):
        if mode == "film":
            p.screenshot(path=out / (tag + ".png"))

    def mark(s):
        p.evaluate("s=>{phase=s;performance.mark(s)}", s)

    def press(key, label, ms=120, role="button"):
        mark(key)
        scope = (
            p.locator("[data-stalker-panel][data-active=true]")
            if isinstance(label, str)
            and label
            in ["Start voice input", "Cancel voice input", "Send message", "Stop generating"]
            else p
        )
        el = scope.get_by_role(role, name=label, exact=True) if isinstance(label, str) else label
        el.tap()
        pause(ms)

    def inset(n):
        mark("inset" + str(n))
        p.evaluate(
            """n=>{dispatchEvent(new Event('inset'));Object.defineProperty(visualViewport,'height',{configurable:true,value:innerHeight-n});visualViewport.dispatchEvent(new Event('resize'))}""",
            n,
        )
        pause(230)

    start = perf()
    shot("launch")
    press("question", "Quick demos")
    assert p.get_by_role("button", name="Quick demos").get_attribute("aria-pressed") == "true"
    press("activity", "Open Activity", 500)
    shot("activity")
    press("detail", p.locator(".activity-row").first, 300)
    shot("task")
    press("back", "Back to Activity", 285)
    press("return", "Close Activity", 500)
    press("voice", "Start voice input", 220)
    shot("voice")
    press("cancel", "Cancel voice input", 200)
    box = p.locator("[data-stalker-panel][data-active=true]").get_by_role(
        "textbox", name="Message", exact=True
    )
    press("focus", box, 230)
    inset(280)
    mark("type")
    p.keyboard.type("Blue sky", delay=38)
    shot("keyboard")
    assert box.input_value() == "Blue sky"
    b = box.bounding_box()
    assert b["y"] + b["height"] <= height - 279, b
    inset(0)
    if mode == "film":
        p.locator("[data-active=true] input[type=file]").set_input_files(
            [dict(name="Sample-data.csv", mimeType="text/csv", buffer=b"")]
        )
        pause(360)
    press("send", "Send message", 1350)
    shot("sent")
    copy = p.locator("[data-active=true] .stalker-message-copy").last
    press("copy", copy, 130)
    assert copy.get_attribute("data-copied") == "true"
    press("chat", "Chat", 500, "tab")
    shot("chat")
    press("refocus", box, 220)
    mark("chatType")
    p.keyboard.type("Plan", delay=40)
    pause(170)
    press("stopSend", "Send message", 245)
    press("stop", "Stop generating", 310)
    assert p.locator("[data-active=true] [data-message-status=stopped]").count()
    mark("drag")
    if large:
        print("Seeded warm launch", warm["ready"], warm["panels"], flush=True)
        p.wait_for_function("document.querySelector('[data-active=true]').dataset.status==='idle'")
        pause(500)
    y = height * 0.42
    if large:
        y = p.evaluate("""()=>{
            const controls=[...document.querySelectorAll('[data-active=true] button')].map(e=>e.getBoundingClientRect())
            for(let y=160;y<innerHeight-150;y+=10)if(!controls.some(r=>r.left<50&&y>r.top-27&&y<r.bottom+27))return y
            return 175
        }""")

    def touch(kind, x):
        d.send(
            "Input.dispatchTouchEvent",
            dict(type="touch" + kind, touchPoints=[] if kind == "End" else [dict(x=x, y=y)]),
        )

    touch("Start", 9)
    for i in range(1, 13):
        touch("Move", 9 + width * 0.067 * i)
    touch("End", 0)
    if large:
        pause(450)
        if p.locator(".stalker-drawer-root").get_attribute("data-drawer-open") != "true":
            press("dragFallback", "Open chat history", 420)
    p.wait_for_function('!document.querySelector("[data-settling]")')
    pause(200)
    shot("drawer")
    assert p.locator(".stalker-drawer-root").get_attribute("data-drawer-open") == "true"
    press("search", "Search chats", 160)
    if not p.get_by_label("Back from chat search").count():
        p.screenshot(path=out / "miss.png")
        print("Search needed a second tap", flush=True)
        press("retrySearch", "Search chats", 250)
    p.get_by_label("Back from chat search").wait_for()
    mark("filter")
    p.keyboard.type("garden", delay=35)
    pause(100)
    shot("search")
    assert p.locator(".stalker-drawer-thread").count()
    press("searchBack", "Back from chat search")
    press("settings", "Settings", 200)
    press("theme", "Mint", 170)
    shot("settings")
    press("settingsClose", "Close settings")
    press("dismiss", "Close chat history", 500)
    press("agent", "Agent", 470, "tab")
    mark("done")
    end = perf()
    data = p.evaluate("sample")
    if mode == "trace":
        done = []
        d.on("Tracing.tracingComplete", lambda e: done.append(True))
        d.send("Tracing.end")
        for _ in range(100):
            if done:
                break
            pause(100)
        assert done
        with gzip.open(out / "profile.json.gz", "wt") as f:
            json.dump(dict(traceEvents=chunks), f)
    c.set_offline(True)
    d.send(
        "Network.overrideNetworkState",
        dict(offline=True, latency=0, downloadThroughput=0, uploadThroughput=0),
    )
    p.reload()
    offline = launch()
    assert not p.evaluate("navigator.onLine")
    pause(360)
    shot("offline")
    if mode == "film":
        d.send("Page.stopScreencast")
        p.set_viewport_size(dict(width=height, height=width))
        pause(350)
        shot("landscape")
    assert not errors, errors
    c.close()
    return dict(
        width=width,
        height=height,
        rate=rate,
        long=large,
        cold=cold,
        warm=warm,
        offline=offline,
        start=start,
        end=end,
        data=data,
    )


if __name__ == "__main__":
    dist, out = map(Path, sys.argv[1:3])
    out.mkdir(parents=True, exist_ok=True)
    mode = sys.argv[3]
    with (
        sync_playwright() as pw,
        ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=dist)) as server,
    ):
        server.request_queue_size = 64
        threading.Thread(target=server.serve_forever, daemon=True).start()
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        (out / "host.json").write_text(
            json.dumps(
                dict(
                    platform=platform.platform(),
                    browser=browser.version,
                    bytes={
                        x.name: [x.stat().st_size, len(gzip.compress(x.read_bytes(), 6))]
                        for x in dist.rglob("*")
                        if x.is_file()
                    },
                )
            )
        )
        for n in range(int(mode) if mode.isdigit() else 1):
            for width, height, rate in (
                [(390, 844, 1), (360, 780, 4), (390, 844, 4), (360, 780, 1)]
                if mode.isdigit() or mode == "long"
                else [(390, 844, 4 if mode == "trace" else 1)]
            ):
                tag = f"{width}-{rate}-{n}"
                if (out / (tag + ".json")).exists():
                    continue
                print(tag, flush=True)
                result = run(
                    browser,
                    f"http://127.0.0.1:{server.server_port}/",
                    width,
                    height,
                    rate,
                    mode == "long",
                    mode,
                )
                (out / (tag + ".json")).write_text(json.dumps(result))
        browser.close()
        server.shutdown()
