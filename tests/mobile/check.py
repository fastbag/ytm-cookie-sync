"""The sign-in window as a user sees it: check.py ENGINE PROFILE OUTDIR, against lab_server.py.

Every check compares two independent sides: what noVNC draws in the panel and what the page in the
app browser reports about itself. PROFILE: phones | android | desktop
"""
import json
import sys
import time
import urllib.request
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8123/"
HEADER = 56     # Home Assistant's own header in the stand-in
engine, profile, out = sys.argv[1:4]
failed = passed = 0


def check(name, good, detail=""):
    global failed, passed
    passed, failed = passed + bool(good), failed + (not good)
    print(("PASS " if good else "FAIL ") + f"{engine}/{profile} {name}" + (f"  {detail}" if detail or not good else ""), flush=True)
    return good


def events():
    return json.load(urllib.request.urlopen(URL + "lab/events"))


def until(what, seconds=12):
    end = time.time() + seconds
    while True:
        value = what()
        if value or time.time() > end:
            return value
        page.wait_for_timeout(150)


def panel():
    return next(f for f in page.frames if "/index.html" in f.url)


def vnc():
    return next((f for f in page.frames if "vnc.html" in f.url), None)


GEOMETRY = """() => { const c = document.querySelector('#noVNC_container canvas'); if (!c || !c.width) return null;
  const r = c.getBoundingClientRect(); let x = r.x, y = r.y;
  for (let w = window; w !== w.top; w = w.parent) { const f = w.frameElement.getBoundingClientRect(); x += f.x; y += f.y; }
  return {fb:[c.width, c.height], x, y, w:r.width, h:r.height, scale:r.width / c.width}; }"""


def geometry():
    f = vnc()
    return f and f.evaluate(GEOMETRY)


def settled():
    """Page and picture agree on the size, and nothing moves any more."""
    last = [None]

    def same():
        g, e = geometry(), events()
        size = g and e and (g["fb"], e[-1]["w"], round(g["w"]))
        good = size and abs(round(e[-1]["w"] * e[-1]["ratio"]) - g["fb"][0]) <= 2 and size == last[0]
        last[0] = size
        return good and g
    page.wait_for_timeout(500)
    g = until(same)
    until(lambda: not panel().locator("#wait").is_visible(), 20)       # the user is told to wait, so the test does too
    return g


def point(box, g):
    """Middle of an element of the sign-in page, as a point on the outer page."""
    e = events()[-1]
    x, y = (box[0] + box[2] / 2) * e["ratio"], (box[1] + box[3] / 2) * e["ratio"] + e["top"]
    return g["x"] + x * g["scale"], g["y"] + y * g["scale"]


def press(x, y):
    page.touchscreen.tap(x, y) if touch else page.mouse.click(x, y)


def hit(name, what="on the spot"):
    """Tap an element in the picture; the page must report that very element at that very place."""
    g, e, n = geometry(), events()[-1], len(events())
    box = e["at"][name]
    press(*point(box, g))
    down = until(lambda: next((x for x in events()[n:] if x["what"] == "down"), None), 6)
    off = down and max(abs(down["x"] - box[0] - box[2] / 2), abs(down["y"] - box[1] - box[3] / 2))
    if not down:
        page.screenshot(path=f"{out}/lost-{engine}-{profile}-{time.time():.0f}.png")
        print("     events:", [(x["what"], x["w"], x["top"], x.get("x"), x.get("y"), x.get("on")) for x in events()[max(0, n - 3):]], "tapped", point(box, g), g, geometry())
    return check(f"{label} tap {name} {what}", down and down["on"] == name and off <= 3 / min(1, g["scale"]),
                 f"off by {off:.1f} px" if down else "no click arrived")


def visible(name, height=None):
    g, box = geometry(), events()[-1]["at"][name]
    x, y = point(box, g)
    half = box[2] / 2 * g["scale"] * events()[-1]["ratio"]
    return x - half >= -1 and x + half <= size[0] + 1 and HEADER < y < (height or size[1])


