"""Screenshots of the first-run flow (setup link -> password -> authenticator -> recovery codes -> wizard steps) on a FRESH throwaway stack,
in one language and one device/theme (VARIANT=iphone:dark|iphone:light|desktop:dark). Run through ./shots-setup.sh. Usage: python shots_setup.py <outdir>"""
import os, re, sys, time
import pyotp
from playwright.sync_api import sync_playwright

BASE, TOKEN, OUT = os.environ["KATIX_URL"], os.environ["SETUP_TOKEN"], sys.argv[1]
LANG = os.environ.get("SHOT_LANG", "en")
DEV, THEME = os.environ.get("VARIANT", "iphone:dark").split(":")
with sync_playwright() as p:
    b = p.webkit.launch()
    if DEV == "desktop":
        a = dict(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    else:
        a = dict(p.devices["iPhone 15 Pro"]); a.update(viewport={"width": 393, "height": 852}, device_scale_factor=2)
    a.update(locale="fa-IR" if LANG == "fa" else "en-US", color_scheme=THEME, reduced_motion="reduce")
    c = b.new_context(**a)
    c.add_init_script("try{localStorage.setItem('katix_a2hs_dismissed', String(Date.now()))}catch(e){}")
    c.add_init_script("try{localStorage.setItem('katix.lang', '%s')}catch(e){}" % LANG)
    if DEV != "desktop":
        c.add_init_script("document.addEventListener('DOMContentLoaded',()=>{document.documentElement.style.setProperty('--safe-top','47px');document.documentElement.style.setProperty('--safe-bottom','34px')})")
    pg = c.new_page()
    pump = lambda s: pg.wait_for_timeout(int(s * 1000))
    shot = lambda name: pg.screenshot(path=f"{OUT}/{name}-{DEV}-{THEME}.png")
    pg.goto(f"{BASE}/setup#{TOKEN}"); pg.wait_for_selector("#pw"); pump(0.6); shot("setup-1-password")
    pw = "correct-horse-battery-staple"
    pg.fill("#pw", pw); pg.fill("#pw2", pw); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#otp"); pump(0.5); shot("setup-2-authenticator")
    secret = re.search(r"secret=([A-Z2-7]+)", pg.get_attribute("a[href^='otpauth://']", "href")).group(1)
    pg.fill("#otp", pyotp.TOTP(secret).now()); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#saved"); pump(0.5); shot("setup-3-recovery-codes")
    pg.check("#saved"); pg.click(".authcard button.btn.primary"); pg.wait_for_selector(".wizcard", timeout=20000); pump(0.8)
    names = ["wizard-1-you", "wizard-2-connections", "wizard-3-reports", "wizard-4-ready"]
    for i, n in enumerate(names):
        shot(n)
        if i < len(names) - 1:
            pg.locator(".wizcard .row button.primary").last.click(); pump(0.7)
    b.close()
print("setup shots ok", DEV, THEME, LANG)
