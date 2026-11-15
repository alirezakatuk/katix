"""Monitoring engine. Checks are ordinary code on a timer: NO model calls anywhere in this module.
Alert lifecycle: open after N consecutive failures, repeat at a backoff, resolve with a recovery notice."""
from katix.i18n import tr
import asyncio
import ipaddress
import json
import re
import socket
import ssl
import time
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import httpx

from ..core import netguard
from ..core import settings as ST
from ..core.db import utcnow
from ..core.jalali import fmt_utc, parse_utc
from ..integrations.executor import ExecError

NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
KINDS = {
    "http": "وب‌سایت/HTTP", "tls_expiry": "انقضای گواهی TLS", "tcp": "پورت TCP", "container": "کانتینر",
    "containers_all": "همه کانتینرها", "disk": "دیسک", "memory": "حافظه", "load": "بار سیستم", "exec_read": "دستور فقط‌خواندنی",
}


class BadCheck(ValueError):
    pass


def _int(v, lo, hi, name):
    if isinstance(v, bool) or not isinstance(v, int) or not lo <= v <= hi:
        raise BadCheck(f"{name} must be {lo}..{hi}")
    return v


def _url(v):
    p = urlparse(str(v))
    if p.scheme not in ("http", "https") or not p.hostname:
        raise BadCheck("url must be http(s)")
    try:
        ip = ipaddress.ip_address(p.hostname)
    except ValueError:
        ip = None  # a hostname, not an IP literal
    if ip is not None and ip.is_link_local:
        raise BadCheck("link-local addresses are not allowed")
    return str(v)


def clean_params(kind, p):
    p = p or {}
    if kind == "http":
        return {"url": _url(p.get("url")), "expect_status": _int(p.get("expect_status", 0), 0, 599, "expect_status"),
                "max_ms": _int(p.get("max_ms", 0), 0, 60000, "max_ms")}
    if kind == "tls_expiry":
        if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", str(p.get("host", ""))):
            raise BadCheck("bad host")
        return {"host": p["host"], "port": _int(p.get("port", 443), 1, 65535, "port"), "warn_days": _int(p.get("warn_days", 14), 1, 365, "warn_days")}
    if kind == "tcp":
        if not re.fullmatch(r"[A-Za-z0-9.-]{1,253}", str(p.get("host", ""))):
            raise BadCheck("bad host")
        return {"host": p["host"], "port": _int(p.get("port"), 1, 65535, "port")}
    if kind == "container":
        if not NAME.match(str(p.get("name", ""))):
            raise BadCheck("bad container name")
        return {"name": p["name"]}
    if kind == "containers_all":
        ign = p.get("ignore", [])
        if not isinstance(ign, list) or not all(isinstance(x, str) and NAME.match(x) for x in ign):
            raise BadCheck("bad ignore list")
        return {"ignore": ign}
    if kind == "disk":
        return {"max_used_pct": _int(p.get("max_used_pct", 85), 1, 100, "max_used_pct")}
    if kind == "memory":
        return {"min_available_mb": _int(p.get("min_available_mb", 200), 1, 1_000_000, "min_available_mb")}
    if kind == "load":
        return {"max_load1": _int(p.get("max_load1", 4), 1, 1000, "max_load1")}
    if kind == "exec_read":
        a = str(p.get("action", ""))
        if not re.fullmatch(r"[a-z_]{1,40}", a):
            raise BadCheck("bad action")
        prm = p.get("params", {})
        if not isinstance(prm, dict):
            raise BadCheck("bad params")
        exp = str(p.get("expect", ""))[:200]
        if exp:
            try:
                re.compile(exp)
            except re.error:
                raise BadCheck("bad expect regex")
        return {"action": a, "params": prm, "expect": exp}
    raise BadCheck("unknown kind")


# ------------------------------------------------------------------ running one check -> (ok|None, detail)
async def _executor_read(app, action, params=None):
    ex = app.state.executor
    if ex is None:
        raise ExecError("unavailable")
    return await asyncio.to_thread(lambda: ex.call("run_read", action=action, params=params or {}))


