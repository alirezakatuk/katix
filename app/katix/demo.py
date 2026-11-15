"""Demo dataset for screenshots ONLY (`python -m katix.admin demo-seed`, requires KATIX_DEMO=1). Fictional, generic data."""
import json
import os
import random
from datetime import datetime, timedelta, timezone

from .core import db as dbm
from .core.jalali import fmt_utc, tz
from .modules import productivity as P

R = random.Random(7)
_EN = None


def D(msgid, **kw):
    """Demo texts: Persian originals; English from locales/demo_en.json when the UI language is English (so screenshots exist in both languages)."""
    global _EN
    from .i18n import lang
    if lang() == "fa":
        return msgid.format(**kw) if kw else msgid
    if _EN is None:
        _EN = json.load(open(os.path.join(os.path.dirname(__file__), "locales", "demo_en.json"), encoding="utf8"))
    s = _EN.get(msgid, msgid)
    return s.format(**kw) if kw else s


def iso(dt):
    return fmt_utc(dt)


def seed(app):
    if os.environ.get("KATIX_DEMO") != "1":
        raise SystemExit("demo-seed refuses to run without KATIX_DEMO=1")
    con, S = app.state.db, app.state.settings
    if con.execute("SELECT COUNT(*) FROM tasks").fetchone()[0] > 0:      # idempotent: a second run must not duplicate the dataset
        S.apply({"modules.manager.enabled": True}, totp_ok=True)
        return "demo data already present; nothing added"
    now = datetime.now(timezone.utc)
    local = now.astimezone(tz())
    day = lambda n, h=9, m=0: iso(datetime(local.year, local.month, local.day, h, m, tzinfo=tz()).astimezone(timezone.utc) + timedelta(days=n))
    S.apply({"owner.name": D("سارا"), "system.wizard_done": True, "monitoring.orders_enabled": True, "monitoring.orders_url": "https://shop.example.com/api/orders",
             "health.meal_kcal": 2100, "health.meal_protein_g": 110, "health.water_target": 8,
             "health.training_plan": {"saturday": D("پا و باسن"), "sunday": D("استراحت فعال"), "monday": D("سینه و سه‌سر"), "tuesday": D("دویدن ۳۰ دقیقه"), "wednesday": D("پشت و دوسر"), "thursday": D("شنا"), "friday": D("پیاده‌روی طولانی")},
             "ui.dashboard_cards": ["tasks", "systems", "business", "goals", "health", "news", "report", "brain"], "modules.manager.enabled": True}, totp_ok=True)

    # ---- goals / tasks / notes / reminders
    goals = [(D("کاهش ۵ کیلو وزن تا پایان زمستان"), D("تمرین سه‌بار در هفته و کنترل شام"), 62, 90), (D("راه‌اندازی فروشگاه دوم"), D("طراحی صفحات و انتخاب تأمین‌کننده"), 35, 150),
             (D("خواندن ۱۲ کتاب امسال"), D("ماهی یک کتاب"), 50, 140), (D("ثبت‌نام دوره زبان آلمانی"), D("مقایسه آموزشگاه‌ها"), 15, 45)]
    gid = []
    for t, d, prog, days in goals:
        g = P.add_goal(con, t, d, (local.date() + timedelta(days=days)).isoformat())
        P.update_goal(con, g["id"], progress=prog)
        gid.append(g["id"])
    tasks = [(D("پاسخ به سفارش‌های امروز"), 0, 1, gid[1]), (D("تماس با تأمین‌کننده بسته‌بندی"), 0, 1, gid[1]), (D("بررسی گزارش فروش هفته"), 0, 2, None), (D("خرید هدیه تولد مامان"), 1, 2, None),
             (D("به‌روزرسانی عکس محصولات"), 2, 2, gid[1]), (D("وقت دندان‌پزشکی بگیرم"), 3, 3, None), (D("مرور فصل ۴ کتاب"), 1, 3, gid[2]), (D("تمرین سینه"), 0, 2, gid[0]),
             (D("نوشتن پست معرفی محصول جدید"), 2, 2, gid[1]), (D("پرداخت قبض‌ها"), -1, 1, None), (D("مقایسه سه آموزشگاه زبان"), None, 3, gid[3]), (D("مرتب کردن ایمیل‌ها"), None, 3, None)]
    for t, off, pr, g in tasks:
        due = None if off is None else (local.date() + timedelta(days=off)).isoformat() + " " + R.choice(["09:00", "11:30", "14:00", "17:45"])
        P.add_task(con, t, due=due, priority=pr, goal_id=g)
    for t in (D("ارسال فاکتورهای ماه قبل"), D("نصب به‌روزرسانی اپلیکیشن"), D("رزرو بلیت سفر")):
        x = P.add_task(con, t, priority=2)
        P.update_task(con, x["id"], status="done")
    for title, body, tags, pin in ((D("ایده‌های محتوای هفته"), D("• معرفی پشت‌صحنه بسته‌بندی\n• نظر مشتری‌ها درباره ارسال سریع\n• چالش یک‌هفته‌ای نوشیدن آب"), D("محتوا,ایده"), 1),
                                   (D("جلسه با تأمین‌کننده"), D("قیمت جدید از اول ماه؛ حداقل سفارش ۲۰۰ عدد؛ ارسال رایگان بالای ۵ میلیون."), D("کسب‌وکار"), 0),
                                   (D("برنامه تمرین زمستان"), D("سه روز قدرتی، دو روز کاردیو، یک روز استراحت کامل."), D("سلامت"), 0),
                                   (D("کتاب‌های فهرست انتظار"), D("عادت‌های اتمی؛ ۱۹۸۴؛ شازده کوچولو؛ سه‌گانه فونداسیون"), D("کتاب"), 0),
                                   (D("رمز وای‌فای مهمان"), D("(در این نسخه نمایشی چیزی نیست)"), D("خانه"), 0), (D("لیست خرید خانه"), D("برنج، روغن، عسل، چای، میوه فصل"), D("خانه"), 0)):
        n = P.add_note(con, body, title, tags)
        if pin:
            P.update_note(con, n["id"], pinned=True)
    P.add_reminder(con, D("قرص ویتامین D"), (local.date()).isoformat() + " 20:30")
    P.add_reminder(con, D("تماس با مامان"), (local.date() + timedelta(days=1)).isoformat() + " 18:00")
    P.add_reminder(con, D("جلسه فروش هفتگی"), (local.date() + timedelta(days=2)).isoformat() + " 10:00", "weekly")

    # ---- monitoring: checks with history, one open alert, one resolved
    kinds = [("Katix", "http", {"url": "http://127.0.0.1:8470/api/health", "expect_status": 0, "max_ms": 0}, D("HTTP 200 در ۳۸ms"), 38),
             (D("سایت فروشگاه"), "http", {"url": "https://shop.example.com", "expect_status": 0, "max_ms": 0}, D("HTTP 200 در ۲۴۰ms"), 240),
             (D("کانتینرها"), "containers_all", {"ignore": []}, D("همه سالم"), None), (D("دیسک"), "disk", {"max_used_pct": 85}, D("بیشترین مصرف دیسک 45%"), None),
             (D("حافظه"), "memory", {"min_available_mb": 200}, D("1900MB آزاد"), None), (D("بار سیستم"), "load", {"max_load1": 4}, D("بار 0.42"), None),
             (D("گواهی TLS"), "tls_expiry", {"host": "shop.example.com", "port": 443, "warn_days": 14}, D("52 روز تا انقضا"), None)]
    for name, kind, params, detail, ms in kinds:
        cid = con.execute("INSERT INTO checks(name,kind,params,interval_s,failures_before_alert,state,last_run,last_detail,created_at) VALUES (?,?,?,?,?,?,?,?,?)",
                          (name, kind, json.dumps(params), 60, 2, "ok", iso(now - timedelta(seconds=20)), detail, iso(now - timedelta(days=30)))).lastrowid
        for i in range(96):
            ts = now - timedelta(minutes=15 * (95 - i))
            ok = 0 if (name == D("سایت فروشگاه") and 60 <= i <= 63) else 1
            con.execute("INSERT INTO check_results(check_id,ts,ok,detail,ms) VALUES (?,?,?,?,?)", (cid, iso(ts), ok, "HTTP 500" if not ok else detail, (ms or 0) + R.randint(-10, 40) if ms else None))
        if name == D("سایت فروشگاه"):
            con.execute("INSERT INTO alerts(check_id,opened_at,resolved_at,last_notified_at,notify_count,summary) VALUES (?,?,?,?,1,?)",
                        (cid, iso(now - timedelta(hours=6)), iso(now - timedelta(hours=5, minutes=10)), iso(now - timedelta(hours=6)), "HTTP 500"))
    cid = con.execute("INSERT INTO checks(name,kind,params,interval_s,failures_before_alert,state,consecutive_fail,last_run,last_detail,created_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                      (D("درگاه پرداخت"), "http", json.dumps({"url": "https://pay.example.com/ping", "expect_status": 0, "max_ms": 800}), 60, 2, "fail", 4, iso(now - timedelta(seconds=30)), D("کند: ۱۴۲۰ms > ۸۰۰ms"), iso(now - timedelta(days=30)))).lastrowid
    for i in range(96):
        con.execute("INSERT INTO check_results(check_id,ts,ok,detail,ms) VALUES (?,?,?,?,?)", (cid, iso(now - timedelta(minutes=15 * (95 - i))), 0 if i > 91 else 1, "ok", 300 + R.randint(0, 200) if i <= 91 else 1400 + R.randint(0, 100)))
    con.execute("INSERT INTO alerts(check_id,opened_at,last_notified_at,notify_count,summary) VALUES (?,?,?,2,?)", (cid, iso(now - timedelta(minutes=45)), iso(now - timedelta(minutes=15)), D("کند: ۱۴۲۰ms > ۸۰۰ms")))

    # ---- orders (events) over 7 days
    names = [D("مریم"), D("رضا"), D("نیلوفر"), D("امیر"), D("الهام"), D("حسین"), D("زهرا"), D("کامران")]
    oid = 5200
    for d in range(7):
        for _ in range(R.randint(2, 6) if d else 5):
            oid += 1
            ts = datetime(local.year, local.month, local.day, R.randint(8, 21), R.randint(0, 59), tzinfo=tz()).astimezone(timezone.utc) - timedelta(days=d)
            if d == 0 and ts > now:
                ts = now - timedelta(minutes=R.randint(5, 300))
            con.execute("INSERT INTO events(ts,type,data) VALUES (?,?,?)", (iso(ts), "order.new", json.dumps({"id": oid, "total": f"{R.randint(8, 95) * 100000:,}", "customer": R.choice(names), "city": R.choice([D("تهران"), D("اصفهان"), D("شیراز"), D("مشهد"), D("تبریز")])}, ensure_ascii=False)))

    # ---- news
    srcs = [("@economy_news", "telegram", D("اقتصاد"), 1), ("https://news.example.com/rss", "rss", D("فناوری"), 2), ("@health_tips", "telegram", D("سلامت"), 3), ("https://shop-blog.example.com/feed", "rss", D("بازار"), 2)]
    sid = []
    for u, k, cat, pr in srcs:
        sid.append(con.execute("INSERT INTO news_sources(kind,url,title,category,priority,last_fetch,created_at) VALUES (?,?,?,?,?,?,?)",
                               (k, "https://t.me/s/" + u[1:] if k == "telegram" else u, u, cat, pr, iso(now - timedelta(minutes=12)), iso(now - timedelta(days=20)))).lastrowid)
    heads = [D("نرخ ارز در بازار آزاد با ثبات نسبی همراه شد"), D("ارسال بسته‌های پستی در آستانه زمستان ۲۰٪ کندتر می‌شود"), D("پژوهش تازه: خواب منظم از تمرین هم مهم‌تر است"),
             D("راهنمای انتخاب درگاه پرداخت برای فروشگاه‌های کوچک"), D("به‌روزرسانی امنیتی مهم برای مرورگرها منتشر شد"), D("چطور سه روز در هفته ورزش را به عادت تبدیل کنیم"),
             D("افزایش تقاضای خرید اینترنتی در پایان هفته"), D("ابزارهای هوش مصنوعی برای پاسخ‌گویی به مشتری")]
    for i, h in enumerate(heads):
        con.execute("INSERT INTO news_items(source_id,guid,url,title,body,fetched_at) VALUES (?,?,?,?,?,?)", (sid[i % 4], f"g{i}", f"https://news.example.com/{i}", h, h + D(" — خلاصه کوتاه خبر."), iso(now - timedelta(hours=i))))
    con.execute("INSERT INTO news_digests(period_key,body,item_count,created_at) VALUES (?,?,?,?)", (local.date().isoformat(),
        D("اقتصاد: نرخ ارز با ثبات نسبی همراه بود و تغییر محسوسی در بازار دیده نشد.\nلجستیک: ارسال بسته‌های پستی در آستانه زمستان کندتر می‌شود؛ سفارش‌های مهم را زودتر ارسال کنید.\nسلامت: پژوهش تازه نشان می‌دهد خواب منظم اثر بیشتری از تمرین دارد.\nفناوری: به‌روزرسانی امنیتی مرورگرها منتشر شد؛ به‌روزرسانی را فراموش نکنید.\nبازار: تقاضای خرید اینترنتی در پایان هفته بالاتر است."), 8, iso(now - timedelta(hours=1))))

    # ---- health (14 days)
    for d in range(14):
        dk = (local.date() - timedelta(days=d)).isoformat()
        for _ in range(R.randint(4, 8)):
            con.execute("INSERT INTO health_logs(day,kind,value,created_at) VALUES (?,?,?,?)", (dk, "water", json.dumps({"glasses": 1}), iso(now)))
        con.execute("INSERT INTO health_logs(day,kind,value,created_at) VALUES (?,?,?,?)", (dk, "sleep", json.dumps({"hours": round(R.uniform(5.5, 8.2), 1)}), iso(now)))
        if d % 2 == 0 or d == 1:
            con.execute("INSERT INTO health_logs(day,kind,value,created_at) VALUES (?,?,?,?)", (dk, "workout", json.dumps({"name": R.choice([D("دویدن"), D("سینه و سه‌سر"), D("شنا"), D("پا و باسن")]), "minutes": R.choice([30, 45, 50, 60])}), iso(now)))
        for meal, kcal in ((D("املت و نان سنگک"), 420), (D("مرغ و برنج"), 640), (D("ماست و میوه"), 260)):
            con.execute("INSERT INTO health_logs(day,kind,value,created_at) VALUES (?,?,?,?)", (dk, "meal", json.dumps({"name": meal, "kcal": kcal + R.randint(-40, 60), "protein": R.randint(12, 45)}), iso(now)))
        if d % 3 == 0:
            con.execute("INSERT INTO health_logs(day,kind,value,created_at) VALUES (?,?,?,?)", (dk, "weight", json.dumps({"value": round(78.5 - (14 - d) * 0.05, 1)}), iso(now)))
        con.execute("INSERT INTO health_logs(day,kind,value,created_at) VALUES (?,?,?,?)", (dk, "mood", json.dumps({"score": R.randint(3, 5)}), iso(now)))

    # ---- reports
    reps = [("morning", local.date().isoformat(), D("صبح بخیر سارا ☀️\nامروز سه کار مهم داری: پاسخ به سفارش‌ها، تماس با تأمین‌کننده بسته‌بندی و تمرین سینه.\nیک کار از دیروز عقب مانده: پرداخت قبض‌ها.\nدر پایش، «درگاه پرداخت» کندتر از معمول است؛ ارزش دارد نگاهی بیندازی.\nپیشنهاد: اول کارهای سنگین، سفارش‌ها بعد از ناهار.")),
            ("night", (local.date() - timedelta(days=1)).isoformat(), D("مرور دیشب 🌙\nانجام شد: ارسال فاکتورها، نصب به‌روزرسانی، یک جلسه تمرین.\nمانده: پرداخت قبض‌ها و پست محصول جدید.\nآب: ۷ از ۸ لیوان؛ خواب: ۶٫۵ ساعت.\nامشب زودتر بخواب تا فردا انرژی داشته باشی.")),
            ("weekly", (local.date() - timedelta(days=5)).isoformat(), D("خلاصه هفته 📈\nسفارش‌ها: ۲۸ سفارش (۱۲٪ بیشتر از هفته قبل).\nتمرین: چهار جلسه، مجموع ۱۸۰ دقیقه.\nاهداف: «کاهش وزن» به ۶۲٪ رسید.\nپیشنهاد هفته بعد: زمان‌بندی دو پست محتوا و بازبینی قیمت‌ها."))]
    for k, pk, body in reps:
        con.execute("INSERT INTO reports(kind,period_key,body,source,created_at,delivered) VALUES (?,?,?,?,?,1)", (k, pk, body, "model", iso(now - timedelta(hours=3))))

    # ---- automations + log
    autos = [(D("سفارش بزرگ"), "order.new", "data.total", ">=", "5000000", "notify", {"text": D("سفارش بزرگ {{data.id}} از {{data.customer}}")}),
             (D("هشدار ← وظیفه"), "alert.opened", None, None, None, "create_task", {"title": D("بررسی هشدار {{data.check}}")}),
             (D("دیسک پر ← پیشنهاد پاک‌سازی"), "alert.opened", "data.kind", "=", "disk", "propose_action", {"action": "restart_own_container", "params": {"container": "katix-app-1"}, "reason": D("نمونه")})]
    for i, (n, ev, cf, co, cv, act, ap) in enumerate(autos):
        aid = con.execute("INSERT INTO automations(name,event_type,cond_field,cond_op,cond_value,action,action_params,created_at) VALUES (?,?,?,?,?,?,?,?)", (n, ev, cf, co, cv, act, json.dumps(ap, ensure_ascii=False), iso(now))).lastrowid
        con.execute("INSERT INTO automation_log(ts,automation_id,outcome,detail) VALUES (?,?,?,?)", (iso(now - timedelta(hours=2 + i)), aid, "done", D("notify: سفارش بزرگ 5204 از مریم")))

    # ---- content
    tg = con.execute("INSERT INTO content_channels(kind,handle,title,mine) VALUES ('telegram','@my_shop_channel',?,1)", (D("کانال فروشگاه"),)).lastrowid
    ig = con.execute("INSERT INTO content_channels(kind,handle,title,mine) VALUES ('instagram','my.shop',?,1)", (D("اینستاگرام"),)).lastrowid
    drafts = [(tg, "draft", D("معرفی عسل کوهستان: برداشت امسال از دامنه‌های سبلان، بدون هیچ افزودنی. سفارش تا پنجشنبه با ارسال رایگان 🍯"), None), (ig, "draft", D("پشت‌صحنه بسته‌بندی سفارش‌ها 📦 هر بسته با دست آماده می‌شود. #فروشگاه #بسته_بندی"), None),
              (tg, "approved", D("یادآوری: تخفیف آخر هفته تا جمعه شب ادامه دارد."), day(1, 12)), (tg, "published", D("سلام زمستان! مجموعه‌ی جدید چای‌های دمنوش رسید ☕"), None), (ig, "failed", D("پست آزمایشی اینستاگرام"), None),
              (tg, "draft", D("نظر مشتری‌ها: «ارسال سریع و بسته‌بندی عالی»"), None)]
    for ch, st, body, sch in drafts:
        con.execute("INSERT INTO content_drafts(channel_id,body,status,scheduled_for,approved_at,approved_hash,published_at,error,created_at,updated_at) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (ch, body, st, sch, iso(now) if st in ("approved", "published") else None, "x" if st == "approved" else None, iso(now - timedelta(days=1)) if st == "published" else None,
                     D("انتشار در اینستاگرام هنوز پیاده‌سازی نشده") if st == "failed" else None, iso(now - timedelta(days=1)), iso(now)))

    # ---- approvals mirror
    for aid, act, params, risk, status, prev, reason in (
            ("a1b2c3d4", "docker_restart", {"container": "shop-app-1"}, "risky", "pending", "docker restart shop-app-1", D("مصرف حافظه بالا و پاسخ‌های کند")),
            ("e5f6a7b8", "restart_own_container", {"container": "katix-app-1"}, "low", "executed", "docker restart katix-app-1", D("اعمال تنظیمات")),
            ("c9d0e1f2", "docker_stop", {"container": "bot-1"}, "risky", "denied", "docker stop bot-1", D("آزمایش"))):
        con.execute("INSERT INTO approvals(id,action,params,risk,status,hash,preview,reason,requested_by,created_at,expires_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                    (aid, act, json.dumps(params), risk, status, "h", prev, reason, "brain" if status == "pending" else "owner", iso(now - timedelta(minutes=20)), iso(now + timedelta(minutes=10))))

    # ---- chat
    c1 = con.execute("INSERT INTO conversations(title,channel,created_at,updated_at) VALUES (?,?,?,?)", (D("برنامه امروز و سفارش‌ها"), "web", iso(now - timedelta(hours=2)), iso(now - timedelta(minutes=5)))).lastrowid
    con.execute("INSERT INTO conversations(title,channel,created_at,updated_at) VALUES (?,?,?,?)", (D("ایده پست برای کانال"), "web", iso(now - timedelta(days=1)), iso(now - timedelta(days=1))))
    con.execute("INSERT INTO conversations(title,channel,created_at,updated_at) VALUES (?,?,?,?)", (D("تلگرام"), "telegram", iso(now - timedelta(days=2)), iso(now - timedelta(days=2))))
    msgs = [("user", D("امروز چی مهمه؟ یه وضعیت سرورها هم بده"), None),
            ("assistant", D("سلام سارا! امروز سه کار مهم داری:\n\n- **پاسخ به سفارش‌ها** (۱۱:۳۰)\n- تماس با تأمین‌کننده بسته‌بندی\n- تمرین سینه\n\nوضعیت سرورها خوب است؛ فقط «درگاه پرداخت» کندتر از معمول پاسخ می‌دهد."),
             [{"tool": "list_tasks", "kind": "task", "text": D("فهرست وظایف را دید")}, {"tool": "server_status", "kind": "server", "text": D("وضعیت سرورها را بررسی کرد")}]),
            ("user", D("یادآوری کن ساعت ۸ شب قرص ویتامین بخورم و فروشگاه رو ری‌استارت کن چون کنده"), None),
            ("assistant", D("یادآور ساعت ۲۰:۳۰ تنظیم شد. برای ری‌استارت `shop-app-1` باید خودت تأیید کنی؛ دستور دقیق را پایین گذاشتم."),
             [{"tool": "add_reminder", "kind": "bell", "text": D("یادآور «قرص ویتامین D» تنظیم شد")}, {"tool": "propose_action", "kind": "shield", "text": D("کار «docker_restart» را برای تأیید شما پیشنهاد داد"), "approval_id": "a1b2c3d4"}])]
    for i, (role, text, tools) in enumerate(msgs):
        con.execute("INSERT INTO messages(conv_id,role,content,created_at,tools) VALUES (?,?,?,?,?)", (c1, role, text, iso(now - timedelta(minutes=30 - i * 5)), json.dumps(tools, ensure_ascii=False) if tools else None))

    # ---- misc
    for t in (D("صبح‌ها قهوه بدون شکر می‌خورم"), D("فروشگاه اصلی ما عسل و دمنوش می‌فروشد"), D("ورزش را عصرها ترجیح می‌دهم"), D("برای کارهای مالی همیشه خلاصه کوتاه بده")):
        con.execute("INSERT INTO memories(text,source,created_at) VALUES (?,?,?)", (t, "owner" if D("فروشگاه") not in t else "katix", iso(now)))
    for i in range(60):
        con.execute("INSERT INTO brain_calls(ts,purpose,ok,tokens_in,tokens_out,duration_ms) VALUES (?,?,1,300,200,2500)", (iso(now - timedelta(hours=R.randint(0, 24 * 7))), R.choice(["chat", "chat", "report:morning", "telegram"])))
    for kind, text, read in (("alert", D("🚨 مشکل: درگاه پرداخت — کند: ۱۴۲۰ms"), 0), ("order", D("🛒 سفارش جدید 5206 — ۳٬۲۰۰٬۰۰۰ — مریم"), 0), ("approval", D("🔐 درخواست تأیید: راه‌اندازی مجدد shop-app-1"), 0),
                             ("report", D("📰 چکیده خبر امروز آماده است"), 1), ("reminder", D("⏰ یادآوری: قرص ویتامین D"), 1), ("info", D("✅ منتشر شد در @my_shop_channel"), 1)):
        con.execute("INSERT INTO notifications(ts,kind,text,read) VALUES (?,?,?,?)", (iso(now - timedelta(minutes=R.randint(5, 600))), kind, text, read))
    dbm.audit(con, "owner", "login_ok", {"ip": "203.0.113.5"})
    return "demo data seeded"
