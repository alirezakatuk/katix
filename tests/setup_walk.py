"""WebKit (iPhone size) walk of first-run onboarding against a THROWAWAY fresh stack: /setup#token -> password -> authenticator -> code -> recovery codes -> wizard -> Today.
Env: KATIX_URL, SETUP_TOKEN, OUT dir. Reports console errors and HTTP >= 400 (except the expected ones)."""
import os, re, sys, time
import pyotp
from playwright.sync_api import sync_playwright

BASE, TOKEN, OUT = os.environ["KATIX_URL"], os.environ["SETUP_TOKEN"], sys.argv[1]
os.makedirs(OUT, exist_ok=True)
problems = []
with sync_playwright() as p:
    b = p.webkit.launch()
    a = dict(p.devices["iPhone 15 Pro"]); a.update(locale="fa-IR", color_scheme="dark", reduced_motion="reduce", viewport={"width": 393, "height": 852}, device_scale_factor=2)
    ctx = b.new_context(**a)
    pg = ctx.new_page()
    pg.on("console", lambda m: m.type == "error" and "Refused to apply a stylesheet" not in m.text and problems.append("console:" + m.text))
    pg.on("pageerror", lambda e: problems.append("pageerror:" + str(e)))
    pg.on("response", lambda r: r.status >= 400 and problems.append(f"http {r.status} {r.url}"))
    pg.goto(f"{BASE}/setup#{TOKEN}")
    pg.wait_for_selector("#pw"); time.sleep(0.5)
    assert "#" not in pg.url, "token must be removed from the address bar"
    pg.screenshot(path=f"{OUT}/setup-1-password.png")
    pg.fill("#pw", "short"); pg.fill("#pw2", "short"); pg.click(".authcard button.btn.primary"); time.sleep(0.3)
    assert "۱۲" in pg.inner_text(".err"), pg.inner_text(".err")
    pw = "correct-horse-battery-staple"
    pg.fill("#pw", pw); pg.fill("#pw2", pw); pg.click(".authcard button.btn.primary")
    pg.wait_for_selector("#otp"); time.sleep(0.5)
    uri = pg.get_attribute("a[href^='otpauth://']", "href")
    secret = re.search(r"secret=([A-Z2-7]+)", uri).group(1)
    pg.screenshot(path=f"{OUT}/setup-2-authenticator.png")
    pg.fill("#otp", "000000"); pg.click(".authcard button.btn.primary"); time.sleep(0.5)
    assert pg.inner_text(".err").strip(), "wrong code must show an error"
    pg.fill("#otp", pyotp.TOTP(secret).now()); pg.click(".authcard button.btn.primary")
    pg.wait_for_selector("#saved"); time.sleep(0.5)
    pg.screenshot(path=f"{OUT}/setup-3-recovery.png")
    codes = pg.locator("code").all_inner_texts()
    assert len([c for c in codes if re.fullmatch(r"[0-9a-f]{10}", c)]) == 8, codes
    pg.click(".authcard button.btn.primary"); time.sleep(0.3)
    assert pg.inner_text(".err").strip(), "must confirm codes saved"
    pg.check("#saved"); pg.click(".authcard button.btn.primary")
    pg.wait_for_load_state(); time.sleep(2.5)
    pg.screenshot(path=f"{OUT}/setup-4-after.png")
    shot = 5
    for _ in range(8):                                        # click through the first-run wizard whatever it looks like
        txt = pg.inner_text("body")
        if pg.locator(".overlay, .wizard, [class*=wiz]").count() == 0:
            break
        btns = pg.locator(".overlay .btn.primary, .wizard .btn.primary, [class*=wiz] .btn.primary")
        if btns.count() == 0:
            break
        pg.screenshot(path=f"{OUT}/setup-{shot}-wizard.png"); shot += 1
        btns.last.click(); time.sleep(0.8)
    pg.goto(f"{BASE}/#/today"); time.sleep(2)
    pg.screenshot(path=f"{OUT}/setup-{shot}-today.png")
    st = pg.evaluate("fetch('/api/setup/status').then(r=>r.json())")
    assert st == {"needed": False}, st
    r = pg.evaluate("fetch('/api/setup/begin',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({token:%r})}).then(r=>r.status)" % TOKEN)
    assert r == 409, r
    me = pg.evaluate("fetch('/api/auth/me').then(r=>r.status)")
    assert me == 200, me
    b.close()
bad = [x for x in problems if "/api/setup/begin" not in x or "409" not in x]
print("problems:", bad or "none")
sys.exit(1 if bad else 0)
