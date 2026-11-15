"""«بخش‌ها» and the Persian audit list driven in WebKit (iPhone size, dark + light) with REAL toggling; screenshots to /out. Checks the visible text, the effect on the menu, and the API state."""
import json, os, sys, time
import pyotp
from playwright.sync_api import sync_playwright

BASE = os.environ.get("KATIX_URL", "http://127.0.0.1:8471")
OUT = sys.argv[1] if len(sys.argv) > 1 else "/out"
os.makedirs(OUT, exist_ok=True)
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  :: " + str(detail)[:300]), flush=True)


with sync_playwright() as p:
    b = p.webkit.launch()
    for theme in ("dark", "light"):
        a = dict(p.devices["iPhone 15 Pro"]); a.update(locale="fa-IR", reduced_motion="reduce", color_scheme=theme)
        ctx = b.new_context(**a); ctx.add_init_script("try{localStorage.setItem('katix_a2hs_dismissed', String(Date.now()))}catch(e){}")
        pg = ctx.new_page()
        errs = []
        pg.on("pageerror", lambda e: errs.append(str(e)[:150]))
        pg.on("response", lambda r: errs.append(f"HTTP {r.status} {r.url}") if r.status >= 400 and "/api/" in r.url and r.status != 403 and "/api/auth/me" not in r.url else None)
        pg.goto(BASE); pg.wait_for_selector("#pw"); pg.fill("#pw", os.environ["DEMO_PW"]); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#otp")
        if theme == "light":
            pass
        pg.fill("#otp", pyotp.TOTP(os.environ["DEMO_TOTP"]).at(time.time() + (30 if theme == "light" else 0))); pg.wait_for_selector(".app", timeout=20000); pg.wait_for_timeout(1500)
        api = lambda path, method="GET": pg.evaluate("(a) => import('/js/api.js').then(m => m.api(a[0], {method: a[1]}).then(r => r.json()))", [path, method])
        pg.evaluate("location.hash='#/sections'"); pg.wait_for_selector(".sections .sec", timeout=10000); pg.wait_for_timeout(1000)
        n = pg.locator(".sections .sec").count()
        check(f"[{theme}] sections page lists every section", n == 15, n)
        check(f"[{theme}] page shows the Persian header and counter", "بخش‌ها" in pg.inner_text(".sections") and "روشن" in pg.inner_text(".sections"))
        pg.screenshot(path=f"{OUT}/sections-{theme}.png"); pg.screenshot(path=f"{OUT}/sections-{theme}-full.png", full_page=True)
        # toggle the news section off through the real switch
        card = pg.locator(".sections .sec", has=pg.locator("h3", has_text="اخبار")).first
        card.locator("header button[role=switch]").click(); pg.wait_for_timeout(1500)
        state = {s["id"]: s for s in api("/api/settings/sections")["sections"]}
        check(f"[{theme}] news switch off: API says off", state["news"]["on"] is False, state["news"])
        check(f"[{theme}] the card is dimmed and the news page is closed", "off" in (pg.locator(".sections .sec", has=pg.locator("h3", has_text="اخبار")).first.get_attribute("class") or ""))
        pg.evaluate("location.hash='#/news'"); pg.wait_for_timeout(1200)
        check(f"[{theme}] the news page is not shown while the section is off (falls back to Today)", "اخبار" not in pg.inner_text("header.top, .top") and "صبح" in pg.inner_text("#view") or "امروز" in pg.inner_text(".top"), pg.inner_text(".top")[:40])
        pg.evaluate("location.hash='#/sections'"); pg.wait_for_selector(".sections .sec"); pg.wait_for_timeout(800)
        pg.screenshot(path=f"{OUT}/sections-{theme}-news-off.png")
        card = pg.locator(".sections .sec", has=pg.locator("h3", has_text="اخبار")).first
        card.locator("header button[role=switch]").click(); pg.wait_for_timeout(1500)
        check(f"[{theme}] news switch on again", {s["id"]: s for s in api("/api/settings/sections")["sections"]}["news"]["on"] is True)
        # a sub-switch: health water
        hc = pg.locator(".sections .sec", has=pg.locator("h3", has_text="سلامت")).first
        water = hc.locator(".list.sub .li", has_text="آب").locator("button[role=switch]")
        water.click(); pg.wait_for_timeout(1500)
        h = {s["id"]: s for s in api("/api/settings/sections")["sections"]}["health"]
        check(f"[{theme}] health water sub-switch off: API says off, others stay on", next(x for x in h["subs"] if x["member"] == "water")["on"] is False and sum(1 for x in h["subs"] if x["on"]) == 3, h["subs"])
        pg.locator(".sections .sec", has=pg.locator("h3", has_text="سلامت")).first.locator(".list.sub .li", has_text="آب").locator("button[role=switch]").click(); pg.wait_for_timeout(1200)
        # push class toggle (sensitive: allowed inside the login step-up window)
        pc = pg.locator(".sections .sec", has=pg.locator("h3", has_text="اعلان روی گوشی")).first
        check(f"[{theme}] push card lists the notification classes", pc.locator(".list.sub .li").count() >= 6, pc.locator(".list.sub .li").count())
        pg.screenshot(path=f"{OUT}/sections-{theme}-bottom.png", full_page=True)
        # ---- the Persian audit list and friendly device names
        pg.evaluate("location.hash='#/settings/account'"); pg.wait_for_timeout(2500)
        txt = pg.inner_text("#view")
        import re as _re
        raw = [w for w in ("setting_changed", "totp_check_failed", "login_ok", "stepup_ok", "AppleWebKit", "Mozilla") if w in txt] + (["owner (actor)"] if _re.search(r"\bowner\b(?!\.)", txt) else [])
        check(f"[{theme}] audit list and sessions contain no raw English event/UA strings", not raw, raw)
        check(f"[{theme}] audit shows Persian labels (تغییر تنظیم / ورود موفق)", "تغییر تنظیم" in txt and "ورود موفق" in txt)
        import re as _re2
        check(f"[{theme}] the changed setting is shown by its Persian label, not a dotted key", not _re2.search(r"\b[a-z]+\.[a-z_]+(\.[a-z_]+)?\b", txt) and "اخبار" in txt, _re2.findall(r"\b[a-z]+\.[a-z_]+\b", txt)[:3])
        check(f"[{theme}] the session shows a friendly device name", "iPhone" in txt and ("Safari" in txt or "مرورگر" in txt or "برنامه" in txt), txt[txt.find("نشست"):txt.find("نشست") + 80])
        aud = pg.locator("#view .card", has=pg.locator("h3", has_text="گزارش ممیزی")).first
        aud.scroll_into_view_if_needed(); pg.wait_for_timeout(300); pg.screenshot(path=f"{OUT}/audit-{theme}.png")
        check(f"[{theme}] no JS errors or failing API calls during the walk", not errs, errs[:3])
        ctx.close()
    b.close()
bad = [r for r in results if not r[1]]
print(f"SECTIONS: {len(results) - len(bad)} passed, {len(bad)} failed")
sys.exit(1 if bad else 0)
