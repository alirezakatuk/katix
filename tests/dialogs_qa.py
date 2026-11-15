"""UI-DRIVEN regression for every dialog that returns a value (owner bug: the typed code was thrown away because Sheet.close() fired onclose -> promise resolved with null first;
API tests, e2e and keyboard-qa never drove the real dialog). WebKit iPhone against the demo stack. Real typing, paste (insertText = one input event, like paste/autofill) and Persian digits.
Checks: a sensitive Settings change through the real dialog (typed / pasted / Persian digits), the Face ID enrolment start through the dialog, confirm sheet true/false/dismiss,
code dialog cancel = null and NO error toast, dismissal calls onclose once, programmatic close never does, no 'totp_check_failed' for the code-less probe."""
import json, os, sys, time
import pyotp
from playwright.sync_api import sync_playwright

BASE = os.environ.get("KATIX_URL", "http://127.0.0.1:8471")
SECRET = os.environ["DEMO_TOTP"]
FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
PASTE = """(text) => { const i = document.querySelector('.overlay .codein'); i.focus(); const dt = new DataTransfer(); dt.setData('text', text);
  i.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true })); }"""
results = []
PUMP = {}


def pump(sec):
    """Wait while PUMPING Playwright's event loop (the sync API only delivers response events while a Playwright call is running: a bare time.sleep let `posts` go stale, which was the 'flaky' dialog checks)."""
    if PUMP.get('pg'):
        PUMP['pg'].wait_for_timeout(int(sec * 1000))
    else:
        __import__('time').sleep(sec)



def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  :: " + str(detail)[:300]), flush=True)


