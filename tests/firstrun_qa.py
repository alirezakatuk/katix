"""FIRST-RUN QA (WebKit, iPhone size) on a THROWAWAY stack with an EMPTY database and NO tokens: /setup -> wizard (skipped via 'later') -> every page and every settings group.
Reports: raw English errors, 'undefined'/'null'/'NaN'/'[object', infinite skeletons, console errors, HTTP >= 400, and the chat answer without a Claude token.
Env: KATIX_URL, SETUP_TOKEN. Output: screenshots + report.json in the out dir."""
import json, os, re, sys, time
import pyotp
from playwright.sync_api import sync_playwright

BASE, TOKEN, OUT = os.environ["KATIX_URL"], os.environ["SETUP_TOKEN"], sys.argv[1]
os.makedirs(OUT, exist_ok=True)
PAGES = ["today", "chat", "tasks", "notes", "goals", "health", "monitor", "servers", "approvals", "manager", "news", "content", "reports", "automations", "settings"]
GROUPS = None
BAD_TEXT = re.compile(r"undefined|\bnull\b|NaN|\[object|Traceback|Internal Server|Unauthorized|Forbidden|Not Found|Failed to|TypeError|Error:|error_|invalid_|\{\"|HTTP \d{3}", re.I)
report = {"pages": {}, "problems": [], "chat": None}
with sync_playwright() as p:
    b = p.webkit.launch()
    if os.environ.get("QA_DEVICE") == "desktop":
        a = dict(viewport={"width": 1440, "height": 900}, device_scale_factor=1, locale="fa-IR", color_scheme="dark", reduced_motion="reduce")
    else:
        a = dict(p.devices["iPhone 15 Pro"]); a.update(locale="fa-IR", color_scheme="dark", reduced_motion="reduce", viewport={"width": 393, "height": 852}, device_scale_factor=2)
    ctx = b.new_context(**a); ctx.add_init_script("try{localStorage.setItem('katix_a2hs_dismissed', String(Date.now()))}catch(e){}")
    pg = ctx.new_page()
    cur = {"page": "setup"}
    pg.on("console", lambda m: m.type == "error" and "Refused to apply a stylesheet" not in m.text and "status of 4" not in m.text and report["problems"].append(f"{cur['page']}: console: {m.text[:120]}"))
    pg.on("pageerror", lambda e: report["problems"].append(f"{cur['page']}: pageerror: {str(e)[:120]}"))
    pg.on("response", lambda r: r.status >= 400 and r.url.startswith(BASE) and report["problems"].append(f"{cur['page']}: HTTP {r.status} {r.url.replace(BASE, '')}"))
    # ---- onboarding
    pg.goto(f"{BASE}/setup#{TOKEN}"); pg.wait_for_selector("#pw"); pw = "correct-horse-battery-staple"
    pg.fill("#pw", pw); pg.fill("#pw2", pw); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#otp")
    secret = re.search(r"secret=([A-Z2-7]+)", pg.get_attribute("a[href^='otpauth://']", "href")).group(1)
    pg.fill("#otp", pyotp.TOTP(secret).now()); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#saved")
    pg.check("#saved"); pg.click(".authcard button.btn.primary"); pg.wait_for_load_state(); time.sleep(2)
    # ---- wizard: walk it, screenshot each step, finish
    n = 0
    for _ in range(6):
        if pg.locator("text=راه‌اندازی اولیه").count() == 0: break
        pg.screenshot(path=f"{OUT}/wizard-{n}.png"); n += 1
        btn = pg.locator(".authcard .btn.primary, .wizard .btn.primary").last
        if btn.count() == 0: break
        btn.click(); time.sleep(1.0)
    cur["page"] = "after-wizard"; time.sleep(1.5)
    def scan(name):
        cur["page"] = name
        pg.wait_for_selector("#view > *", timeout=20000)
        try: pg.wait_for_function("() => { const v = document.querySelector('#view'); return v && v.firstChild && !v.querySelector('.skeleton'); }", timeout=12000); spinner = False
        except Exception: spinner = True
        time.sleep(0.8)
        txt = pg.inner_text("#view")
        diag = pg.evaluate("() => { const v = document.querySelector('#view'); const c = v.firstElementChild; const r = c.getBoundingClientRect(); return {vop: getComputedStyle(v).opacity, cop: getComputedStyle(c).opacity, h: Math.round(r.height), top: Math.round(r.top), cls: c.className, disp: getComputedStyle(c).display}; }")
        bad = sorted(set(m.group(0) for m in BAD_TEXT.finditer(txt)))
        latin = sorted(set(re.findall(r"\b[A-Z][a-z]{3,}(?: [a-z]{2,}){1,}\b", txt)))   # English sentences
        empty_actions = pg.locator("#view .btn, #view a.btn").count()
        report["pages"][name] = {"spinner": spinner, "bad_text": bad, "english_sentences": latin[:5], "buttons": empty_actions, "chars": len(txt), "diag": diag}
        if spinner: report["problems"].append(f"{name}: skeleton never settled")
        if bad: report["problems"].append(f"{name}: suspicious text {bad}")
        if latin: report["problems"].append(f"{name}: English sentence(s) {latin[:3]}")
        pg.screenshot(path=f"{OUT}/{name.replace('/', '-')}.png", full_page=False)
    pg.goto(f"{BASE}/#/today"); time.sleep(1.5)
    for page in PAGES:
        pg.evaluate("location.hash=%r" % ("#/" + page)); scan(page)
    # ---- settings groups from the real schema
    schema = pg.evaluate("fetch('/api/settings/schema').then(r=>r.json())")
    groups = [g["id"] for g in schema["groups"]] + ["push", "memory", "prompts", "proposals", "account", "config", "sysinfo", "voicesetup"]
    for g in groups:
        pg.evaluate("location.hash=%r" % ("#/settings/" + g)); scan("settings/" + g)
    # ---- chat without a Claude token
    try:
        pg.evaluate("location.hash='#/chat'"); time.sleep(1.5)
        cur["page"] = "chat-send"
        if not pg.locator("textarea.textarea").first.is_visible():
            pg.locator("#view .btn.primary, #view .btn.icon").first.click(); time.sleep(1.2)
        box = pg.locator("textarea.textarea").first
        box.fill("سلام، امروز چه کارهایی دارم؟"); box.press("Enter")
        time.sleep(15)
        report["chat"] = pg.inner_text("#view")[-600:]
        pg.screenshot(path=f"{OUT}/chat-answer.png")
    except Exception as e:
        report["chat"] = "SCRIPT: could not drive chat: " + str(e)[:150]
        pg.screenshot(path=f"{OUT}/chat-answer.png")
    b.close()
json.dump(report, open(f"{OUT}/report.json", "w"), ensure_ascii=False, indent=1)
print(json.dumps({"problems": report["problems"], "chat": report["chat"]}, ensure_ascii=False, indent=1)[:6000])
