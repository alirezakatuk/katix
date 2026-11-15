"""UI screenshots with WebKit (the iPhone engine) against the demo stack.
Usage (inside katix-webkit:dev, host network): python shots.py <outdir> [page ...]
Devices: iphone (393x852), promax (430x932), small (360x740, Android-sized), desktop (1440x900); themes dark/light.
One real login (password + TOTP), then every page. Reports console errors and HTTP >= 400."""
import os, sys, time
import pyotp
from playwright.sync_api import sync_playwright

BASE = os.environ.get("KATIX_URL", "http://127.0.0.1:8471")
OUT = sys.argv[1]
PAGES = sys.argv[2:] or ["login", "today", "chat", "chat/1", "tasks", "notes", "goals", "health", "monitor", "servers", "approvals", "manager", "news", "content", "reports", "reports/1",
                         "automations", "act/reminder/1", "settings/owner", "settings/push", "settings/account", "settings/ui", "settings/sysinfo"]
# settings/push freezes headless WebKit at desktop size (main thread stuck; iPhone sizes are fine) - skipped here so the run completes
SKIP_DESKTOP = set()      # settings/push used to freeze (awaited serviceWorker.ready forever): now a regression check, fixed in push.js
LANG = os.environ.get("SHOT_LANG", "fa")          # fa | en: the UI language of this run (the demo data must be seeded in the same language: ./demo.sh reset <lang>)
DEVICES = os.environ.get("SHOT_DEVICES", "iphone,promax,small,desktop").split(",")
os.makedirs(OUT, exist_ok=True)
problems = []


A11Y_JS = """() => {
  const out = [];
  const name = (e) => (e.getAttribute('aria-label') || e.getAttribute('aria-labelledby') || e.getAttribute('title') || e.innerText || e.textContent || '').trim();
  document.querySelectorAll('button, a[href], [role=button], [role=tab], [role=switch], [role=checkbox]').forEach((e) => { if (!name(e) && !e.querySelector('img[alt]:not([alt=""])')) out.push('unnamed ' + e.tagName.toLowerCase() + '.' + (e.className || '').toString().slice(0, 30)); });
  document.querySelectorAll('input:not([type=hidden]), select, textarea').forEach((e) => { const lab = e.id && document.querySelector('label[for="' + e.id + '"]'); if (!name(e) && !e.getAttribute('placeholder') && !lab && !e.closest('label')) out.push('unlabelled ' + e.tagName.toLowerCase() + '[' + (e.type || '') + ']'); });
  document.querySelectorAll('[tabindex]').forEach((e) => { if (Number(e.getAttribute('tabindex')) > 0) out.push('positive tabindex'); });
  const ids = {}; document.querySelectorAll('[id]').forEach((e) => { ids[e.id] = (ids[e.id] || 0) + 1; }); Object.entries(ids).forEach(([k, v]) => v > 1 && out.push('duplicate id ' + k));
  document.querySelectorAll('img').forEach((e) => { if (!e.hasAttribute('alt')) out.push('img without alt'); });
  if (!document.documentElement.lang) out.push('html lang missing'); if (!document.querySelector('h1, h2')) out.push('no heading');
  return [...new Set(out)];
}"""


