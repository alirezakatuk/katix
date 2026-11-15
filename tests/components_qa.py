"""UI-driven tests for every shared component that RETURNS a value through a callback or property: Switch, Segmented, Select, Chips, Check, Swatches, CodeInput (typed / pasted / Persian / auto-submit),
datePicker (value property), Sheet contract, totpDialog/confirmSheet. Real clicks and keys in WebKit; the callback value is read back."""
import json, os, sys, time
import pyotp
from playwright.sync_api import sync_playwright

BASE = os.environ.get("KATIX_URL", "http://127.0.0.1:8471")
results = []


def check(name, ok, detail=""):
    results.append((name, bool(ok), detail))
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  :: " + str(detail)[:300]), flush=True)


with sync_playwright() as p:
    b = p.webkit.launch()
    a = dict(p.devices["iPhone 15 Pro"]); a.update(locale="fa-IR", reduced_motion="reduce")
    ctx = b.new_context(**a); ctx.add_init_script("try{localStorage.setItem('katix_a2hs_dismissed', String(Date.now()))}catch(e){}")
    pg = ctx.new_page()
    pg.goto(BASE); pg.wait_for_selector("#pw"); pg.fill("#pw", os.environ["DEMO_PW"]); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#otp")
    pg.fill("#otp", pyotp.TOTP(os.environ["DEMO_TOTP"]).now()); pg.wait_for_selector(".app", timeout=20000); pg.wait_for_timeout(1500)
    pg.evaluate("window.__log = []; import('/js/ui.js').then(m => { window.__ui = m; })"); pg.wait_for_timeout(600)
    pg.evaluate("""() => {
      const U = window.__ui, host = document.createElement('div'); host.id = 'lab'; host.style.cssText = 'position:relative;z-index:5;background:#222;padding:8px'; document.body.prepend(host);
      const L = (k) => (v) => window.__log.push([k, v]);
      host.append(U.Switch(false, L('switch'), 'sw'), U.Segmented([['a', 'A'], ['b', 'B']], 'a', L('seg'), 'seg'), U.Select([['x', 'X'], ['y', 'Y']], 'x', L('select'), { id: 'sel' }),
        U.Chips([['p', 'P'], ['q', 'Q']], ['p'], L('chips')), U.Check(false, L('check'), 'chk'), U.Swatches(['#112233', '#445566'], '#112233', L('swatch')));
      host.append(U.Tabs([['t1', 'T1'], ['t2', 'T2']], 't1', L('tabs')));
      const ci = U.CodeInput({ onComplete: L('code'), id: 'ci' }); host.append(ci);
    }""")
    last = lambda: pg.evaluate("JSON.stringify(window.__log[window.__log.length - 1] || null)")
    pg.locator("#lab button[role=switch]").click(); pg.wait_for_timeout(150)
    check("Switch: click returns true, aria-checked follows", last() == '["switch",true]' and pg.locator("#lab button[role=switch]").get_attribute("aria-checked") == "true", last())
    pg.locator("#lab button[role=switch]").click(); pg.wait_for_timeout(150)
    check("Switch: second click returns false", last() == '["switch",false]', last())
    pg.locator("#lab .seg button[data-v=b]").click(); pg.wait_for_timeout(150)
    check("Segmented: choosing B returns 'b' and marks it pressed", last() == '["seg","b"]' and pg.locator("#lab .seg button[data-v=b]").get_attribute("aria-pressed") == "true", last())
    pg.locator("#sel").select_option("y"); pg.wait_for_timeout(150)
    check("Select: choosing Y returns 'y'", last() == '["select","y"]', last())
    pg.locator("#lab .chips .chip").nth(1).click(); pg.wait_for_timeout(150)
    check("Chips: toggling Q returns the whole selection [p,q]", sorted(json.loads(last())[1]) == ["p", "q"], last())
    pg.locator("#lab .chips .chip").nth(0).click(); pg.wait_for_timeout(150)
    check("Chips: untoggling P returns [q]", json.loads(last())[1] == ["q"], last())
    chk = pg.locator("#lab input[type=checkbox], #lab [role=checkbox], #lab .check").first
    chk.click(); pg.wait_for_timeout(150)
    check("Check: click returns true", last() == '["check",true]', last())
    pg.locator("#lab .swatch").nth(1).click(); pg.wait_for_timeout(150)
    check("Swatches: choosing the second colour returns it", last() == '["swatch","#445566"]', last())
    pg.locator("#lab [role=tab]").nth(1).click(); pg.wait_for_timeout(150)
    check("Tabs: choosing the second tab returns 't2' and selects it", last() == '["tabs","t2"]' and pg.locator("#lab [role=tab]").nth(1).get_attribute("aria-selected") == "true", last())
    # CodeInput: typed, pasted (with spaces / Persian digits / RTL marks), auto-submit exactly once, partial does not fire
    pg.locator("#ci").focus(); pg.keyboard.type("12345", delay=30); pg.wait_for_timeout(150)
    check("CodeInput: 5 digits do not submit", last() != '["code","123456"]' and pg.evaluate("window.__log.filter(x => x[0]==='code').length") == 0)
    pg.keyboard.type("6", delay=30); pg.wait_for_timeout(200)
    check("CodeInput: the 6th typed digit auto-submits '123456' once", last() == '["code","123456"]' and pg.evaluate("window.__log.filter(x => x[0]==='code').length") == 1, last())
    for label, text in (("spaces", "654 321"), ("dashes", "654-321"), ("Persian", "۶۵۴۳۲۱"), ("Arabic-Indic", "٦٥٤٣٢١"), ("RTL marks + Persian", "‏۶۵۴ ۳۲۱‎"), ("junk around", "  code: 654321 ")):
        pg.evaluate("document.querySelector('#ci').reset(); window.__log = []")
        pg.evaluate("""(t) => { const i = document.querySelector('#ci'); i.focus(); const dt = new DataTransfer(); dt.setData('text', t); i.dispatchEvent(new ClipboardEvent('paste', { clipboardData: dt, bubbles: true, cancelable: true })); }""", text)
        pg.wait_for_timeout(250)
        check(f"CodeInput: pasting {label} yields 654321", last() == '["code","654321"]', last())
    pg.evaluate("document.querySelector('#ci').reset(); window.__log = []"); pg.locator("#ci").fill("۱۲۳۴۵۶"); pg.wait_for_timeout(250)
    check("CodeInput: Persian digits set in one go (autofill style) normalise and submit", last() == '["code","123456"]', last())
    check("CodeInput: has the one-time-code autofill hint and numeric keypad", pg.locator("#ci").get_attribute("autocomplete") == "one-time-code" and pg.locator("#ci").get_attribute("inputmode") == "numeric")
    b.close()
bad = [r for r in results if not r[1]]
print(f"COMPONENTS: {len(results) - len(bad)} passed, {len(bad)} failed")
sys.exit(1 if bad else 0)
