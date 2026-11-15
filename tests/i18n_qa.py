"""REQ-006 bilingual UI in WebKit: switching language (login screen, first-run setup + wizard, Settings) and rtl<->ltr layout sanity on iPhone and desktop widths.
Needs: the demo stack (KATIX_URL, DEMO_PW, DEMO_TOTP; seeded in Persian) and a throwaway FRESH stack (FRESH_URL, SETUP_TOKEN; no owner yet).
Run through ./i18n-qa.sh."""
import os, re, sys, time
import pyotp
from playwright.sync_api import sync_playwright

BASE, FRESH, TOKEN = os.environ["KATIX_URL"], os.environ["FRESH_URL"], os.environ["SETUP_TOKEN"]
PW, SECRET = os.environ["DEMO_PW"], os.environ["DEMO_TOTP"]
results = []
FADIG = re.compile(r"[۰-۹]")
head = lambda t: "\n".join(t.split("\n")[:3])      # greeting + date line: UI-generated (the rest is seeded Persian demo data, which keeps its own digits)


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  :: " + str(detail)[:300]), flush=True)


_last = [0]


def code_for(secret):
    """A TOTP code from a fresh 30 s window (the server refuses replays)."""
    while int(time.time()) // 30 <= _last[0]:
        time.sleep(1)
    _last[0] = int(time.time()) // 30
    return pyotp.TOTP(secret).now()