def ctx_args(p, dev, theme, state=None):
    if dev == "desktop":
        a = dict(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    else:
        base = {"iphone": "iPhone 15 Pro", "promax": "iPhone 15 Pro Max"}.get(dev)
        a = dict(p.devices[base]) if base else dict(p.devices["iPhone 15 Pro"], viewport={"width": 360, "height": 740}, screen={"width": 360, "height": 740})
        a["device_scale_factor"] = 2
        a["viewport"] = {"width": 393, "height": 852} if dev == "iphone" else {"width": 430, "height": 932} if dev == "promax" else {"width": 360, "height": 740}   # installed PWA: no Safari chrome
    a.update(locale="fa-IR" if LANG == "fa" else "en-US", color_scheme=theme, reduced_motion="reduce")   # headless WebKit can leave entry animations at frame 0; reduced motion also exercises that code path
    if state:
        a["storage_state"] = state
    return a


with sync_playwright() as p:
    b = p.webkit.launch()
    if "login" in PAGES:
        for dev in DEVICES:
            for theme in ("dark", "light"):
                ctx = b.new_context(**ctx_args(p, dev, theme)); ctx.add_init_script("try{localStorage.setItem('katix.lang', '%s')}catch(e){}" % LANG)
                pg = ctx.new_page(); pg.goto(BASE); pg.wait_for_selector(".authcard"); time.sleep(0.5)
                pg.screenshot(path=f"{OUT}/login-{dev}-{theme}.png")
                pg.fill("#pw", "x"); pg.click(".authcard .btn.primary"); time.sleep(0.5)
                pg.screenshot(path=f"{OUT}/login2-{dev}-{theme}.png"); ctx.close()
    ctx0 = b.new_context(**ctx_args(p, "desktop", "dark")); ctx0.add_init_script("try{localStorage.setItem('katix.lang', '%s')}catch(e){}" % LANG)
    pg = ctx0.new_page(); pg.goto(BASE); pg.wait_for_selector("#pw"); pg.fill("#pw", os.environ["DEMO_PW"]); pg.click(".authcard .btn.primary")
    pg.wait_for_selector("#otp"); code = pyotp.TOTP(os.environ["DEMO_TOTP"]).now()
    pg.fill("#otp", code)
    pg.wait_for_selector(".app", timeout=20000)
    state = ctx0.storage_state()   # includes localStorage katix.lang; ctx0.close()
    for dev in DEVICES:
        for theme in ("dark", "light"):
            ctx = b.new_context(**ctx_args(p, dev, theme, state))
            ctx.add_init_script("try{localStorage.setItem('katix_a2hs_dismissed', String(Date.now()))}catch(e){}")
            ctx.add_init_script("try{localStorage.setItem('katix.lang', '%s')}catch(e){}" % LANG)
            pg = ctx.new_page()
            if dev != "desktop":   # Playwright cannot emulate the notch/home-indicator insets: set the app's safe-area variables instead
                ctx.add_init_script("document.addEventListener('DOMContentLoaded',()=>{document.documentElement.style.setProperty('--safe-top','47px');document.documentElement.style.setProperty('--safe-bottom','34px')})")
            # "Refused to apply a stylesheet" is raised by Playwright's own full-page capture, not by the app (browsing without screenshots is clean)
            pg.on("console", lambda m: problems.append(f"console:{m.text}") if (m.type == "error" and "Refused to apply a stylesheet" not in m.text) else None)
            pg.on("pageerror", lambda e: problems.append(f"pageerror:{e}"))
            pg.on("response", lambda r: problems.append(f"{r.status} {r.url}") if r.status >= 400 and "/api/auth/me" not in r.url else None)
            for page in [x for x in PAGES if x != "login" and not (dev == "desktop" and x in SKIP_DESKTOP)]:
                if "#/" in pg.url: pg.evaluate("window.location.hash = %r" % ("#/" + page))
                else: pg.goto(f"{BASE}/#/{page}")
                pg.wait_for_selector("#view > *", timeout=20000)
                pg.wait_for_function("() => { const v = document.querySelector('#view'); return v && v.firstChild && !v.querySelector('.skeleton'); }", timeout=20000); time.sleep(0.9)   # settled: skeletons gone, entry animation finished
                pg.evaluate("document.documentElement.setAttribute('data-theme', %r)" % theme)
                time.sleep(0.3)
                if dev == "iphone" and theme == "dark":
                    for issue in pg.evaluate(A11Y_JS): problems.append(f"a11y {page}: {issue}")
                name = f"{OUT}/{page.replace('/', '-')}-{dev}-{theme}"
                if dev != "desktop":
                    pg.screenshot(path=name + ".png")                       # first screen as the user sees it: tab bar, safe areas
                    pg.evaluate("document.querySelectorAll('.tabbar,.top').forEach(e => e.style.position = 'static')")
                    pg.screenshot(path=name + "-full.png", full_page=True)
                    pg.evaluate("document.querySelectorAll('.tabbar,.top').forEach(e => e.style.position = '')")
                else:
                    pg.screenshot(path=name + ".png", full_page=True)
            ctx.close()
    b.close()
print("problems:", sorted(set(problems)) or "none")
sys.exit(1 if problems else 0)