def touches(kind, points):
    """points: outer page coordinates. Real input in Chromium; WebKit offers only made-up events."""
    if engine == "chromium":
        cdp.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": [{"x": x, "y": y, "id": i} for i, (x, y) in enumerate(points)]})
        return
    g = geometry()
    moved.update({i: p for i, p in enumerate(points)})
    vnc().evaluate("""([kind, now, all, ox, oy]) => { const c = document.querySelector('#noVNC_container canvas'), r = c.getBoundingClientRect();
      const T = ([id, x, y]) => ({identifier:id, target:c, clientX:x - ox + r.x, clientY:y - oy + r.y});
      const cur = now.map(T); c.dispatchEvent(Object.assign(new Event(kind.toLowerCase(), {bubbles:true, cancelable:true}), {touches:cur, targetTouches:cur, changedTouches:all.map(T)})); }""",
                   [kind, [[i, *p] for i, p in enumerate(points)], [[i, *p] for i, p in (enumerate(points) if points else moved.items())], g["x"], g["y"]])
    if not points:
        moved.clear()


def gesture(start, end, steps=12):
    touches("touchStart", start)
    for s in range(1, steps + 1):
        touches("touchMove", [(a[0] + (b[0] - a[0]) * s / steps, a[1] + (b[1] - a[1]) * s / steps) for a, b in zip(start, end)])
        page.wait_for_timeout(25)
    touches("touchEnd", [])
    page.wait_for_timeout(600)


def keyboard(covered):
    """The part of an on-screen keyboard that a test browser can play: what the outer window reports."""
    page.evaluate("h => { const v = window.visualViewport; v.fake = h; v.dispatchEvent(new Event('resize')); }", covered and size[1] - covered)
    page.wait_for_timeout(500)


def resize(w, h):
    global size
    size = (w, h)
    page.set_viewport_size({"width": w, "height": h})


def fits(name):
    g = settled()
    if not check(f"{name} picture and page have the same size", g, g and f"{g['fb'][0]}x{g['fb'][1]} drawn {g['w']:.0f}x{g['h']:.0f}"):
        page.screenshot(path=f"{out}/fail-{engine}-{profile}-{name}.png".replace(" ", "_"))
        return False
    e = events()[-1]
    check(f"{name} whole picture inside the screen", g["x"] >= -1 and g["x"] + g["w"] <= size[0] + 1 and g["y"] >= HEADER - 1 and g["y"] + g["h"] <= size[1] + 1)
    # On the smallest phone the last button lies below, as on any phone page; swiping is checked separately.
    check(f"{name} no sideways scrolling, fields visible", e["doc"] <= e["w"] and all(visible(n) for n in ("email", "pw", "next")[:3 if size[1] > 600 else 2]))
    check(f"{name} noVNC's own bar covers nothing", vnc().evaluate("""() => { const b = document.getElementById('noVNC_control_bar'), a = document.getElementById('noVNC_control_bar_anchor');
      return getComputedStyle(a).visibility === 'hidden' || !b.classList.contains('noVNC_open'); }"""))
    return True


def start():
    p = panel()
    p.locator("#b_mode").wait_for(state="visible", timeout=15000)
    if not p.locator("#b_login").is_visible():
        p.locator("#b_mode").click()
    p.locator("#b_login").click()


FAKE_VIEWPORT = """if (window === window.top && window.visualViewport) { const v = window.visualViewport,
  real = Object.getOwnPropertyDescriptor(VisualViewport.prototype, 'height').get;
  Object.defineProperty(v, 'height', {get() { return v.fake || real.call(v); }}); }"""

PHONES = {"phones": [(320, 568, "iPhone SE 1"), (375, 667, "iPhone SE"), (390, 760, "iPhone 14"), (430, 860, "iPhone Pro Max")],
          "android": [(360, 700, "Android small"), (412, 840, "Pixel")], "desktop": []}[profile]
touch = profile != "desktop"
moved: dict = {}
label, size = "", (0, 0)

