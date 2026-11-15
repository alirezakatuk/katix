"""Phone performance probe (WebKit, iPhone profile, throttled by CDP-less timing only): shell bytes (wire vs decoded), requests, time to first view and to settled Today.
Env: KATIX_URL, DEMO_PW, DEMO_TOTP.  python perf.py"""
import os, time, json, pyotp
from playwright.sync_api import sync_playwright
BASE = os.environ["KATIX_URL"]
with sync_playwright() as p:
    b = p.webkit.launch()
    a = dict(p.devices["iPhone 15 Pro"]); a.update(locale="fa-IR")
    ctx = b.new_context(**a); pg = ctx.new_page()
    def run(label, url):
        reqs = []
        pg.on("response", lambda r: reqs.append(r))
        t0 = time.time(); pg.goto(url); pg.wait_for_selector("#view > *, .authcard", timeout=20000); t_first = time.time() - t0
        pg.wait_for_function("() => { const v = document.querySelector('#view'); return !v || (v.firstChild && !v.querySelector('.skeleton')); }", timeout=20000); t_set = time.time() - t0
        pg.remove_listener("response", reqs.append) if False else None
        wire = dec = 0; kinds = {}
        for r in reqs:
            try:
                body = r.body(); dec += len(body)
                cl = r.request.sizes()["responseBodySize"] or len(body)
                wire += cl
                k = r.url.split("?")[0].rsplit(".", 1)[-1] if "." in r.url.split("/")[-1] else "api"
                kinds[k] = kinds.get(k, 0) + cl
            except Exception: pass
        print(json.dumps({"scenario": label, "requests": len(reqs), "wire_kb": round(wire / 1024), "decoded_kb": round(dec / 1024), "first_view_s": round(t_first, 2), "settled_s": round(t_set, 2), "by_type_kb": {k: round(v / 1024) for k, v in sorted(kinds.items(), key=lambda x: -x[1])[:6]}}, ensure_ascii=False), flush=True)
        pg.remove_listener("response", pg.listeners("response")[0] if hasattr(pg, "listeners") else None) if False else None
    run("login page (cold)", BASE)
    pg.fill("#pw", os.environ["DEMO_PW"]); pg.click(".authcard button.btn.primary"); pg.wait_for_selector("#otp")
    pg.fill(".codein", pyotp.TOTP(os.environ["DEMO_TOTP"]).now())
    pg.wait_for_selector(".app", timeout=20000); time.sleep(2)
    run("today (warm session, cold cache reload)", BASE + "/#/today")
    pg.reload(); pg.wait_for_selector("#view > *"); 
    t0 = time.time(); pg.reload(); pg.wait_for_function("() => { const v = document.querySelector('#view'); return v && v.firstChild && !v.querySelector('.skeleton'); }"); print(json.dumps({"scenario": "today reload (http cache + SW warm)", "settled_s": round(time.time() - t0, 2)}), flush=True)
    b.close()