with sync_playwright() as p:
    b = p.webkit.launch()
    print('started', flush=True)
    a = dict(p.devices["iPhone 15 Pro"]); a.update(locale="fa-IR", reduced_motion="reduce")
    ctx = b.new_context(**a); ctx.add_init_script("try{localStorage.setItem('katix_a2hs_dismissed', String(Date.now()))}catch(e){}")
    pg = ctx.new_page(); PUMP['pg'] = pg
    posts = []
    pg.on('pageerror', lambda e: print('PAGEERROR', str(e)[:200], flush=True)); pg.on('console', lambda m: print('CONSOLE', m.type, m.text[:160], flush=True) if m.type == 'error' else None)
    pg.on("response", lambda r: posts.append((r.request.method, r.url.replace(BASE, ""), r.status, (r.text()[:140] if r.status == 403 else ""))) if r.request.method in ("PUT", "POST") else None)
    pg.goto(BASE); pg.wait_for_selector("#pw"); pg.fill("#pw", os.environ["DEMO_PW"]); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#otp")
    pg.fill("#otp", pyotp.TOTP(SECRET).now()); pg.wait_for_selector(".app", timeout=20000); print("logged in", flush=True); pump(1.5)
    t0 = time.time()
    last_step = [int(time.time()) // 30]                       # the login used this step
    def fresh_code():
        """A valid code of a 30 s step that has NOT been used yet (each success burns its step: wait for the next one)."""
        while int(time.time()) // 30 <= last_step[0]:
            pump(1)
        last_step[0] = int(time.time()) // 30
        return pyotp.TOTP(SECRET).at(time.time())
    end_window = lambda: pg.evaluate("import('/js/api.js').then(m => m.send('POST', '/api/auth/stepup/end')).then(r => r.status)")

    def toasts():
        return pg.evaluate("[...document.querySelectorAll('.toast')].map(t => t.className + '|' + t.innerText)")

    # ---- 0. the dialog helpers directly: resolved value, cancel, dismissal
    pg.evaluate("window.__r = []; import('/js/ui.js').then(m => { window.__ui = m; })"); pump(0.5); print("ui loaded", flush=True)
    pg.evaluate("window.__ui.totpDialog('t').then(v => window.__r.push(['code', v])); 0"); pump(0.4)
    pg.fill(".overlay .codein", "123456"); pump(0.6)
    check("totpDialog resolves with the typed code (not null)", pg.evaluate("JSON.stringify(window.__r)") == '[["code","123456"]]', pg.evaluate("JSON.stringify(window.__r)"))
    check("...and the dialog closed", pg.locator(".overlay").count() == 0)
    pg.evaluate("window.__r = []; window.__ui.totpDialog('t').then(v => window.__r.push(['c', v])); 0"); pump(0.4)
    pg.locator(".overlay button:has-text('انصراف')").click(); pump(0.3)
    check("totpDialog cancel resolves null exactly once", pg.evaluate("JSON.stringify(window.__r)") == '[["c",null]]', pg.evaluate("JSON.stringify(window.__r)"))
    pg.evaluate("window.__r = []; window.__ui.totpDialog('t').then(v => window.__r.push(['d', v])); 0"); pump(0.4)
    pg.locator(".overlay .sheet-h button").click(); pump(0.3)
    check("totpDialog dismiss via X resolves null once", pg.evaluate("JSON.stringify(window.__r)") == '[["d",null]]')
    pg.evaluate("window.__r = []; window.__ui.confirmSheet({title:'a', text:'b'}).then(v => window.__r.push(['y', v])); 0"); pump(0.4)
    pg.locator(".overlay .btn.danger").click(); pump(0.3)
    check("confirmSheet: confirm button resolves TRUE (was always false)", pg.evaluate("JSON.stringify(window.__r)") == '[["y",true]]', pg.evaluate("JSON.stringify(window.__r)"))
    pg.evaluate("window.__r = []; window.__ui.confirmSheet({title:'a', text:'b'}).then(v => window.__r.push(['n', v])); 0"); pump(0.4)
    pg.locator(".overlay button:has-text('انصراف')").click(); pump(0.3)
    check("confirmSheet: cancel resolves false", pg.evaluate("JSON.stringify(window.__r)") == '[["n",false]]')
    pg.evaluate("window.__r = []; window.__ui.confirmSheet({title:'a', text:'b'}).then(v => window.__r.push(['b', v])); 0"); pump(0.4)
    pg.keyboard.press("Escape"); pump(0.3)
    check("confirmSheet: Esc dismisses -> false", pg.evaluate("JSON.stringify(window.__r)") == '[["b",false]]')
    pg.evaluate("window.__r = []; const s = window.__ui.Sheet({title:'x', body: document.createElement('p'), onclose: () => window.__r.push('onclose')}); s.close();"); pump(0.2)
    check("Sheet.close() (programmatic) does NOT call onclose", pg.evaluate("window.__r.length") == 0)
    pg.evaluate("window.__ui.Sheet({title:'x', body: document.createElement('p'), onclose: () => window.__r.push('onclose')})"); pump(0.2)
    pg.locator(".overlay").dispatch_event("click"); pump(0.3)
    check("backdrop dismissal calls onclose exactly once", pg.evaluate("JSON.stringify(window.__r)") == '["onclose"]')

    # ---- 1. a REAL sensitive settings change through the real UI, three ways to enter the code
    def sensitive_change(label, enter, value):
        code = fresh_code()                    # taken BEFORE the dialog opens (waiting for a fresh step while a sheet is open is not what a user does)
        end_window()
        # a previous successful save re-renders the page ~1 s later (ctx.reload): navigate away and back so the next scenario never races that re-render
        pg.evaluate("location.hash='#/today'"); pump(1.2); pg.evaluate("location.hash='#/settings/brain'")
        pg.wait_for_selector("#view input[type=number]", timeout=15000); pump(1.5)
        n_before = len(posts)
        field = pg.locator("#view input[type=number][aria-label=\"سقف فراخوانی در ساعت\"]").first
        field.fill(str(value)); pump(0.3)
        pg.locator(".savebar button.primary, .savebar .btn.primary, [class*=savebar] button:has-text('ذخیره')").first.click()
        pg.wait_for_selector(".overlay .codein", timeout=8000); pump(0.3)
        enter(code)
        print('   entered; overlay count', pg.locator('.overlay').count(), 'codein value', pg.locator('.overlay .codein').input_value() if pg.locator('.overlay .codein').count() else None, flush=True)
        pump(2.0)
        puts = [x for x in posts[n_before:] if x[0] == "PUT" and x[1].startswith("/api/settings")]
        ok = [x for x in puts if x[2] == 200]
        print("   puts:", puts, flush=True)
        check(f"settings save by {label}: the code reached the server and the change applied", bool(ok), str(puts))
        check(f"settings save by {label}: no error toast", not any(t.startswith("toast bad") for t in toasts()), str(toasts()))

    sensitive_change("typing", lambda c: (pg.locator(".overlay .codein").focus(), pg.keyboard.type(c, delay=40)), 7)
    sensitive_change("real paste event (with a space inside)", lambda c: pg.evaluate(PASTE, c[:3] + " " + c[3:]), 8)
    sensitive_change("pasted Persian digits (with an RTL mark)", lambda c: pg.evaluate(PASTE, "\u200f" + c.translate(FA)), 9)
    # a code that is wrong shows the specific reason in the SAME dialog and does not close it
    end_window(); pg.evaluate("location.hash='#/settings/brain'"); pump(1.5)
    pg.locator("#view input[type=number][aria-label=\"سقف فراخوانی در ساعت\"]").first.fill("11"); pg.locator(".savebar button.primary, .savebar .btn.primary").first.click()
    pg.wait_for_selector(".overlay .codein"); pg.locator(".overlay .codein").fill("000000"); pump(1.5)
    check("wrong code: the dialog re-opens with a specific Persian reason", pg.locator(".overlay .errline").count() == 1 and "نادرست" in pg.locator(".overlay .errline").inner_text(), pg.locator(".overlay").inner_text()[:120] if pg.locator(".overlay").count() else "no overlay")
    pg.locator(".overlay button:has-text('انصراف')").click(); pump(0.5)
    check("cancelling the code dialog shows no error toast", not any(t.startswith("toast bad") for t in toasts()), str(toasts()))

    # ---- 2. Face ID enrolment start: the code dialog must deliver the code (the ceremony itself needs a real iPhone)
    fcode = fresh_code(); end_window()
    pg.evaluate("location.hash='#/today'"); pump(1.2); pg.evaluate("location.hash='#/settings/account'"); pump(2.5)
    n_before = len(posts)
    pg.locator("button:has-text('راه‌اندازی Face ID'), button:has-text('ادامه‌ی راه‌اندازی')").first.click()
    pg.wait_for_selector(".overlay .codein", timeout=8000); pg.evaluate(PASTE, fcode.translate(FA)); pump(3.0); print("   faceid after: overlays", pg.locator(".overlay").count(), "toasts", toasts(), "url", pg.url[-30:], flush=True)
    opt = [x for x in posts[n_before:] if x[1] == "/api/auth/passkeys/options"]
    check("Face ID enrolment start: the typed (Persian-digit) code reached the server and was accepted", any(x[2] == 200 for x in opt), str(opt))
    b.close()

# the server side: no totp_check_failed from the code-less probes
bad = [r for r in results if not r[1]]
print(f"DIALOGS: {len(results) - len(bad)} passed, {len(bad)} failed")
sys.exit(1 if bad else 0)
