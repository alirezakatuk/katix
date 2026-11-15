"""UI-driven tests for the remaining value-returning dialogs (WebKit iPhone, demo stack + demo manager): Jalali date picker, Manager step-up (manager code), Manager scope change
(manager code on top of the step-up), content-publish confirmation (web code). Real typing / real paste events. NOT covered here: executor code step (no executor in the demo; same
withTotp path, covered by tests/test_approvals + dialogs_qa), Manager release (needs a panic state), wizard (walked end to end by firstrun-qa)."""
import os, sys, time
import pyotp
from playwright.sync_api import sync_playwright

BASE = os.environ.get("KATIX_URL", "http://127.0.0.1:8471")
WEB, MGR = os.environ["DEMO_TOTP"], os.environ["MGR_TOTP"]
results = []
PUMP = {}


def pump(sec):
    """Wait while PUMPING Playwright's event loop (the sync API only delivers response events while a Playwright call is running: a bare time.sleep let `posts` go stale, which was the 'flaky' dialog checks)."""
    if PUMP.get('pg'):
        PUMP['pg'].wait_for_timeout(int(sec * 1000))
    else:
        __import__('time').sleep(sec)

PASTE = """(text) => { const i = document.querySelector('.overlay .codein'); i.focus(); const dt = new DataTransfer(); dt.setData('text', text);
  i.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true })); }"""


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  :: " + str(detail)[:300]), flush=True)