async def run_check(app, kind, p):
    S = ST.current()
    try:
        if kind == "http":
            t0 = time.monotonic()
            async with netguard.client(timeout=S.get("monitoring.http_timeout_s"), follow_redirects=True) as c:
                r = await c.get(p["url"])
            ms = int((time.monotonic() - t0) * 1000)
            good = (r.status_code == p["expect_status"]) if p["expect_status"] else (200 <= r.status_code < 400)
            if good and p["max_ms"] and ms > p["max_ms"]:
                return False, tr("کند: {ms}ms > {max_ms}ms", ms=ms, max_ms=p['max_ms']), ms
            return good, tr("HTTP {status_code} در {ms}ms", status_code=r.status_code, ms=ms), ms
        if kind == "tls_expiry":
            def _cert():
                ctx = ssl.create_default_context()
                with socket.create_connection((p["host"], p["port"]), timeout=8) as s, ctx.wrap_socket(s, server_hostname=p["host"]) as t:
                    return ssl.cert_time_to_seconds(t.getpeercert()["notAfter"])
            exp = await asyncio.to_thread(_cert)
            days = int((exp - time.time()) // 86400)
            return days >= p["warn_days"], tr("{days} روز تا انقضا", days=days), None
        if kind == "tcp":
            def _tcp():
                with socket.create_connection((p["host"], p["port"]), timeout=8):
                    return True
            await asyncio.to_thread(_tcp)
            return True, tr("اتصال برقرار"), None
        if kind == "container":
            r = await _executor_read(app, "docker_health", {"container": p["name"]})
            out = r["output"].strip()
            good = r["ok"] and out.startswith("running") and "unhealthy" not in out and "starting" not in out
            return good, out or tr("نامشخص"), None
        if kind == "containers_all":
            r = await _executor_read(app, "docker_ps")
            bad = []
            for ln in r["output"].splitlines():
                parts = ln.split("\t")
                if len(parts) >= 2 and parts[0] not in p["ignore"] and (not parts[1].startswith("Up") or "unhealthy" in parts[1]):
                    bad.append(f"{parts[0]} ({parts[1][:25]})")
            return not bad, (tr("مشکل: ") + tr("؛ ").join(bad[:6])) if bad else tr("همه سالم"), None
        if kind == "disk":
            r = await _executor_read(app, "disk_usage")
            worst = 0
            for ln in r["output"].splitlines()[1:]:
                m = re.search(r"(\d+)%\s+(/\S*)$", ln)
                if m and (m.group(2) == "/" or m.group(2).startswith("/home") or m.group(2).startswith("/var")):
                    worst = max(worst, int(m.group(1)))
            return worst <= p["max_used_pct"], tr("بیشترین مصرف دیسک {worst}%", worst=worst), None
        if kind == "memory":
            r = await _executor_read(app, "mem_usage")
            m = re.search(r"Mem:\s+\d+\s+\d+\s+\d+\s+\d+\s+\d+\s+(\d+)", r["output"])
            avail = int(m.group(1)) if m else 0
            return avail >= p["min_available_mb"], tr("{avail}MB آزاد", avail=avail), None
        if kind == "load":
            r = await _executor_read(app, "load_average")
            l1 = float(r["output"].split()[0])
            return l1 <= p["max_load1"], tr("بار {l1}", l1=l1), None
        if kind == "exec_read":
            r = await _executor_read(app, p["action"], p["params"])
            good = r["ok"] and (not p["expect"] or re.search(p["expect"], r["output"]) is not None)
            return good, r["output"].strip()[:200], None
    except ExecError as e:
        return (None, tr("اجراکننده در دسترس نیست"), None) if e.code == "unavailable" else (False, tr("خطای اجراکننده: {code}", code=e.code), None)
    except Exception as e:
        return False, tr("خطا: {err}", err=type(e).__name__), None
    return None, tr("نوع نامعلوم"), None


# ------------------------------------------------------------------ state machine
def in_maintenance(con, check, now):
    n = fmt_utc(now)
    if check["silence_until"] and check["silence_until"] > n:
        return True
    return con.execute("SELECT 1 FROM maintenance_windows WHERE starts_at<=? AND ends_at>?", (n, n)).fetchone() is not None


async def process(app, check, ok, detail, ms=None, now=None):
    """Record one result and run the alert lifecycle. `ok=None` (unknown) never counts as a failure."""
    con = app.state.db
    S = ST.current()
    now = now or datetime.now(timezone.utc)
    ts = fmt_utc(now)
    suppressed = in_maintenance(con, check, now)
    con.execute("INSERT INTO check_results(check_id,ts,ok,detail,ms) VALUES (?,?,?,?,?)",
                (check["id"], ts, None if (ok is None or suppressed) else int(bool(ok)), detail, ms))
    if ok is None or suppressed:
        con.execute("UPDATE checks SET last_run=?, last_detail=?, state=CASE WHEN ?=1 THEN state ELSE 'unknown' END WHERE id=?",
                    (ts, detail + (tr(" (نگهداری)") if suppressed else ""), int(suppressed), check["id"]))
        return
    fails = 0 if ok else check["consecutive_fail"] + 1
    con.execute("UPDATE checks SET last_run=?, last_detail=?, state=?, consecutive_fail=? WHERE id=?",
                (ts, detail, "ok" if ok else "fail", fails, check["id"]))
    alert = con.execute("SELECT * FROM alerts WHERE check_id=? AND resolved_at IS NULL", (check["id"],)).fetchone()
    if ok:
        if alert:
            con.execute("UPDATE alerts SET resolved_at=? WHERE id=?", (ts, alert["id"]))
            await _alert(app,  tr("✅ بازیابی شد: {name} — {detail}", name=check['name'], detail=detail), title=tr("بازیابی شد"), link="/#/monitor", tag=f"alert-{check['id']}")
            await app.state.emit("alert.resolved", {"check": check["name"], "kind": check["kind"], "detail": detail, "alert_id": alert["id"]})
        return
    if fails >= check["failures_before_alert"]:
        if not alert:
            aid = con.execute("INSERT INTO alerts(check_id,opened_at,last_notified_at,notify_count,summary) VALUES (?,?,?,1,?)",
                              (check["id"], ts, ts, detail)).lastrowid
            await _alert(app,  tr("🚨 مشکل: {name} — {detail}", name=check['name'], detail=detail), title=tr("مشکل: {name}", name=check['name']), link=f"/#/act/alert/{aid}", tag=f"alert-{check['id']}",
                                            actions=[("open", tr("باز کن"), "/#/monitor")])
            await app.state.emit("alert.opened", {"check": check["name"], "kind": check["kind"], "detail": detail, "alert_id": aid})
        else:
            last = parse_utc(alert["last_notified_at"])
            # backoff: repeat interval doubles each time (capped), so a long outage does not spam
            gap = timedelta(minutes=S.get("monitoring.alert_repeat_min") * min(2 ** (alert["notify_count"] - 1), 8))
            if now - last >= gap and alert["notify_count"] < S.get("monitoring.alert_max_repeats") + 1:
                con.execute("UPDATE alerts SET last_notified_at=?, notify_count=notify_count+1, summary=? WHERE id=?", (ts, detail, alert["id"]))
                await _alert(app,  tr("⏳ هنوز برطرف نشده: {name} — {detail}", name=check['name'], detail=detail), title=tr("هنوز برطرف نشده: {name}", name=check['name']), link=f"/#/act/alert/{alert['id']}", tag=f"alert-{check['id']}")


def due_checks(con, now):
    out = []
    for c in con.execute("SELECT * FROM checks WHERE enabled=1"):
        if c["last_run"] is None or parse_utc(c["last_run"]) + timedelta(seconds=c["interval_s"]) <= now:
            out.append(c)
    return out


async def _alert(app, *a, **k):
    if ST.current().get("monitoring.alerts_enabled"):          # alerts switched off: checks still record results, nobody is notified
        return await app.state.notifier.notify("alert", *a, **k)


async def run_due(app, now=None):
    S = ST.current()
    if not S.get("modules.monitoring.enabled") or not S.get("monitoring.checks_enabled"):
        return 0
    now = now or datetime.now(timezone.utc)
    n = 0
    for c in due_checks(app.state.db, now):
        ok, detail, ms = await run_check(app, c["kind"], json.loads(c["params"]))
        await process(app, c, ok, detail, ms, now)
        n += 1
    return n


def cleanup(con, days):
    cut = fmt_utc(datetime.now(timezone.utc) - timedelta(days=days))
    con.execute("DELETE FROM check_results WHERE ts<?", (cut,))
    con.execute("DELETE FROM events WHERE ts<?", (cut,))


SUGGESTED = [
    ("Katix", "http", {"url": "http://127.0.0.1:8470/api/health"}, 60, 2),
    ("کانتینرها", "containers_all", {"ignore": []}, 60, 2),
    ("دیسک", "disk", {"max_used_pct": 85}, 300, 1),
    ("حافظه", "memory", {"min_available_mb": 200}, 120, 3),
    ("بار سیستم", "load", {"max_load1": 4}, 120, 3),
]


def add_check(con, name, kind, params, interval_s=60, failures=2, enabled=True):
    name = (name or "").strip()
    if not name or len(name) > 100:
        raise BadCheck("name required")
    if kind not in KINDS:
        raise BadCheck("unknown kind")
    p = clean_params(kind, params)
    interval_s = _int(interval_s, 15, 86400, "interval_s")
    failures = _int(failures, 1, 20, "failures_before_alert")
    return con.execute("INSERT INTO checks(name,kind,params,interval_s,failures_before_alert,enabled,created_at) VALUES (?,?,?,?,?,?,?)",
                       (name, kind, json.dumps(p, ensure_ascii=False), interval_s, failures, int(enabled), utcnow())).lastrowid
