"""UI-driven tests for the last dialogs: EXECUTOR code step (risky approval) and MANAGER release (+ web code to lift the app panic). Demo stack has a real executor with a fake runner and the demo manager."""
import os, sys, time
import pyotp
from playwright.sync_api import sync_playwright

BASE = os.environ.get("KATIX_URL", "http://127.0.0.1:8471")
WEB, MGR, EXE = os.environ["DEMO_TOTP"], os.environ["MGR_TOTP"], os.environ["EXE_TOTP"]
results, PUMP = [], {}


def pump(sec):
    PUMP["pg"].wait_for_timeout(int(sec * 1000))


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  :: " + str(detail)[:300]), flush=True)


used = {WEB: [int(time.time()) // 30], MGR: [], EXE: []}


def fresh(secret):
    while int(time.time()) // 30 in used[secret]:
        pump(1)
    used[secret].append(int(time.time()) // 30)
    return pyotp.TOTP(secret).at(time.time())


with sync_playwright() as p:
    b = p.webkit.launch()
    a = dict(p.devices["iPhone 15 Pro"]); a.update(locale="fa-IR", reduced_motion="reduce")
    ctx = b.new_context(**a); ctx.add_init_script("try{localStorage.setItem('katix_a2hs_dismissed', String(Date.now()))}catch(e){}")
    pg = ctx.new_page(); PUMP["pg"] = pg
    posts = []
    pg.on("response", lambda r: posts.append((r.request.method, r.url.replace(BASE, ""), r.status)) if r.request.method in ("PUT", "POST") else None)
    pg.goto(BASE); pg.wait_for_selector("#pw"); pg.fill("#pw", os.environ["DEMO_PW"]); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#otp")
    pg.fill("#otp", pyotp.TOTP(WEB).now()); pg.wait_for_selector(".app", timeout=20000); pump(1.5)
    call = lambda method, path, body=None: pg.evaluate("(a) => import('/js/api.js').then(m => m.send(a[0], a[1], a[2]).then(r => r.status))", [method, path, body])
    nav = lambda h_: (pg.evaluate("location.hash='#/today'"), pump(1.0), pg.evaluate(f"location.hash='{h_}'"), pump(1.8))

    # ---- executor code step: a risky action proposed through the API, approved through the real dialog with the EXECUTOR code
    st = call("POST", "/api/approvals/propose", {"action": "docker_restart", "params": {"container": "web-1"}, "reason": "ui test"})
    check("a risky action can be proposed in the demo (executor present)", st == 200, st)
    nav("#/approvals")
    btn = pg.locator("button:has-text('تأیید با کد اجراکننده')")
    check("approvals page offers the executor-code approval", btn.count() >= 1, pg.inner_text("#view")[:100])
    btn.first.click(); pg.wait_for_selector(".overlay .codein", timeout=6000)
    check("executor code dialog names the EXECUTOR entry", "Katix executor" in pg.locator(".overlay .entrychip").inner_text())
    code = fresh(EXE); pg.locator(".overlay .codein").focus(); pg.keyboard.type(code, delay=40); pump(3.0)
    ap = [x for x in posts if "/approve" in x[1] and "/approvals/" in x[1]]
    check("executor code step: the typed executor code approved and executed the action", any(x[2] == 200 for x in ap), ap)
    # the WEB code must not work in the executor dialog (and the message says which entry is wanted)
    call("POST", "/api/approvals/propose", {"action": "docker_stop", "params": {"container": "web-1"}, "reason": "ui test 2"})
    nav("#/approvals")
    pg.locator("button:has-text('تأیید با کد اجراکننده')").first.click(); pg.wait_for_selector(".overlay .codein", timeout=6000)
    pg.locator(".overlay .codein").fill(fresh(WEB)); pump(3.0)
    ap = [x for x in posts if "/approve" in x[1] and "/approvals/" in x[1]]
    check("executor dialog: the web login code is refused (403)", ap[-1][2] == 403, ap)
    if pg.locator(".overlay").count():
        pg.keyboard.press("Escape"); pump(0.5)

    # ---- manager release: panic -> Manager page shows the lock -> release dialog (manager code) -> released; then lift the APP panic with the web code through the real dialog
    pg.evaluate("import('/js/api.js').then(m => m.send('POST', '/api/auth/stepup/end'))"); pump(0.5)
    check("panic can be pulled", call("POST", "/api/security/panic", {"on": True}) == 200)
    nav("#/manager")
    rel = pg.locator("button:has-text('آزادسازی')")
    check("manager page shows the panic state with a release button", rel.count() >= 1, pg.inner_text("#view")[:120])
    rel.first.click(); pg.wait_for_selector(".overlay .codein", timeout=6000)
    check("manager release dialog names the MANAGER entry", "Katix manager" in pg.locator(".overlay .entrychip").inner_text())
    code = fresh(MGR); pg.locator(".overlay .codein").focus(); pg.keyboard.type(code, delay=40); pump(3.0)
    rl = [x for x in posts if x[1] == "/api/manager/release"]
    check("manager release: the typed manager code released the manager lock", any(x[2] == 200 for x in rl), rl)
    # lift the app panic: the UI path is Settings -> account -> «حالت اضطراری» -> خروج (needs the web code)
    nav("#/settings/account")
    pg.locator("button:has-text('خروج از حالت اضطراری')").first.click()
    pg.wait_for_selector(".overlay .codein", timeout=6000)
    check("app panic lift dialog names the web entry", "ورود به سایت" in pg.locator(".overlay .entrychip").inner_text())
    code = fresh(WEB); pg.locator(".overlay .codein").focus(); pg.keyboard.type(code, delay=40); pump(3.0)
    pn = [x for x in posts if x[1] == "/api/security/panic"]
    check("lifting the app panic with the typed web code worked", pn and pn[-1][2] == 200 and pg.evaluate("fetch('/api/health').then(r => r.status)") == 200, pn)
    b.close()
bad = [r for r in results if not r[1]]
print(f"DIALOGS3: {len(results) - len(bad)} passed, {len(bad)} failed")
sys.exit(1 if bad else 0)
