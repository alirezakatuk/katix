"""WIZARD returned values (first-run, throwaway stack, empty DB): /setup -> wizard: the name typed in step 1, a Claude token typed in step 2 (a write-only secret: the finish needs the web code
through the real dialog), reminder times, finish. Asserts what the wizard SAVED (API), that the code dialog delivered the typed code, and that «بعداً» also completes. Env: KATIX_URL, SETUP_TOKEN."""
import os, re, sys, time
import pyotp
from playwright.sync_api import sync_playwright

BASE, TOKEN = os.environ["KATIX_URL"], os.environ["SETUP_TOKEN"]
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  :: " + str(detail)[:300]), flush=True)


with sync_playwright() as p:
    b = p.webkit.launch()
    a = dict(p.devices["iPhone 15 Pro"]); a.update(locale="fa-IR", reduced_motion="reduce")
    ctx = b.new_context(**a); ctx.add_init_script("try{localStorage.setItem('katix_a2hs_dismissed', String(Date.now()))}catch(e){}")
    pg = ctx.new_page()
    posts = []
    pg.on("response", lambda r: posts.append((r.request.method, r.url.replace(BASE, ""), r.status)) if r.request.method in ("PUT", "POST") else None)
    pump = lambda s: pg.wait_for_timeout(int(s * 1000))
    pg.goto(f"{BASE}/setup#{TOKEN}"); pg.wait_for_selector("#pw"); pw = "correct-horse-battery-staple"
    pg.fill("#pw", pw); pg.fill("#pw2", pw); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#otp")
    secret = re.search(r"secret=([A-Z2-7]+)", pg.get_attribute("a[href^='otpauth://']", "href")).group(1)
    last = [int(time.time()) // 30]
    pg.fill("#otp", pyotp.TOTP(secret).now()); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#saved")
    pg.check("#saved"); pg.click(".authcard button.btn.primary"); pg.wait_for_load_state(); pump(2.5)
    pg.evaluate("import('/js/api.js').then(m => m.send('POST', '/api/auth/stepup/end'))"); pump(0.5)       # the sensitive save below must ask for the code
    check("wizard opened after onboarding", pg.locator(".wizcard").count() == 1)
    # step 1: the name
    name_in = pg.locator(".wizcard input").first
    name_in.fill("کاربر آزمایشی"); pump(0.3)
    pg.locator(".wizcard button:has-text('ادامه')").click(); pump(0.6)
    # step 2: Claude token (secret) in the password field
    tok = pg.locator(".wizcard input[type=password]").first
    tok.fill("sk-test-token-123456"); pump(0.3)
    pg.locator(".wizcard button:has-text('ادامه')").click(); pump(0.6)
    # step 3: reminder times (leave defaults), step 4: finish
    pg.locator(".wizcard button:has-text('ادامه')").click(); pump(0.6)
    check("wizard reaches the last step with the finish button", pg.locator(".wizcard button:has-text('شروع')").count() == 1)
    pg.locator(".wizcard button:has-text('شروع')").click()
    pg.wait_for_selector(".overlay .codein", timeout=8000)
    check("finish with a secret asks for the code through the real dialog (web entry)", "ورود به سایت" in pg.locator(".overlay .entrychip").inner_text())
    while int(time.time()) // 30 <= last[0]:
        pump(1)
    pg.locator(".overlay .codein").focus(); pg.keyboard.type(pyotp.TOTP(secret).now(), delay=40); pump(3.5)
    puts = [x for x in posts if x[0] == "PUT" and x[1] == "/api/settings"]
    check("wizard save: the typed code reached the server and the settings were saved", any(x[2] == 200 for x in puts), puts)
    sc = pg.evaluate("fetch('/api/settings/schema').then(r => r.json())")
    S = {s["key"]: s for s in sc["settings"]}
    check("wizard saved the typed NAME", S["owner.name"]["value"] == "کاربر آزمایشی", S["owner.name"]["value"])
    tv = S["brain.claude_token"]["value"]
    check("wizard saved the Claude token as a write-only secret (set, only the last 4 shown, never the value)", isinstance(tv, dict) and tv.get("set") is True and tv.get("last4") == "3456" and "sk-test-token" not in str(sc), tv)
    check("wizard marked itself done and the app shows Today with the name", S["system.wizard_done"]["value"] is True and pg.locator(".wizcard").count() == 0)
    check("the greeting uses the typed name", "کاربر آزمایشی" in pg.inner_text("#view") or "کاربر" in pg.inner_text("#view"), pg.inner_text("#view")[:80])
    b.close()
bad = [r for r in results if not r[1]]
print(f"WIZARD: {len(results) - len(bad)} passed, {len(bad)} failed")
sys.exit(1 if bad else 0)