used = {WEB: [int(time.time()) // 30], MGR: []}


def fresh(secret):
    while int(time.time()) // 30 in used[secret]:
        pump(1)
    used[secret].append(int(time.time()) // 30)
    return pyotp.TOTP(secret).at(time.time())


with sync_playwright() as p:
    b = p.webkit.launch()
    a = dict(p.devices["iPhone 15 Pro"]); a.update(locale="fa-IR", reduced_motion="reduce")
    ctx = b.new_context(**a); ctx.add_init_script("try{localStorage.setItem('katix_a2hs_dismissed', String(Date.now()))}catch(e){}")
    pg = ctx.new_page(); PUMP['pg'] = pg
    posts = []
    pg.on("response", lambda r: posts.append((r.request.method, r.url.replace(BASE, ""), r.status, round(time.time() % 1000, 1))) if r.request.method in ("PUT", "POST") else None)
    pg.goto(BASE); pg.wait_for_selector("#pw"); pg.fill("#pw", os.environ["DEMO_PW"]); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#otp")
    pg.fill("#otp", pyotp.TOTP(WEB).now()); pg.wait_for_selector(".app", timeout=20000); pump(1.5)
    nav = lambda h_: (pg.evaluate("location.hash='#/today'"), pump(1.0), pg.evaluate(f"location.hash='{h_}'"), pump(1.8))

    # ---- date picker: choosing a preset returns a value, closes, and the field shows it; the value is really used by the task
    nav("#/tasks")
    pg.locator("button:has-text('موعد')").first.click(); pg.wait_for_selector(".overlay .cal", timeout=5000)
    pg.locator(".overlay .chip", has_text="فردا").first.click(); pump(0.6)
    check("date picker: choosing «فردا» closes the sheet", pg.locator(".overlay").count() == 0)
    label = pg.locator(".addbar button:has-text('·'), .addbar .btn.outline").first.inner_text()
    check("date picker: the field shows the chosen date", any(c in label for c in "۰۱۲۳۴۵۶۷۸۹") and "موعد" not in label, label)
    pg.fill(".addbar input", "کار آزمایشی تاریخ"); pg.locator(".addbar button.primary").first.click(); pump(1.5)
    r = pg.evaluate("fetch('/api/tasks?limit=200').then(r => r.json())")
    t = next((x for x in (r if isinstance(r, list) else r.get("items", [])) if x.get("title") == "کار آزمایشی تاریخ"), None)
    check("date picker: the picked day reached the created task (due_at set)", t and t.get("due_at"), str(t)[:120])
    # dismissal via X leaves the field unchanged
    pg.locator("button:has-text('موعد')").first.click() if pg.locator("button:has-text('موعد')").count() else None
    pump(0.4)
    if pg.locator(".overlay .cal").count():
        pg.locator(".overlay .sheet-h button").click(); pump(0.3)
        check("date picker: dismissing with ✕ closes without error", pg.locator(".overlay").count() == 0)

    # ---- manager step-up through the real dialog: the code must name the MANAGER entry and be accepted
    nav("#/manager")
    if pg.locator("button:has-text('تأیید هویت')").count():
        pg.locator("button:has-text('تأیید هویت')").first.click(); pg.wait_for_selector(".overlay .codein", timeout=5000)
        check("manager step-up dialog names the manager entry", "Katix manager" in pg.locator(".overlay .entrychip").inner_text(), pg.locator(".overlay").inner_text()[:80])
        code = fresh(MGR)
        pg.locator(".overlay .codein").focus(); pg.keyboard.type(code, delay=40); pump(2.5)
        st = [x for x in posts if x[1] == "/api/manager/stepup"]
        check("manager step-up: the typed manager code was accepted", any(x[2] == 200 for x in st), str(st))
        check("manager page shows the stepped-up state", "هویت تأیید شده" in pg.inner_text("#view"))
        # ---- scope change: manager code on top of the step-up (pasted), policy actually changes
        pg.locator("[role=tab]:has-text('قواعد و ممیزی'), button:has-text('قواعد و ممیزی')").first.click(); pump(1.2)
        sel = pg.locator("#view select").first
        cur = sel.input_value()
        sel.select_option("propose" if cur == "full" else "full"); pg.wait_for_selector(".overlay .codein", timeout=5000)
        code = fresh(MGR)
        print("   paste at", round(time.time() % 1000, 1), flush=True); pg.evaluate(PASTE, code[:3] + " " + code[3:]); pump(6.0)
        pol = [x for x in posts if x[1] == "/api/manager/policy" and x[0] == "PUT"]
        check("manager scope change: the pasted manager code was accepted and the policy changed", any(x[2] == 200 for x in pol), str(pol))
        # wrong manager code: same dialog, specific message, then cancel
        sel = pg.locator("#view select").first
        sel.select_option("propose" if sel.input_value() == "full" else "full"); pg.wait_for_selector(".overlay .codein", timeout=5000)
        pg.locator(".overlay .codein").fill("000000"); pump(6.0)
        pol2 = [x for x in posts if x[1] == "/api/manager/policy" and x[0] == "PUT"]
        print("   manager posts:", [x for x in posts if "/api/manager" in x[1]], flush=True)
        check("manager scope change: a wrong code is refused (no policy change)", len(pol2) >= 2 and pol2[-1][2] == 403, str(pol2))
        if pg.locator(".overlay").count():
            pg.keyboard.press("Escape"); pump(0.3)
    else:
        check("manager page offers step-up", False, pg.inner_text("#view")[:100])

    # ---- content publish confirmation with the web code (typed)
    nav("#/content")
    drafts = pg.locator("#view .card .btn:has-text('پیش‌نویس'), #view [class*=draft]")
    opened = False
    for sel in ("#view button:has-text('تأیید'), #view .li:has-text('پیش‌نویس')",):
        pass
    pg.evaluate("window.__x = null")
    card = pg.locator("#view button.post").first
    if card.count():
        card.click(); pump(1.0)
    btn = pg.locator(".overlay button:has-text('تأیید برای انتشار')")
    if btn.count():
        pg.evaluate("import('/js/api.js').then(m => m.send('POST', '/api/auth/stepup/end'))"); pump(0.4)
        btn.first.click(); pg.wait_for_selector(".overlay .codein", timeout=6000)
        code = fresh(WEB)
        pg.locator(".overlay .codein").focus(); pg.keyboard.type(code, delay=40); pump(2.5)
        ap = [x for x in posts if "/approve" in x[1] and "/content/" in x[1]]
        check("content publish confirmation: the typed code reached the server and approved the draft", any(x[2] == 200 for x in ap), str(ap))
    else:
        check("content publish confirmation: a draft with the approve button is available in the demo", False, "button not found (demo data)")
    b.close()
bad = [r for r in results if not r[1]]
print(f"DIALOGS2: {len(results) - len(bad)} passed, {len(bad)} failed")
sys.exit(1 if bad else 0)