def dev_args(p, dev, lang, scheme="dark"):
    if dev == "desktop":
        a = dict(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    else:
        a = dict(p.devices["iPhone 15 Pro"]); a.update(viewport={"width": 393, "height": 852}, device_scale_factor=2)
    a.update(locale="fa-IR" if lang == "fa" else "en-US", color_scheme=scheme, reduced_motion="reduce")
    return a


def ctx_for(b, p, dev, lang, state=None, set_ls=True):
    a = dev_args(p, dev, lang)
    if state:
        a["storage_state"] = state
    c = b.new_context(**a)
    c.add_init_script("try{localStorage.setItem('katix_a2hs_dismissed', String(Date.now()))}catch(e){}")
    if set_ls:
        c.add_init_script("try{localStorage.setItem('katix.lang', '%s')}catch(e){}" % lang)
    return c


def html(pg):
    return pg.evaluate("() => [document.documentElement.lang, document.documentElement.dir]")


with sync_playwright() as p:
    b = p.webkit.launch()
    pump = lambda pg, s: pg.wait_for_timeout(int(s * 1000))

    # ---------- A. login screen toggle (demo stack is Persian on the server)
    c = b.new_context(**dev_args(p, "iphone", "fa")); c.add_init_script("try{localStorage.setItem('katix_a2hs_dismissed', String(Date.now()))}catch(e){}")
    pg = c.new_page(); pg.goto(BASE); pg.wait_for_selector(".authcard"); pump(pg, 0.5)
    check("login: no stored choice -> the server language (fa): lang=fa dir=rtl", html(pg) == ["fa", "rtl"], html(pg))
    check("login: Persian texts", "رمز عبور" in pg.inner_text(".authcard"), pg.inner_text(".authcard")[:80])
    pg.click(".langsw [data-lang=en]"); pg.wait_for_selector(".authcard"); pump(pg, 0.8)
    check("login: toggle to English flips lang=en dir=ltr", html(pg) == ["en", "ltr"], html(pg))
    check("login: English texts + the Persian chip is still named in Persian", "Continue" in pg.inner_text(".authcard") and "فارسی" in pg.inner_text(".langsw"), pg.inner_text(".authcard")[:120])
    check("login: the choice is remembered on this device", pg.evaluate("localStorage.getItem('katix.lang')") == "en")
    check("login: English font stack (not Vazirmatn first)", not pg.evaluate("getComputedStyle(document.body).fontFamily").lower().lstrip('"').startswith("vazirmatn"), pg.evaluate("getComputedStyle(document.body).fontFamily"))
    pg.click(".langsw [data-lang=fa]"); pg.wait_for_selector(".authcard"); pump(pg, 0.8)
    check("login: toggle back to Persian", html(pg) == ["fa", "rtl"], html(pg))
    pg.click(".langsw [data-lang=en]"); pg.wait_for_selector(".authcard"); pump(pg, 0.8)
    pg.fill("#pw", PW); pg.click(".authcard .btn.primary"); pg.wait_for_selector("#otp"); pg.fill("#otp", code_for(SECRET)); pg.wait_for_selector(".app, .tabbar", timeout=20000); pump(pg, 1.5)
    srv = pg.evaluate("fetch('/api/ui/lang').then(r => r.json())")
    check("login: a language picked on the login screen is stored on the server at sign-in", srv["language"] == "en", srv)
    check("login: the app opens in English (Today)", html(pg) == ["en", "ltr"] and "Good" in pg.inner_text("#view"), pg.inner_text("#view")[:80])
    check("English: Latin digits and Gregorian date in the greeting", not FADIG.search(head(pg.inner_text("#view"))) and re.search(r"20\d\d", head(pg.inner_text("#view"))) is not None, head(pg.inner_text("#view")))
    state = c.storage_state()

    # ---------- B. Settings -> Appearance switches the language and persists it on the server
    pg.evaluate("location.hash = '#/settings/ui'"); pg.wait_for_selector("#view .seg [data-v=fa]"); pump(pg, 0.6)
    check("settings: the language control names each language in its own script", pg.locator("#view .seg [data-v=fa]").inner_text() == "فارسی" and pg.locator("#view .seg [data-v=en]").inner_text() == "English")
    pg.locator("#view .seg [data-v=fa]").click(); pump(pg, 0.4)
    pg.locator(".savebar .btn.primary").first.click(); pg.wait_for_function("() => document.documentElement.lang === \'fa\'", timeout=15000); pump(pg, 1.5)
    check("settings: saving switches the page to Persian rtl", html(pg) == ["fa", "rtl"], html(pg))
    check("settings: the server now says fa", pg.evaluate("fetch('/api/ui/lang').then(r => r.json())")["language"] == "fa")
    cal = pg.evaluate("fetch('/api/ui/config').then(r => r.json())")
    check("calendar follows the language (auto): jalali in fa", cal["calendar"] == "jalali", cal.get("calendar"))
    pg.evaluate("location.hash = '#/settings/ui'"); pg.wait_for_selector("#view .seg [data-v=en]"); pump(pg, 0.5)
    pg.locator("#view .seg [data-v=en]").click(); pump(pg, 0.3); pg.locator(".savebar .btn.primary").first.click(); pg.wait_for_function("() => document.documentElement.lang === \'en\'", timeout=15000); pump(pg, 1.2)
    check("settings: and back to English", html(pg) == ["en", "ltr"], html(pg))
    c.close()

    # ---------- C. layout sanity, both directions, iPhone + desktop
    for lang in ("fa", "en"):
        # keep the server language equal to the language under test (the app follows the server after login)
        c0 = b.new_context(storage_state=state)
        csrf = c0.request.get(f"{BASE}/api/auth/me").json()["csrf"]
        r = c0.request.put(f"{BASE}/api/settings", data={"changes": {"ui.language": lang}}, headers={"X-CSRF": csrf})
        check(f"server language set to {lang} for the layout run", r.ok, r.status)
        c0.close()
        rtl = lang == "fa"
        for dev in ("iphone", "desktop"):
            c = ctx_for(b, p, dev, lang, state); pg = c.new_page()
            W = 393 if dev == "iphone" else 1440
            pg.goto(f"{BASE}/#/today"); pg.wait_for_selector("#view > *"); pg.wait_for_function("() => { const v = document.querySelector('#view'); return v && v.firstChild && !v.querySelector('.skeleton'); }", timeout=20000); pump(pg, 1)
            tag = f"{lang}/{dev}"
            check(f"{tag}: html lang/dir", html(pg) == ([lang, "rtl"] if rtl else [lang, "ltr"]), html(pg))
            check(f"{tag}: no horizontal overflow", pg.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth + 1"), pg.evaluate("[document.documentElement.scrollWidth, document.documentElement.clientWidth]"))
            if dev == "iphone":
                x = pg.evaluate("(() => { const r = document.querySelector('.tabbar a[data-nav=today]').getBoundingClientRect(); return r.left + r.width / 2; })()")
                check(f"{tag}: bottom nav starts at the {'right' if rtl else 'left'} edge (Today first)", (x > W / 2) == rtl, x)
                ox = pg.evaluate("(() => { const r = document.querySelector('.tabbar a.centre').getBoundingClientRect(); return r.left + r.width / 2; })()")
                check(f"{tag}: the centre 'Ask' action stays centred", abs(ox - W / 2) < 20, ox)
            else:
                sx = pg.evaluate("document.querySelector('.side').getBoundingClientRect().left")
                check(f"{tag}: sidebar on the {'right' if rtl else 'left'}", (sx > W / 2) == rtl, sx)
            flip = pg.evaluate("(() => { const i = document.querySelector('svg.ico.flip'); return i ? getComputedStyle(i).transform : 'none-found'; })()")
            if flip != "none-found":
                check(f"{tag}: directional icons are mirrored only in rtl", (flip != "none") == rtl, flip)
            ff = pg.evaluate("getComputedStyle(document.body).fontFamily").lower()
            check(f"{tag}: font stack ({'Vazirmatn' if rtl else 'Inter-like system stack'})", ff.lstrip('"').startswith('vazirmatn') if rtl else (not ff.lstrip('"').startswith('vazirmatn') and "system-ui" in ff), ff[:60])
            txt = head(pg.inner_text("#view"))
            check(f"{tag}: digits ({'Persian' if rtl else 'Latin'})", (FADIG.search(txt) is not None) if rtl else (FADIG.search(txt) is None), txt[:80])
            full = pg.inner_text("#view")
            check(f"{tag}: no raw catalog keys or 'undefined' on Today", not re.search(r"\b[a-z]+\.\d+\b|undefined|\{[a-z0-9]+\}", full), full[:200])
            # chat bubble: the user's message sits on the right in both directions
            pg.goto(f"{BASE}/#/chat/1"); pg.wait_for_selector(".msg.user .mbody"); pump(pg, 1)
            ur, av, cr = pg.evaluate("""() => { const m = document.querySelector('.msgs').getBoundingClientRect(), u = document.querySelector('.msg.user .mbody').getBoundingClientRect(),
                a = document.querySelector('.msg.assistant').firstElementChild.getBoundingClientRect(); return [m.right - u.right, a.left + a.width / 2, m.left + m.width / 2]; }""")
            check(f"{tag}: chat — the user's bubble is flush right and the assistant's avatar sits at the {'right' if rtl else 'left'}", ur < 40 and (av > cr) == rtl, [ur, av, cr])
            # date picker: Jalali in fa, Gregorian in en, week starts per language
            pg.evaluate("import('/js/jdate.js').then((m) => { const b = m.datePicker({}); b.id = 'dp'; document.body.append(b); b.click(); })"); pg.wait_for_selector(".cal .day"); pump(pg, 0.4)
            heads = pg.locator(".cal .wd").all_inner_texts(); title = pg.locator(".sheet b, .overlay b").first.inner_text() if pg.locator(".sheet b, .overlay b").count() else ""
            check(f"{tag}: date picker has 7 weekday headers", len(heads) == 7, heads)
            if rtl:
                check(f"{tag}: Jalali calendar (Persian month name + year 14xx)", re.search(r"۱۴\d\d", pg.inner_text(".overlay")) is not None, pg.inner_text(".overlay")[:100])
            else:
                check(f"{tag}: Gregorian calendar (20xx), Monday first", re.search(r"20\d\d", pg.inner_text(".overlay")) is not None and heads[0] == "M", [heads, pg.inner_text(".overlay")[:60]])
            ov = pg.evaluate("(() => { const s = document.querySelector('.overlay > *'); const r = s.getBoundingClientRect(); return [Math.round(r.left), Math.round(r.right), innerWidth]; })()")
            check(f"{tag}: the picker sheet stays inside the viewport", ov[0] >= 0 and ov[1] <= ov[2], ov)
            c.close()

    # ---------- D. first run on a fresh stack: language is the first choice, before the password
    c = b.new_context(**dev_args(p, "iphone", "en")); c.add_init_script("try{localStorage.setItem('katix_a2hs_dismissed', String(Date.now()))}catch(e){}")
    pg = c.new_page(); pg.goto(f"{FRESH}/setup#{TOKEN}"); pg.wait_for_selector("#pw"); pump(pg, 0.4)
    check("setup: a fresh install starts in English", html(pg) == ["en", "ltr"] and "Password" in pg.inner_text(".authcard"), html(pg))
    check("setup: the language switch is above the password fields", pg.evaluate("document.querySelector('.langsw').getBoundingClientRect().top < document.querySelector('#pw').getBoundingClientRect().top"))
    pg.click(".langsw [data-lang=fa]"); pg.wait_for_selector("#pw"); pump(pg, 0.8)
    check("setup: switching to Persian keeps the one-time link working (token survives the reload)", html(pg) == ["fa", "rtl"] and "رمز" in pg.inner_text(".authcard"), pg.inner_text(".authcard")[:100])
    check("setup: the token is not left in the address bar", "#" not in pg.url, pg.url)
    pw = "correct-horse-battery-staple"
    pg.fill("#pw", pw); pg.fill("#pw2", pw); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#otp")
    sec = re.search(r"secret=([A-Z2-7]+)", pg.get_attribute("a[href^='otpauth://']", "href")).group(1)
    pg.fill("#otp", code_for(sec)); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#saved"); pg.check("#saved"); pg.click(".authcard button.btn.primary")
    pg.wait_for_selector(".wizcard", timeout=20000); pump(pg, 1)
    check("setup: the language chosen before the password is the owner's language on the server", pg.evaluate("fetch('/api/ui/lang').then(r => r.json())")["language"] == "fa")
    check("wizard: first step offers the language (Persian selected)", pg.locator(".wizcard .seg [data-v=fa]").get_attribute("aria-pressed") == "true")
    pg.locator(".wizcard .seg [data-v=en]").click(); pg.wait_for_function("() => document.documentElement.lang === \'en\'", timeout=15000); pg.wait_for_selector(".wizcard"); pump(pg, 1)
    check("wizard: switching language re-renders the wizard in English ltr", html(pg) == ["en", "ltr"] and "Your name" in pg.inner_text(".wizcard"), pg.inner_text(".wizcard")[:100])
    check("wizard: and the server stored it", pg.evaluate("fetch('/api/ui/lang').then(r => r.json())")["language"] == "en")
    pg.locator(".wizcard button:has-text('Continue')").click(); pump(pg, 0.5)
    check("wizard: later steps are English too", "token" in pg.inner_text(".wizcard").lower(), pg.inner_text(".wizcard")[:100])
    c.close()
    b.close()
bad = [r for r in results if not r[1]]
print(f"I18N: {len(results) - len(bad)} passed, {len(bad)} failed")
sys.exit(1 if bad else 0)
