"""No lost first tap: ready.py ENGINE [phone|desktop]. Taps the very moment the panel lifts its note, on several new windows,
one of them with a slow page, and once with a page that takes longer than the panel waits."""
import json
import sys
import time
import urllib.request
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8123/"
engine, kind = sys.argv[1], (sys.argv + ["phone"])[2]
failed = 0


def get(path):
    return json.load(urllib.request.urlopen(URL + "lab/" + path))


def check(name, good, detail=""):
    global failed
    failed += not good
    print(("PASS " if good else "FAIL ") + f"{engine}/{kind} {name}  {detail}", flush=True)


def until(what, seconds):
    end = time.time() + seconds
    while not (value := what()) and time.time() < end:
        page.wait_for_timeout(40)
    return value


with sync_playwright() as p:
    phone = {"viewport": {"width": 390, "height": 760}, "has_touch": True, "is_mobile": True} if kind == "phone" else {"viewport": {"width": 1440, "height": 1000}}
    page = getattr(p, engine).launch().new_context(**phone, locale="de-DE").new_page()
    page.goto(URL)
    page.wait_for_timeout(1500)
    f = next(x for x in page.frames if "/index.html" in x.url)
    note = f.locator("#wait")
    if not f.locator("#b_login").is_visible():
        f.locator("#b_mode").click()

    def tap():
        box = f.locator("#stage").bounding_box()
        x, y = box["x"] + box["width"] / 2, box["y"] + 330
        page.touchscreen.tap(x, y) if kind == "phone" else page.mouse.click(x, y)

    def downs():
        return sum(e["what"] == "down" for e in get("events"))

    for name, delay in (("window 1", 0), ("window 2", 0), ("window 3", 0), ("page after 4 s", 4), ("page after 25 s", 25)):
        get("clear")
        get(f"slow/{delay}")
        f.locator("#b_login").click()
        until(note.is_visible, 20)
        t = time.time()
        if delay == 4:
            page.wait_for_timeout(2500)
            check(f"{name}: note stays while the page is blank", note.is_visible() and not get("events"))
        until(lambda: any(e["what"] == "load" for e in get("events")) or not note.is_visible(), 30)
        if note.is_visible():
            tap()
            check(f"{name}: a tap on the note does not reach the page", downs() == 0)
        until(lambda: not note.is_visible(), 30)
        waited = time.time() - t
        if delay == 25:
            hint = f.locator("#v_msg" if kind == "phone" else "#op_msg").inner_text()
            check(f"{name}: released in the end, without claiming to be ready", 10 < waited < 20 and not get("events") and "vielleicht" in hint, f"{waited:.1f} s  {hint}")
        else:
            tap()
            check(f"{name}: first tap arrives", until(lambda: downs() == 1, 2), f"after {waited:.1f} s")
        get("slow/0")
        f.evaluate("act('login_done')")
        until(lambda: f.evaluate("!lastStatus?.login_active && !busyAction()"), 40)
print(f"{engine}/{kind}: {failed} failed")
sys.exit(failed > 0)
