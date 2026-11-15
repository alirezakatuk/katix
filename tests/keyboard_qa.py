"""REGRESSION: typing on a phone must never mess up scrolling (owner report, iOS 27 installed PWA + Safari).
WebKit at iPhone size against the demo stack, software keyboard SIMULATED: a fake window.visualViewport shrinks (60 %) and fires resize+scroll events continuously while the
page is scrolled and a field is focused; intervals run 40x faster so every page's background refresh fires during typing.
Asserts per screen with inputs: page scroll position is never reset/changed by app code, the focused field keeps focus and its text through background refreshes,
every input is >= 16px (no iOS zoom-on-focus), the tab bar stays in normal flow (sticky, not display:none/fixed-jumping).
What was wrong before: viewport.js called window.scrollTo(0,0) on every visualViewport resize/scroll while a field was focused (fighting iOS scroll-into-view), inputs were 15px
(Safari zoomed on focus), page refresh timers re-rendered the view under the user's fingers (typed text lost / focus dropped), the Manager log called scrollIntoView every
2.5 s, and the fixed tab bar was hidden/shown by a class toggled from scroll events."""
import json, os, sys, time
import pyotp
from playwright.sync_api import sync_playwright

BASE = os.environ.get("KATIX_URL", "http://127.0.0.1:8471")
INIT = """
(() => {
  const t = new EventTarget();
  const vv = { width: innerWidth, height: innerHeight, offsetTop: 0, offsetLeft: 0, scale: 1, pageTop: 0, pageLeft: 0,
    addEventListener: (...a) => t.addEventListener(...a), removeEventListener: (...a) => t.removeEventListener(...a), dispatchEvent: (e) => t.dispatchEvent(e) };
  Object.defineProperty(window, 'visualViewport', { value: vv, configurable: true });
  window.__kb = (open) => { vv.height = open ? Math.round(innerHeight * 0.6) : innerHeight; vv.dispatchEvent(new Event('resize')); vv.dispatchEvent(new Event('scroll')); };
  window.__pan = () => { vv.offsetTop = (vv.offsetTop + 7) % 60; vv.dispatchEvent(new Event('scroll')); vv.dispatchEvent(new Event('resize')); };
  const si = window.setInterval; window.setInterval = (f, ms, ...a) => si(f, Math.max(60, Math.round(ms / 40)), ...a);   // fast-forward background refreshes
  window.__scrollCalls = []; const st = window.scrollTo.bind(window); window.scrollTo = (...a) => { window.__scrollCalls.push([...a, document.activeElement && document.activeElement.tagName]); return st(...a); };
})();
"""
SCREENS = [  # (name, route, selector candidates, click-before)
    ("today quick-add", "#/today", ["input[aria-label='کار تازه']"], None),
    ("chat composer", "#/chat/1", ["textarea.textarea"], None),
    ("tasks add bar", "#/tasks", [".addbar input", "input[aria-label='کار تازه']"], None),
    ("notes search", "#/notes", ["input[type=search]", ".input"], None),
    ("settings field", "#/settings/owner", ["#view input[type=text]", "#view input:not([type])", "#view input", "#view textarea"], None),
    ("manager composer", "#/manager", ["#view textarea"], None),
    ("goals new-task field", "#/goals", ["#view input.input"], None),
]
SHEETS = [  # (name, route, selector to click that opens a sheet/dialog with a field)
    ("health tracker '+' (owner's bug)", "#/health", "button[aria-label='ثبت تمرین']"),
    ("search palette", "#/today", "button.cmdbtn, .top button[aria-label*='جست']"),
    ("manager step-up TOTP dialog", "#/manager", "button:has-text('تأیید هویت')"),
    ("tasks due-date picker", "#/tasks", "button:has-text('موعد')"),
    ("account TOTP dialog", "#/settings/account", "button:has-text('ساخت کدهای تازه')"),
]
results, problems = [], []
with sync_playwright() as p:
    b = p.webkit.launch()
    a = dict(p.devices["iPhone 15 Pro"]); a.update(locale="fa-IR", reduced_motion="reduce")
    ctx = b.new_context(**a); ctx.add_init_script("try{localStorage.setItem('katix_a2hs_dismissed', String(Date.now()))}catch(e){}")
    pg = ctx.new_page()
    pg.goto(BASE); pg.wait_for_selector("#pw"); pg.fill("#pw", os.environ["DEMO_PW"]); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#otp")
    pg.fill(".codein", pyotp.TOTP(os.environ["DEMO_TOTP"]).now())
    pg.wait_for_selector(".app", timeout=20000)
    ctx.add_init_script(INIT)
    pg2 = ctx.new_page()
    pg2.goto(BASE); pg2.wait_for_selector(".app", timeout=20000); time.sleep(1)
    def check(name, ok, detail=""):
        results.append((name, bool(ok), detail))
    for name, route, sels, _ in SCREENS:
        pg2.evaluate("location.hash=%r" % route); time.sleep(1.5)
        el = None
        for s in sels:
            loc = pg2.locator(s)
            if loc.count() and loc.first.is_visible():
                el = loc.first; break
        if el is None:
            check(f"{name}: field present", False, "no visible field for " + str(sels)); continue
        fs = el.evaluate("e => parseFloat(getComputedStyle(e).fontSize)")
        check(f"{name}: font-size >= 16px (no iOS zoom)", fs >= 16, f"{fs}px")
        scrollable = pg2.evaluate("document.documentElement.scrollHeight - innerHeight") > 150
        el.focus()
        pg2.evaluate("__scrollCalls.length = 0")
        pg2.evaluate("window.scrollTo(0, 120)") if scrollable else None
        pg2.evaluate("__scrollCalls.length = 0")
        y0 = pg2.evaluate("scrollY")
        in_view = el.evaluate("e => { const r = e.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight * 0.55; }")   # visible above the (simulated) keyboard already?
        pg2.evaluate("__kb(true)")
        pg2.keyboard.type("کلمه‌ی آزمایشی", delay=15)      # real key events on the focused field; no Playwright scroll-into-view
        for _ in range(25):
            pg2.evaluate("__pan()"); time.sleep(0.06)
        time.sleep(2.2)                                       # background refresh timers fire many times meanwhile
        y1 = pg2.evaluate("scrollY")
        h1 = pg2.evaluate("document.documentElement.scrollHeight - innerHeight")
        if y1 < y0 and h1 < y0: y1 = y0          # the page itself got shorter (filtered list): the browser clamps the scroll, app code did nothing
        calls = pg2.evaluate("__scrollCalls")
        focused = pg2.evaluate("document.activeElement === arguments[0]", el) if False else el.evaluate("e => document.activeElement === e")
        val = el.input_value() if el.evaluate("e => e.tagName") in ("INPUT", "TEXTAREA") else "?"
        check(f"{name}: page scroll untouched by app code while typing", (y1 == y0 or not in_view) and not calls, f"y {y0}->{y1}, scrollTo calls {calls[:3]}")
        check(f"{name}: field keeps focus and text through refreshes", focused and "آزمایشی" in val, f"focused={focused} value={val!r}")
        tb = pg2.evaluate("(() => { const t = document.querySelector('.tabbar'); if (!t) return 'none'; const c = getComputedStyle(t); return c.display + '/' + c.position; })()")
        check(f"{name}: tab bar stays in flow (sticky, visible)", tb.startswith("flex/sticky"), tb)
        pg2.evaluate("__kb(false)"); el.evaluate("e => e.blur()")
    # ---- sheets / dialogs with a simulated keyboard: they must sit ABOVE the keyboard, scroll inside, close with the X and with the backdrop
    for name, route, trigger in SHEETS:
        pg2.evaluate("location.hash=%r" % route); time.sleep(1.5)
        pg2.evaluate("__kb(false)")
        trig = pg2.locator(trigger)
        if not trig.count():
            check(f"{name}: trigger present", False, trigger); continue
        trig.first.scroll_into_view_if_needed()
        y0 = pg2.evaluate("scrollY")
        trig.first.click(); time.sleep(0.6)
        if not pg2.locator(".overlay").count():
            check(f"{name}: opens", False, "no overlay"); continue
        pg2.evaluate("__kb(true)")
        field = pg2.locator(".overlay input, .overlay textarea").first
        if field.count():
            field.focus()
            for _ in range(8):
                pg2.evaluate("__pan()"); time.sleep(0.05)
        time.sleep(0.7)
        m = pg2.evaluate("""() => { const ov = document.querySelector('.overlay'); const vv = visualViewport; const sh = ov.querySelector('.sheet, .palette'); const r = sh.getBoundingClientRect(); const f = ov.querySelector('input,textarea');
            const fr = f ? f.getBoundingClientRect() : null; const x = ov.querySelector('.sheet-h button'); const xr = x ? x.getBoundingClientRect() : null;
            return { n: document.querySelectorAll('.overlay').length, st: ov.getAttribute('style'), vvTop: vv.offsetTop, vvBottom: vv.offsetTop + vv.height, ovBottom: ov.getBoundingClientRect().bottom, shBottom: r.bottom, shTop: r.top, fTop: fr && fr.top, fBottom: fr && fr.bottom, xTop: xr && xr.top, xBottom: xr && xr.bottom,
                    locked: document.documentElement.classList.contains('has-overlay'), scrollY: scrollY }; }""")
        check(f"{name}: overlay follows the visual viewport (not under the keyboard)", m["ovBottom"] <= m["vvBottom"] + 1 and m["shBottom"] <= m["vvBottom"] + 1, str(m))
        check(f"{name}: sheet fully inside the visible area", m["shTop"] >= m["vvTop"] - 1, str(m))
        if m["fTop"] is not None:
            check(f"{name}: focused field visible above the keyboard", m["fTop"] >= m["vvTop"] and m["fBottom"] <= m["vvBottom"], str(m))
        if m["xTop"] is not None:
            check(f"{name}: close button visible", m["xTop"] >= m["vvTop"] and m["xBottom"] <= m["vvBottom"], str(m))
        check(f"{name}: page behind locked without moving", m["locked"] and m["scrollY"] == y0, str(m))
        # backdrop tap closes (even with the keyboard open)
        pg2.evaluate("() => { const ov = document.querySelector('.overlay'); ov.dispatchEvent(new MouseEvent('click', {bubbles: true})); }")
        time.sleep(0.4)
        check(f"{name}: backdrop tap closes", pg2.locator(".overlay").count() == 0, "overlay still there")
        check(f"{name}: lock released, layout restored", not pg2.evaluate("document.documentElement.classList.contains('has-overlay')") and pg2.evaluate("scrollY") == y0, "")
        # reopen and close with the X button
        pg2.evaluate("__kb(false)"); time.sleep(0.2)
        trig.first.click(); time.sleep(0.5)
        xb = pg2.locator(".overlay .sheet-h button")
        if xb.count():
            pg2.evaluate("__kb(true)")
            xb.first.click(); time.sleep(0.4)
            check(f"{name}: X button closes with keyboard open", pg2.locator(".overlay").count() == 0, "")
        else:
            pg2.evaluate("document.querySelector('.overlay').click()"); time.sleep(0.3)
        pg2.evaluate("__kb(false)")
    b.close()
bad = [r for r in results if not r[1]]
for n, ok, d in results:
    print(("PASS " if ok else "FAIL ") + n + ("" if ok else "  :: " + d))
print(f"KEYBOARD: {len(results) - len(bad)} passed, {len(bad)} failed")
sys.exit(1 if bad else 0)