with sync_playwright() as p:
    browser = getattr(p, engine).launch()
    first = PHONES[0] if PHONES else (1440, 900, "desktop")
    size = first[:2]
    options = {"viewport": {"width": size[0], "height": size[1]}, "locale": "de-DE"}
    if touch:
        options |= {"has_touch": True, "is_mobile": True, "device_scale_factor": 3 if profile == "phones" else 2.6}
    context = browser.new_context(**options)
    context.add_init_script(FAKE_VIEWPORT)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.on("dialog", lambda d: d.accept())
    cdp = context.new_cdp_session(page) if engine == "chromium" else None
    page.goto(URL)
    page.wait_for_timeout(1000)
    start()
    until(lambda: vnc() and geometry(), 30)
    check("a note asks to wait until the page is ready", panel().locator("#wait").is_visible(), panel().locator("#wait").inner_text())

    if touch:
        check("starting the sign-in opens the full view", panel().locator("#viewer.full").count() == 1)
        for w, h, name in PHONES:
            label = f"{w}px {name}"
            resize(w, h)
            if not fits(label):
                continue
            for target in ("email", "pw"):
                hit(target)
            bar = [panel().locator(x).bounding_box() for x in ("#v_back", "#v_keys", "#v_out", "#v_in", "#v_done")]
            check(f"{label} all buttons on the screen, big enough", all(b and b["x"] >= 0 and b["x"] + b["width"] <= w and b["height"] >= 36 and b["width"] >= 32 for b in bar),
                  f"{len({round(b['y']) for b in bar})} row(s)")
            page.screenshot(path=f"{out}/{engine}-{w}.png")
            if len(sys.argv) > 4:       # only the start, for repeating it often
                sys.exit(failed > 0)

        # On-screen keyboard
        w, h, name = PHONES[-2]
        label = f"{w}px"
        resize(w, h)
        settled()
        before = geometry()
        hit("pw")
        panel().locator("#v_keys").tap()
        focus = "() => document.activeElement.id"
        check(f"{label} Keyboard button focuses the text input", until(lambda: vnc().evaluate(focus) == "noVNC_keyboardinput", 4))
        covered = 336 if h > 720 else 290
        keyboard(covered)
        free = h - covered
        g = geometry()
        check(f"{label} keyboard open: window keeps its size", g["fb"] == before["fb"] and abs(g["w"] - before["w"]) < 1)
        check(f"{label} keyboard open: tapped field and buttons visible", visible("pw", free) and panel().locator("#v_keys").bounding_box()["y"] < free)
        page.screenshot(path=f"{out}/{engine}-{w}-keyboard.png")
        n = len(events())
        hit("pw", "with the keyboard open")
        page.keyboard.type("Test-9äß", delay=40)
        check(f"{label} typing arrives", until(lambda: events()[-1]["pwlen"] == 8, 6), f"{events()[-1]['pwlen']} of 8 characters")
        page.keyboard.press("Backspace")
        check(f"{label} backspace arrives", until(lambda: events()[-1]["pwlen"] == 7, 6))
        vnc().evaluate("""() => { const i = document.getElementById('noVNC_keyboardinput'); i.value += 'xyz'; i.dispatchEvent(new Event('input', {bubbles:true})); }""")
        check(f"{label} text without key codes arrives (Android, paste)", until(lambda: events()[-1]["pwlen"] == 10, 6))
        check(f"{label} keyboard stays open while tapping", vnc().evaluate(focus) == "noVNC_keyboardinput")
        page.keyboard.press("Enter")
        check(f"{label} Enter submits", until(lambda: any(e["what"] == "submit" for e in events()[n:]), 6))
        panel().locator("#v_keys").tap()
        keyboard(0)
        check(f"{label} keyboard closed again", vnc().evaluate(focus) != "noVNC_keyboardinput" and geometry()["fb"] == before["fb"])

        # Swipe and pinch
        g = settled()
        x, y = g["x"] + g["w"] / 2, g["y"] + g["h"] * 0.75
        gesture([(x, y)], [(x, y - 260)])
        check(f"{label} swipe scrolls", until(lambda: events()[-1]["scroll"] > 50, 4), f"{events()[-1]['scroll']} px")
        gesture([(x, y - 260)], [(x, y + 20)])
        check(f"{label} swipe back", until(lambda: events()[-1]["scroll"] == 0, 4), f"{events()[-1]['scroll']} px")
        y = g["y"] + g["h"] / 2
        gesture([(x - 40, y), (x + 40, y)], [(x - 130, y), (x + 130, y)])
        ratio = until(lambda: events()[-1]["ratio"] > 1 and events()[-1]["ratio"], 4)
        check(f"{label} pinch enlarges", ratio, f"{ratio or events()[-1]['ratio']}x")
        gesture([(x - 130, y), (x + 130, y)], [(x - 40, y), (x + 40, y)])
        check(f"{label} pinch back", until(lambda: events()[-1]["ratio"] <= 1, 4), f"{events()[-1]['ratio']}x")

        # Zoom buttons
        normal = settled()["fb"][0]
        panel().locator("#v_out").tap()
        wide = settled()
        check(f"{label} minus shows more", wide and wide["fb"][0] > normal * 1.2, wide and str(wide["fb"]))
        hit("email", "zoomed out")
        panel().locator("#v_in").tap()
        page.wait_for_timeout(300)
        panel().locator("#v_in").tap()
        near = settled()
        check(f"{label} plus enlarges", near and near["fb"][0] < normal * 0.85, near and str(near["fb"]))
        hit("email", "zoomed in")
        panel().locator("#v_out").tap()

        # Turn the phone
        label = f"{h}x{w} turned"
        resize(h, w)
        g = settled()
        check(f"{label} whole picture inside the screen", g and g["x"] + g["w"] <= h + 1 and g["y"] + g["h"] <= w + 1, g and f"{g['fb']} at {g['scale']:.2f}")
        page.screenshot(path=f"{out}/{engine}-{w}-turned.png")
        hit("email")
        label = f"{w}px turned back"
        resize(w, h)
        fits(label)
        hit("next")

        # Way out and back in
        label = f"{w}px"
        panel().locator("#v_back").tap()
        check(f"{label} Back shows the panel again", panel().locator("#health").is_visible() and not panel().locator("#viewer").is_visible())
        page.wait_for_timeout(5500)
        check(f"{label} it stays closed, the sign-in keeps running", not panel().locator("#viewer").is_visible() and panel().locator("#b_open").is_visible())
        page.screenshot(path=f"{out}/{engine}-{w}-back.png")
        page.reload()
        until(lambda: any("/index.html" in f.url for f in page.frames) and panel().locator("#b_open").is_visible())
        check(f"{label} after a reload the window waits behind its button", panel().locator("#b_open").is_visible() and not panel().locator("#viewer").is_visible())
        panel().locator("#b_open").tap()
        until(geometry)
        fits(f"{label} opened again")

        # A computer takes over
        pc = browser.new_context(viewport={"width": 1440, "height": 900}).new_page()
        pc.goto(URL)
        check("a computer gets the large window", until(lambda: events()[-1]["w"] >= 1279, 15), str(events()[-1]["w"]))
        pc.context.close()
        done = "#v_done"
    else:
        for w, h in ((1440, 900), (1920, 1000)):
            label = f"{w}px desktop"
            resize(w, h)
            g = settled()
            check(f"{label} picture 1:1 in the largest size", g and g["fb"] == [1280, 900] and g["scale"] == 1, g and str(g["fb"]))
            check(f"{label} below the panel, no full view", panel().locator("#viewer.full").count() == 0 and panel().locator("#health").is_visible() and not panel().locator("#v_back").is_visible())
            panel().locator("#vnc").scroll_into_view_if_needed()
            page.wait_for_timeout(400)
            hit("email")
            page.keyboard.type("ab@example.invalid", delay=15)
            check(f"{label} typing arrives", until(lambda: events()[-1]["email"].endswith("ab@example.invalid"), 6))
            g = geometry()
            page.mouse.move(g["x"] + 600, g["y"] + 500)
            page.mouse.wheel(0, 400)
            check(f"{label} wheel scrolls", until(lambda: events()[-1]["scroll"] > 50, 4))
            page.mouse.wheel(0, -900)
            until(lambda: events()[-1]["scroll"] == 0, 4)
            page.screenshot(path=f"{out}/{engine}-{w}.png")
        for w, h in ((1110, 760), (1024, 768), (820, 1180)):
            label = f"{w}px laptop or tablet"
            resize(w, h)
            g = settled()
            check(f"{label} no cropping", g and g["w"] <= w + 1 and events()[-1]["doc"] <= events()[-1]["w"], g and f"{g['fb']} at {g['scale']:.2f}")
            panel().locator("#vnc").scroll_into_view_if_needed()
            page.wait_for_timeout(400)
            hit("email")
            page.screenshot(path=f"{out}/{engine}-{w}.png")
        done = "#b_done"

    label = "end"
    if touch and panel().locator("#wiz").is_visible():      # reloaded: the result is shown in the manual view
        panel().evaluate("toggleManual()")
    panel().locator(done).click()
    check("finishing closes the window", until(lambda: not panel().locator("#viewer").is_visible(), 45))
    check("the panel shows the result", until(lambda: "keine YouTube-Music-Anmeldung" in panel().locator("body").inner_text(), 60))
    status = json.load(urllib.request.urlopen(URL + "api/hassio_ingress/synthetic-ingress-token/api/status"))
    check("app is no longer in sign-in mode", status["login_active"] is False, status["status"])
    check("no script errors", not errors, "; ".join(errors)[:300])
    browser.close()
print(f"{engine}/{profile}: {passed} passed, {failed} failed")
sys.exit(failed > 0)
