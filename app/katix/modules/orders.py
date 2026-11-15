"""Generic "orders source" watcher: polls a configurable HTTP/JSON endpoint and emits `order.new` for ids not seen before.
Works with any shop/backend that can expose recent orders as JSON. Read-only; all fields are untrusted data."""
from katix.i18n import tr
import hashlib
import json

import httpx

from ..core import netguard
from ..core import settings as ST
from . import events as EV


def _kv_get(con, k, d=None):
    r = con.execute("SELECT value FROM kv_state WHERE key=?", (k,)).fetchone()
    return json.loads(r[0]) if r else d


def _kv_set(con, k, v):
    con.execute("INSERT INTO kv_state(key,value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (k, json.dumps(v)))


async def fetch(S):
    headers = {}
    token = S.get("monitoring.orders_token")
    if token:
        headers[S.get("monitoring.orders_header") or "Authorization"] = token
    async with netguard.client(timeout=S.get("monitoring.http_timeout_s"), headers=headers, follow_redirects=False) as c:
        r = await c.get(S.get("monitoring.orders_url"))
    r.raise_for_status()
    data = r.json()
    path = S.get("monitoring.orders_json_path").strip()
    items = EV.get_path({"r": data}, "r." + path) if path else data
    if not isinstance(items, list):
        raise ValueError("orders path does not point to a list")
    return items


def flatten(item):
    return item if isinstance(item, dict) else {"value": item}


async def poll(app):
    S = ST.current()
    con = app.state.db
    if not (S.get("modules.monitoring.enabled") and S.get("monitoring.orders_enabled") and S.get("monitoring.orders_url")):
        return {"skipped": True}
    sig = hashlib.sha256((S.get("monitoring.orders_url") + S.get("monitoring.orders_id_field")).encode()).hexdigest()[:16]
    try:
        items = await fetch(S)
        _kv_set(con, "orders_errors", 0)
    except Exception as e:
        n = _kv_get(con, "orders_errors", 0) + 1
        _kv_set(con, "orders_errors", n)
        _kv_set(con, "orders_last_error", type(e).__name__)
        if n == 3:
            await app.state.notifier.notify("alert", tr("🚨 منبع سفارش‌ها در دسترس نیست (۳ بار پشت‌سرهم)."))
        return {"error": type(e).__name__}
    idf = S.get("monitoring.orders_id_field")
    seen = _kv_get(con, "orders_seen", [])
    first = _kv_get(con, "orders_sig") != sig        # new/changed source: learn existing orders silently, never flood
    ids = [str(flatten(i).get(idf)) for i in items if flatten(i).get(idf) is not None]
    new = [i for i in items if str(flatten(i).get(idf)) not in seen and flatten(i).get(idf) is not None]
    _kv_set(con, "orders_seen", (seen + ids)[-3000:] if not first else ids[-3000:])
    _kv_set(con, "orders_sig", sig)
    if first:
        return {"seeded": len(ids)}
    tpl = S.get("monitoring.orders_template")
    for it in new[:20]:  # hard cap per poll
        d = flatten(it)
        await app.state.notifier.notify("order", "🛒 " + EV.render(tpl, d), title=tr("سفارش جدید"), link="/#/today", tag=f"order-{d.get(idf)}")
        await app.state.emit("order.new", d)
    return {"new": len(new)}
