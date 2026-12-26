"""Extra production interaction checks, run separately from timing trials."""

from bench import Handler, ThreadingHTTPServer, partial, sync_playwright
import os
import sys
import threading
import json
from pathlib import Path

out = Path(sys.argv[2])
out.mkdir(exist_ok=True, parents=True)


def exercise(browser, origin, width, height):
    c = browser.new_context(
        viewport=dict(width=width, height=height),
        has_touch=True,
        is_mobile=True,
        device_scale_factor=3,
    )
    p = c.new_page()
    p.set_default_timeout(6000)
    errors = []
    p.on("pageerror", lambda e: errors.append(str(e)))
    p.goto(origin)
    p.wait_for_function("!!navigator.serviceWorker.controller", timeout=15000)
    frog = p.locator("button.activity-frog")
    assert frog.count() == 1
    assert p.locator(".stalker-chat-header button").count() == 1
    assert p.get_by_role("tab").count() == 2
    box = p.locator("#stalker-panel-agent textarea")
    field = p.locator("#stalker-panel-agent input[type=file]")
    scroll = p.locator("#stalker-panel-agent .stalker-panel-scroll")

    def tap(label):
        p.get_by_role("button", name=label, exact=True).first.tap()

    def shot(name):
        p.screenshot(path=out / f"{width}-{name}.png")

    def assert_viewport(label):
        shell = p.locator(".stalker-drawer-root")
        nav = p.locator(".stalker-bottom-nav-shell")
        composer = p.locator("#stalker-panel-agent .stalker-composer")
        geom = shell.evaluate("e=>[e.scrollTop, e.scrollHeight, e.clientHeight]")
        assert geom[0] == 0 and geom[1] <= geom[2] + 1, (label, geom)
        assert p.evaluate("scrollY===0 && document.scrollingElement.scrollTop===0"), label
        nav_box, comp_box, frog_box = nav.bounding_box(), composer.bounding_box(), frog.bounding_box()
        assert nav_box and abs(nav_box["y"] + nav_box["height"] - height) <= 1, (label, nav_box)
        assert comp_box and comp_box["y"] >= height / 2 and abs(comp_box["y"] + comp_box["height"] - nav_box["y"]) <= 1, (label, comp_box)
        assert frog_box and 0 <= frog_box["y"] < 30, (label, frog_box)

    p.wait_for_timeout(450)
    shot("home")
    launch = frog.bounding_box()
    p.evaluate("""()=>{
        const frog=document.querySelector('button.activity-frog')
        const pupil=frog.querySelector('.frog-pupil')
        const eye=frog.querySelector('.frog-eye')
        const scroll=document.querySelector('#stalker-panel-agent .stalker-panel-scroll')
        window.track={samples:[],words:[],targets:[]}
        new MutationObserver(()=>track.targets.push([performance.now(),parseFloat(frog.style.getPropertyValue('--gaze-x')),parseFloat(frog.style.getPropertyValue('--gaze-y'))])).observe(frog,{attributes:true,attributeFilter:['style']})
        document.addEventListener('animationstart',e=>{
          if(e.animationName!=='stalker-ink-flow')return
          const rect=e.target.getBoundingClientRect()
          track.words.push([performance.now(),rect.x+rect.width/2,rect.y])
        })
        function frame(t){
          const m=new DOMMatrixReadOnly(getComputedStyle(pupil).transform)
          const n=new DOMMatrixReadOnly(getComputedStyle(eye).transform)
          const r=frog.getBoundingClientRect()
          track.samples.push([t,m.e,m.f,n.d,r.x,r.y,scroll.scrollTop])
          if(!track.done)requestAnimationFrame(frame)
        }
        requestAnimationFrame(frame)
    }""")
    p.wait_for_timeout(2750)
    assert frog.bounding_box() == launch
    box.fill("Keep me")
    p.wait_for_timeout(410)
    scroll.evaluate("e=>e.scrollTop=136")
    p.wait_for_timeout(180)
    pos = scroll.evaluate("e=>e.scrollTop")
    frog.tap()
    p.wait_for_timeout(500)
    assert p.locator(".activity").get_attribute("data-open") == "true"
    assert frog.get_attribute("data-awake") is None
    tap("Close Activity")
    p.wait_for_timeout(540)
    assert box.input_value() == "Keep me"
    assert abs(scroll.evaluate("e=>e.scrollTop") - pos) <= 1
    tap("Jump to latest")
    p.wait_for_timeout(450)
    box.fill("A few notes")
    field.set_input_files([dict(name="Sample-data.csv", mimeType="text/csv", buffer=b"")])
    p.wait_for_timeout(400)
    p.evaluate("track.start=performance.now()")
    tap("Send message")
    p.wait_for_timeout(1520)
    assert_viewport("mixed attachment and text")
    shot("sent")
    result = p.evaluate("()=>{track.done=true;return track}")
    (out / f"{width}-motion.json").write_text(json.dumps(result))
    gaze = [
        (t, x, y)
        for t, x, y in result["targets"]
        if t >= result["start"] and y is not None and y > 2
    ]
    assert len(gaze) >= 4, gaze
    expected = [(t, (x / width * 2 - 1) * 5.5) for t, x, y in result["words"]]
    correct = sum(
        any(-5 < t - tw < 130 and abs(x - xw) < 0.15 for tw, xw in expected) for t, x, y in gaze
    )
    assert correct / len(gaze) > 0.75
    assert min(f[3] for f in result["samples"]) < 0.5
    assert max(f[2] for f in result["samples"] if f[0] > result["start"]) > 1.5
    assert len(set(tuple(f[4:6]) for f in result["samples"])) == 1
    assert max(x for t, x, y in gaze) - min(x for t, x, y in gaze) > 4
    print(
        width,
        "DPR3: stable hitbox; blink; draft and offset preserved;",
        len(expected),
        "words",
        len(gaze),
        "gaze targets",
        correct,
        "matched word positions",
    )
    msg = p.locator("#stalker-panel-agent .stalker-message--user").last
    file = msg.locator(".stalker-message-attachment").bounding_box()
    bubble = msg.locator(".stalker-message-bubble").bounding_box()
    print("card", file, "bubble", bubble)
    assert file["height"] == 76 and abs(file["x"] + file["width"] - width + 20) < 1
    assert file["width"] < 250, "Short attachment must not occupy the maximum width"
    assert msg.locator(".stalker-message-attachment-name").inner_text() == "Sample-data"
    assert "Sample-data.csv" in msg.locator(".stalker-message-attachment").get_attribute("title")
    assert abs(bubble["y"] - file["y"] - 80) < 1
    assert msg.locator(".stalker-file-tile").bounding_box()["width"] == 44
    field.set_input_files(
        [
            dict(name=name, mimeType=kind, buffer=b"")
            for name, kind in [
                ("Example-Detailed-Report-with-an-extra-long-display-name.pdf", "application/pdf"),
                ("Sample-data.csv", "text/csv"),
                ("Remove.txt", "text/plain"),
            ]
        ]
    )
    tap("Remove attachment Remove.txt")
    p.wait_for_timeout(400)
    assert_viewport("after removing an attachment")
    tap("Send message")
    p.wait_for_timeout(1500)
    assert msg.locator(".stalker-message-attachment").count() == 2
    assert not msg.locator(".stalker-message-bubble").count()
    long_file, short_file = [card.bounding_box() for card in msg.locator(".stalker-message-attachment").all()]
    assert long_file["width"] <= min(340, width - 40)
    assert short_file["width"] < long_file["width"]
    assert all(abs(card["x"] + card["width"] - width + 20) < 1 for card in [long_file, short_file])
    assert msg.locator(".stalker-message-attachment-name").first.evaluate(
        "e=>e.scrollWidth>e.clientWidth"
    )
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert_viewport("file-only sent")
    nav_y = p.locator(".stalker-bottom-nav-shell").bounding_box()["y"]
    for card in msg.locator(".stalker-message-attachment").all():
        rect = card.bounding_box()
        assert rect and rect["y"] >= 0 and rect["y"] + rect["height"] <= nav_y, rect
    shot("files-only")
    print(width, "attachment-only cards visible and viewport fixed")
    p.emulate_media(reduced_motion="reduce")
    p.wait_for_timeout(300)
    assert frog.get_attribute("data-awake") is None
    assert frog.evaluate("e=>e.getAnimations({subtree:true}).length") == 0
    tap("Open chat history")
    assert frog.evaluate("e=>e.inert")
    tap("Close chat history")
    p.wait_for_timeout(100)
    assert not frog.evaluate("e=>e.inert")
    assert p.evaluate(
        "performance.getEntriesByType('resource').every(r=>!r.name.includes('math-renderer'))"
    )
    c.set_offline(True)
    p.reload()
    p.wait_for_timeout(350)
    box.fill("Show markdown table math")
    p.wait_for_timeout(250)
    tap("Send message")
    p.wait_for_timeout(2900)
    assert p.locator("#stalker-panel-agent .katex-display").count()
    assert p.locator("#stalker-panel-agent .stalker-code-copy").count()
    assert p.locator("#stalker-panel-agent .stalker-flow-word").first.evaluate(
        "e=>getComputedStyle(e).animationName==='none'"
    )
    shot("offline-math")
    print(
        "Attachment only, ellipsis, removal, reduced motion, drawer inertness, first-use offline math passed"
    )
    assert not errors, errors
    c.close()


if __name__ == "__main__":
    with (
        sync_playwright() as pw,
        ThreadingHTTPServer(("127.0.0.1", 0), partial(Handler, directory=sys.argv[1])) as server,
    ):
        threading.Thread(target=server.serve_forever, daemon=True).start()
        b = pw.chromium.launch(executable_path=os.getenv("CHROMIUM"))
        for w, h in [(390, 844), (360, 780)]:
            exercise(b, f"http://127.0.0.1:{server.server_port}/", w, h)
        b.close()
