"""The single source of truth for every tunable (REQ-001). UI, API, brain tools, docs and the "no unregistered knob"
test are all generated from SETTINGS. Add a knob here first; code reads it only via Settings.get(key)."""
import re

from katix.i18n import tr
from dataclasses import dataclass, field
from typing import Any

NORMAL, SENSITIVE, CRITICAL = "normal", "sensitive", "critical"

GROUPS = [  # (id, Persian title, order)
    ("owner", "مالک و زبان"), ("brain", "شخصیت و مغز"), ("modules", "ماژول‌ها"), ("reports", "گزارش‌ها"),
    ("notify", "اعلان‌ها"), ("telegram", "تلگرام"), ("monitoring", "پایش"), ("servers", "سرورها"), ("news", "اخبار"),
    ("content", "محتوا"), ("health", "سلامت"), ("voice", "صدا"), ("ui", "ظاهر"), ("security", "امنیت و حساب"),
    ("data", "داده و پشتیبان"), ("system", "سیستم"),
]
MODULES = [("tasks", "وظایف"), ("notes", "یادداشت‌ها"), ("goals", "اهداف"), ("reminders", "یادآورها"), ("reports", "گزارش‌ها"),
           ("monitoring", "پایش"), ("servers", "سرورها"), ("news", "اخبار"), ("content", "محتوا"), ("health", "سلامت"),
           ("voice", "صدا"), ("telegram", "تلگرام"), ("automations", "خودکارسازی"), ("manager", "مدیر (عامل پروژه)")]
NOTIFY_KINDS = [("reminder", "یادآور"), ("report", "گزارش"), ("alert", "هشدار"), ("approval", "درخواست تأیید"), ("order", "سفارش جدید"), ("info", "اطلاع")]
NOTIFY_CHANNELS = ["web", "push", "telegram"]
SEVERITY = {"reminder": "normal", "report": "normal", "info": "normal", "approval": "high", "order": "high", "alert": "critical"}
REPORT_SECTIONS = [("tasks", "وظایف"), ("reminders", "یادآورها"), ("goals", "اهداف"), ("stats", "آمار"), ("monitoring", "پایش"), ("orders", "سفارش‌ها"), ("news", "اخبار"), ("health", "سلامت")]
DASH_CARDS = ["tasks", "systems", "business", "goals", "health", "news", "report", "brain"]
VIEWS = ["today", "chat", "tasks", "notes", "goals", "health", "monitor", "servers", "news", "content", "reports", "automations", "settings"]
ACTION_NAMES = ["docker_ps", "docker_stats", "docker_health", "docker_logs", "disk_usage", "mem_usage", "load_average", "uptime", "systemd_status",
                "journal_tail", "cert_expiry", "restart_own_container", "docker_restart", "docker_stop", "docker_start", "systemd_restart", "deploy"]
TOOLS = ["today", "list_tasks", "add_task", "update_task", "add_note", "search_notes", "list_goals", "add_goal", "update_goal",
         "add_reminder", "list_reminders", "remember", "forget", "get_setting", "propose_setting_change", "server_status", "propose_action", "summarize_logs", "news_digest", "draft_content", "log_health", "health_today"]


@dataclass
class S:
    key: str
    type: str                      # str|text|int|bool|enum|time|multi|json|secret|matrix
    default: Any
    group: str
    label: str
    help: str = ""
    sens: str = NORMAL
    choices: list = field(default_factory=list)
    min: int | None = None
    max: int | None = None
    pattern: str | None = None
    env: str | None = None         # bootstrap source (env var); DB wins
    live: str = ""                 # hint shown in UI when a restart is needed ("restart")
    wizard: int = 0                # >0: shown in first-run wizard at that step order
    store: str = "db"              # db | executor (security-critical, enforced by the executor; phase 6)
    args: dict = field(default_factory=dict)   # placeholders of `help` (translated when the schema is built)


def _mod(key, label):
    return S(f"modules.{key}.enabled", "bool", key != "manager", "modules", label,
             "روشن/خاموش کردن ماژول «{label}» و منوی آن. (پیش‌فرض خاموش: عامل قدرتمند است و فقط با سرویس میزبان و تأیید شما کار می‌کند.)" if key == "manager"
             else "روشن/خاموش کردن ماژول «{label}» و منوی آن.", args={"label": label})


SETTINGS: list[S] = [
    # owner & locale
    S("owner.name", "str", "", "owner", "نام شما", "Katix شما را با این نام صدا می‌زند.", wizard=1),
    S("owner.addressing", "enum", "formal", "owner", "نحوه خطاب", "", choices=["formal", "informal"], wizard=1),
    S("owner.timezone", "str", "Asia/Tehran", "owner", "منطقه زمانی", "نام IANA مثل Asia/Tehran.", pattern=r"[A-Za-z_][A-Za-z_\-+0-9/]*"),
    S("owner.calendar", "enum", "auto", "owner", "تقویم", "نمایش تاریخ‌ها. «خودکار» یعنی مطابق زبان رابط (فارسی: شمسی، انگلیسی: میلادی).", choices=["auto", "jalali", "gregorian"]),
    S("owner.week_start", "enum", "auto", "owner", "اولین روز هفته", "«خودکار»: شنبه برای فارسی و دوشنبه برای انگلیسی.", choices=["auto", "saturday", "sunday", "monday"]),
    S("owner.reply_language", "enum", "ui", "owner", "زبان پاسخ‌ها", "«مطابق رابط» یعنی همان زبان رابط کاربری؛ «خودکار» یعنی به زبانی که می‌نویسید.", choices=["ui", "fa", "en", "auto"]),
    S("quiet.enabled", "bool", False, "owner", "ساعت سکوت", "در این بازه اعلان‌های غیرضروری به تلگرام فرستاده نمی‌شوند."),
    S("quiet.start", "time", "23:00", "owner", "شروع سکوت", ""),
    S("quiet.end", "time", "07:00", "owner", "پایان سکوت", ""),
    S("quiet.allow_critical", "bool", True, "owner", "هشدارهای حیاتی در سکوت هم برسند", ""),
    # brain
    S("brain.tone", "enum", "friendly", "brain", "لحن", "", choices=["friendly", "formal", "brief"], wizard=3),
    S("brain.standing_instructions", "text", "", "brain", "دستورالعمل‌های دائمی", "هر چه می‌خواهید Katix همیشه رعایت کند.", max=4000),
    S("brain.model_chat", "enum", "sonnet", "brain", "مدل گفتگو", "", choices=["haiku", "sonnet", "opus"], env="KATIX_MODEL"),
    S("brain.model_reports", "enum", "sonnet", "brain", "مدل گزارش‌ها", "", choices=["haiku", "sonnet", "opus"]),
    S("brain.model_summaries", "enum", "haiku", "brain", "مدل خلاصه‌سازی", "", choices=["haiku", "sonnet", "opus"]),
    S("brain.effort", "enum", "", "brain", "سطح تلاش مدل", "خالی = پیش‌فرض Claude.", choices=["", "low", "medium", "high"]),
    S("brain.max_turns", "int", 3, "brain", "حداکثر نوبت ابزار", "", min=1, max=10),
    S("brain.timeout_s", "int", 180, "brain", "زمان‌سنج هر فراخوانی (ثانیه)", "", min=20, max=600),
    S("brain.hourly_limit", "int", 30, "brain", "سقف فراخوانی در ساعت", "جلوگیری از مصرف بی‌رویه اشتراک.", sens=SENSITIVE, min=1, max=500),
    S("brain.daily_limit", "int", 200, "brain", "سقف فراخوانی در روز", "", sens=SENSITIVE, min=1, max=5000),
    S("brain.context_messages", "int", 20, "brain", "تعداد پیام‌های زمینه", "", min=2, max=60),
    S("brain.tools_enabled", "multi", list(TOOLS), "brain", "ابزارهای مجاز مغز", "", choices=list(TOOLS)),
    S("brain.claude_token", "secret", "", "brain", "توکن اشتراک Claude", "خروجی `claude setup-token`. فقط نوشتنی.", sens=SENSITIVE, env="CLAUDE_CODE_OAUTH_TOKEN", wizard=2),
    # modules
    *[_mod(k, l) for k, l in MODULES],
    # reports
    S("reports.morning_time", "time", "07:00", "reports", "ساعت گزارش صبحگاهی", "", wizard=4),
    S("reports.night_time", "time", "22:00", "reports", "ساعت مرور شبانه", "", wizard=4),
    S("reports.weekly_time", "time", "20:00", "reports", "ساعت خلاصه هفتگی", ""),
    S("reports.weekly_day", "enum", "friday", "reports", "روز خلاصه هفتگی", "",
      choices=["saturday", "sunday", "monday", "tuesday", "wednesday", "thursday", "friday"]),
    S("reports.morning_enabled", "bool", True, "reports", "گزارش صبحگاهی", ""),
    S("reports.night_enabled", "bool", True, "reports", "مرور شبانه", ""),
    S("reports.weekly_enabled", "bool", True, "reports", "خلاصه هفتگی", ""),
    S("reports.sections", "multi", [k for k, _ in REPORT_SECTIONS], "reports", "بخش‌های گزارش و ترتیب آن‌ها", "", choices=[k for k, _ in REPORT_SECTIONS]),
    S("reports.length", "enum", "normal", "reports", "طول گزارش", "", choices=["short", "normal", "long"]),
    S("reports.morning_max_late_h", "int", 6, "reports", "حداکثر تأخیر مجاز گزارش صبحگاهی (ساعت)", "بعد از این مدت گزارش صبح ساخته نمی‌شود.", min=1, max=18),
    # notifications
    S("notify.routing", "matrix", {"reminder": ["web", "push", "telegram"], "report": ["web", "push", "telegram"], "alert": ["web", "push", "telegram"],
                                   "approval": ["web", "push", "telegram"], "order": ["web", "push", "telegram"], "info": ["web", "push", "telegram"]}, "notify", "مسیر اعلان‌ها",
      "هر نوع اعلان به کدام کانال‌ها برود.", choices=NOTIFY_CHANNELS, sens=SENSITIVE),
    S("push.enabled", "bool", True, "notify", "اعلان فوری روی گوشی (Web Push)", "ارسال به دستگاه‌های ثبت‌شده؛ نیازمند نصب برنامه و اجازه اعلان."),
    S("push.hide_details", "bool", False, "notify", "پنهان کردن جزئیات روی صفحه قفل", "فقط متن کلی نشان داده می‌شود؛ جزئیات پس از باز کردن برنامه."),
    S("push.badge", "bool", True, "notify", "عدد روی آیکون برنامه", "تأییدهای در انتظار + هشدارهای باز + یادآورهای رسیده."),
    S("push.dedupe_telegram", "bool", True, "notify", "دوبار زنگ نزن", "اگر اعلان به گوشی رسید، همان را در تلگرام نفرست (جز تشدید هشدار حیاتی)."),
    S("push.escalate_after_min", "int", 5, "notify", "تشدید هشدار حیاتی به تلگرام بعد از (دقیقه)", "اگر باز نشد، در تلگرام هم می‌فرستیم؛ ۰ = هم‌زمان.", min=0, max=120),
    S("push.digest_low", "bool", True, "notify", "خلاصه‌کردن اعلان‌های کم‌اهمیت", "اعلان‌های «اطلاع» یک‌جا و در یک اعلان می‌آیند."),
    S("push.digest_minutes", "int", 60, "notify", "فاصله ارسال خلاصه (دقیقه)", "", min=10, max=720),
    S("push.ttl_hours", "int", 12, "notify", "مدت نگه‌داشتن اعلان برای دستگاه خاموش (ساعت)", "", min=1, max=72),
    S("push.vapid_private", "secret", "", "notify", "کلید خصوصی VAPID", "به‌صورت خودکار ساخته می‌شود؛ تغییرش همه دستگاه‌ها را باید دوباره ثبت کند. فقط نوشتنی.", sens=SENSITIVE),
    S("notify.snooze_minutes", "int", 10, "notify", "مدت پیش‌فرض تعویق", "", min=1, max=1440),
    S("notify.sound", "bool", True, "notify", "صدای اعلان در وب", ""),
    # telegram
    S("telegram.bot_token", "secret", "", "telegram", "توکن ربات تلگرام", "از @BotFather. فقط نوشتنی.", sens=SENSITIVE, env="TELEGRAM_BOT_TOKEN", wizard=2),
    S("telegram.owner_id", "str", "", "telegram", "شناسه عددی تلگرام شما", "فقط پیام‌های این شناسه پذیرفته می‌شود.", sens=SENSITIVE,
      pattern=r"\d{1,15}|", env="TELEGRAM_OWNER_ID", wizard=2),
    S("telegram.voice_replies", "bool", False, "telegram", "پاسخ صوتی", "پاسخ به پیام صوتی هم صوتی باشد (بعد از فعال‌سازی صدا)."),
    # security
    S("security.session_days", "int", 14, "security", "مدت اعتبار نشست (روز)", "", min=1, max=90),
    S("security.autolock_min", "int", 0, "security", "قفل خودکار برنامه بعد از (دقیقه بی‌فعالیتی)", "۰ = خاموش. با Face ID قفل می‌شود و با Face ID باز می‌شود؛ بدون آن نشست بسته می‌شود.", min=0, max=1440),
    S("security.require_unlock_on_open", "bool", False, "security", "هر بار باز کردن برنامه Face ID بخواهد", "نشست پس از چند ثانیه بی‌فعالیتی قفل می‌شود (نیازمند ثبت Face ID)."),
    S("security.lockout_max_fail_ip", "int", 5, "security", "حداکثر ورود ناموفق هر IP", "", min=3, max=20, sens=SENSITIVE),
    S("security.lockout_max_fail_global", "int", 100, "security", "حداکثر ورود ناموفق کل", "سقف بالا: فقط برای حمله‌های گسترده از چند IP؛ سقف هر IP جداست.", min=5, max=1000, sens=SENSITIVE),
    S("security.lockout_window_min", "int", 15, "security", "بازه شمارش ناموفق‌ها (دقیقه)", "", min=5, max=240, sens=SENSITIVE),
    # monitoring
    S("monitoring.http_timeout_s", "int", 10, "monitoring", "زمان‌سنج بررسی‌های HTTP (ثانیه)", "", min=2, max=60),
    S("monitoring.alert_repeat_min", "int", 60, "monitoring", "فاصله یادآوری هشدار باز (دقیقه)", "هر بار دو برابر می‌شود (حداکثر ۸ برابر).", min=5, max=1440),
    S("monitoring.alert_max_repeats", "int", 5, "monitoring", "حداکثر یادآوری‌های هشدار", "", min=0, max=50),
    S("monitoring.result_retention_days", "int", 14, "monitoring", "نگهداری نتایج بررسی (روز)", "", min=1, max=365),
    S("monitoring.orders_enabled", "bool", False, "monitoring", "پایش سفارش‌های جدید", "از یک آدرس JSON که فهرست سفارش‌های اخیر را می‌دهد."),
    S("monitoring.orders_url", "str", "", "monitoring", "آدرس منبع سفارش‌ها", "مثلاً https://shop.example.com/api/orders?limit=20", sens=SENSITIVE, pattern=r"https?://[^\s]+|"),
    S("monitoring.orders_header", "str", "Authorization", "monitoring", "نام هدر احراز هویت", "", pattern=r"[A-Za-z0-9-]{1,60}"),
    S("monitoring.orders_token", "secret", "", "monitoring", "مقدار هدر احراز هویت", "مثلاً Bearer xxxx. فقط نوشتنی.", sens=SENSITIVE),
    S("monitoring.orders_json_path", "str", "", "monitoring", "مسیر فهرست در JSON", "مثلاً data.orders (خالی = خود پاسخ فهرست است).", pattern=r"[A-Za-z0-9_.]{0,80}"),
    S("monitoring.orders_id_field", "str", "id", "monitoring", "نام فیلد شناسه سفارش", "", pattern=r"[A-Za-z0-9_]{1,60}"),
    S("monitoring.orders_template", "text", "سفارش جدید {{id}} — {{total}}", "monitoring", "قالب پیام سفارش جدید", "با {{نام‌فیلد}} از داده‌های سفارش.", max=500),
    S("monitoring.orders_interval_s", "int", 60, "monitoring", "فاصله بررسی سفارش‌ها (ثانیه)", "", min=15, max=3600),
    S("automations.max_per_hour", "int", 20, "monitoring", "سقف اجرای هر خودکارسازی در ساعت", "جلوگیری از حلقه و هرزنامه.", min=1, max=500),
    # voice
    S("voice.stt_model", "enum", "tiny", "voice", "مدل تشخیص گفتار", "tiny: سریع و سبک ولی کم‌دقت (حدود ۳۰۰MB حافظه). base: دقیق‌تر ولی ~۴۸۰MB و کندتر؛ فقط اگر سقف حافظه کانتینر کافی باشد استفاده می‌شود.", choices=["tiny", "base"]),
    S("voice.stt_language", "enum", "fa", "voice", "زبان گفتار", "", choices=["fa", "en", "auto"]),
    S("voice.tts_voice", "enum", "fa_IR-gyro-medium", "voice", "صدای خوانش", "", choices=["fa_IR-gyro-medium"]),
    S("voice.speed", "int", 100, "voice", "سرعت خوانش (٪)", "", min=60, max=150),
    S("voice.autoplay", "bool", False, "voice", "پخش خودکار پاسخ‌ها در وب", ""),
    S("voice.max_seconds", "int", 90, "voice", "حداکثر طول پیام صوتی (ثانیه)", "", min=10, max=300),
    # health
    S("health.track", "multi", ["workout", "meal", "sleep", "water", "weight", "mood"], "health", "موارد قابل ثبت", "", choices=["workout", "meal", "sleep", "water", "weight", "mood"]),
    S("health.goals", "text", "", "health", "اهداف سلامت", "Katix در گزارش‌ها به این‌ها اشاره می‌کند.", max=1500),
    S("monitoring.checks_enabled", "bool", True, "monitoring", "اجرای بررسی‌ها", "خاموش = هیچ بررسی خودکاری اجرا نمی‌شود"),
    S("monitoring.alerts_enabled", "bool", True, "monitoring", "هشدارها", "خاموش = بررسی‌ها ثبت می‌شوند اما هشداری فرستاده نمی‌شود"),
    S("voice.input_enabled", "bool", True, "voice", "ورودی صوتی", "تبدیل صدای شما به متن"),
    S("voice.output_enabled", "bool", True, "voice", "خروجی صوتی", "خواندن پاسخ‌ها با صدا"),
    S("health.training_plan", "json", {}, "health", "برنامه تمرین هفتگی", "برای هر روز هفته یک متن کوتاه بنویسید (خالی = بدون برنامه)."),
    S("health.meal_kcal", "int", 0, "health", "هدف کالری روزانه (۰ = بدون هدف)", "", min=0, max=8000),
    S("health.meal_protein_g", "int", 0, "health", "هدف پروتئین روزانه (گرم)", "", min=0, max=500),
    S("health.water_target", "int", 8, "health", "هدف آب (لیوان)", "", min=1, max=30),
    S("health.sleep_start", "time", "23:30", "health", "ساعت خواب", ""),
    S("health.sleep_end", "time", "07:00", "health", "ساعت بیداری", ""),
    S("health.weight_unit", "enum", "kg", "health", "واحد وزن", "", choices=["kg", "lb"]),
    S("health.reminders", "json", {"water": ["10:00", "14:00", "17:00"], "workout": [], "sleep": ["23:00"]}, "health", "ساعت یادآورها", "برای هر نوع (water, workout, sleep) ساعت‌های یادآوری را با ویرگول بنویسید؛ مثل 10:00، 14:00."),
    S("health.nudge_time", "time", "", "health", "یادآور «امروز تمرین نکرده‌ای»", "اگر برنامه تمرین امروز هست و تا این ساعت تمرینی ثبت نشده، یک اعلان می‌آید؛ خالی = خاموش.", ),
    S("health.nightly_questions", "text", "امروز چقدر تمرین کردی؟ چه خوردی؟ ساعت چند می‌خوابی؟", "health", "پرسش‌های مرور شبانه", "این پرسش‌ها به مرور شبانه اضافه می‌شود.", max=600),
    # news
    S("news.fetch_interval_min", "int", 30, "news", "فاصله دریافت خبر (دقیقه)", "", min=5, max=1440),
    S("news.fetch_timeout_s", "int", 15, "news", "زمان‌سنج دریافت (ثانیه)", "", min=3, max=60),
    S("news.digest_enabled", "bool", True, "news", "چکیده روزانه خبر", ""),
    S("news.digest_time", "time", "08:00", "news", "ساعت چکیده خبر", ""),
    S("news.digest_window_h", "int", 24, "news", "بازه خبرهای چکیده (ساعت)", "", min=2, max=72),
    S("news.digest_max_items", "int", 30, "news", "حداکثر خبر در هر چکیده", "", min=5, max=100),
    S("news.digest_length", "enum", "normal", "news", "طول چکیده", "", choices=["short", "normal", "long"]),
    S("news.include_keywords", "words", [], "news", "کلمه‌های مهم (فقط خبرهای دارای آن‌ها)", "خالی = همه. با ویرگول جدا کنید.", ),
    S("news.mute_keywords", "words", [], "news", "کلمه‌های بی‌صدا (حذف خبر)", "خبرهای دارای این کلمه‌ها در چکیده نمی‌آیند."),
    S("news.retention_days", "int", 30, "news", "نگهداری خبرها (روز)", "", min=1, max=365),
    # content
    S("content.brand_voice", "text", "", "content", "لحن و هویت برند", "Katix پیش‌نویس‌ها را با این لحن می‌نویسد.", max=2000),
    S("content.do_rules", "text", "", "content", "حتماً رعایت شود", "", max=1500),
    S("content.dont_rules", "text", "", "content", "هرگز انجام نشود", "", max=1500),
    S("content.hashtag_sets", "json", {}, "content", "مجموعه هشتگ‌ها", "برای هر نام یک مجموعه هشتگ بسازید؛ هشتگ‌ها را با ویرگول جدا کنید."),
    S("content.templates", "json", {}, "content", "قالب‌های پست", "نام ← متن قالب با {{topic}}."),
    S("content.post_window_start", "time", "09:00", "content", "شروع بازه مجاز انتشار", ""),
    S("content.post_window_end", "time", "22:00", "content", "پایان بازه مجاز انتشار", ""),
    S("content.max_draft_chars", "int", 1500, "content", "حداکثر طول پیش‌نویس", "", min=100, max=4000),
    # servers: what the BRAIN may read (owner-controlled; logs can hold customer data)
    S("servers.log_sources", "list", ["katix-app-1"], "servers", "منابع لاگِ مجاز برای مغز", "نام کانتینر یا سرویس (مثل nginx.service) که Katix اجازه دارد لاگش را (خلاصه‌شده) بخواند. پیش‌فرض: فقط خود Katix.", sens=SENSITIVE),
    S("servers.log_max_lines", "int", 100, "servers", "حداکثر خط لاگ برای خلاصه‌سازی", "", min=10, max=300),
    S("servers.log_max_chars", "int", 6000, "servers", "حداکثر نویسه لاگ برای خلاصه‌سازی", "", min=1000, max=20000),
    # servers (security-critical: owned and enforced by the executor, changed only with the EXECUTOR's TOTP)
    S("servers.approval_expiry_min", "int", 10, "servers", "مدت اعتبار درخواست تأیید (دقیقه)", "پس از این مدت درخواست منقضی می‌شود.", sens=CRITICAL, min=1, max=60, store="executor"),
    S("servers.disabled_actions", "multi", [], "servers", "کارهای غیرفعال‌شده", "این کارها هرگز اجرا نمی‌شوند.", sens=CRITICAL, choices=list(ACTION_NAMES), store="executor"),
    S("servers.own_containers", "list", ["katix-app-1"], "servers", "کانتینرهای خود Katix", "راه‌اندازی مجدد این‌ها «کم‌خطر» است.", sens=CRITICAL, store="executor"),
    S("servers.risk_overrides", "json", {}, "servers", "افزایش سطح خطر کارها", "فقط می‌توان سطح را بالا برد (هرگز پایین‌تر از حالت پیش‌فرض)؛ برای هر نوع کار یک سطح (low یا risky) تعیین کنید.", sens=CRITICAL, store="executor"),
    S("servers.deploy_recipes", "json", {}, "servers", "دستورهای استقرار", "نام پروژه ← {steps: [[دستور، آرگومان…]…], precheck: [...]}. فقط با کد اجراکننده تغییر می‌کند.", sens=CRITICAL, store="executor"),
    # ui
    S("ui.language", "enum", "en", "ui", "زبان رابط", "زبان همه‌ی صفحه‌ها، گزارش‌ها، پیام‌های تلگرام و اعلان‌ها.", choices=["fa", "en"], env="KATIX_UI_LANGUAGE"),
    S("ui.theme", "enum", "auto", "ui", "پوسته", "", choices=["auto", "light", "dark"]),
    S("ui.accent", "str", "#6ea8ff", "ui", "رنگ اصلی", "", pattern=r"#[0-9a-fA-F]{6}"),
    S("security.stepup_minutes", "int", 10, "security", "مدت اعتبار تأیید هویت (دقیقه)", "بعد از ورود یا تأیید با Face ID، تغییرهای حساس تا این مدت دوباره کد یا Face ID نمی‌خواهند.", min=1, max=60),
    S("ui.font_size", "enum", "normal", "ui", "اندازه فونت", "", choices=["small", "normal", "large", "xlarge"]),
    S("ui.density", "enum", "comfortable", "ui", "تراکم", "", choices=["comfortable", "compact"]),
    S("ui.home", "enum", "today", "ui", "صفحه اصلی", "", choices=VIEWS),
    S("ui.dashboard_cards", "multi", list(DASH_CARDS), "ui", "کارت‌های صفحه «امروز» و ترتیب آن‌ها", "", choices=list(DASH_CARDS)),
    # data & backups
    S("data.backup_enabled", "bool", True, "data", "پشتیبان‌گیری خودکار", "هر روز یک نسخه از داده‌های Katix."),
    S("data.backup_time", "time", "03:30", "data", "ساعت پشتیبان‌گیری", ""),
    S("data.backup_keep", "int", 7, "data", "تعداد نسخه‌های نگه‌داشته‌شده", "", min=1, max=60),
    S("data.chat_retention_days", "int", 0, "data", "نگهداری گفتگوها (روز؛ ۰ = همیشه)", "", min=0, max=3650),
    S("data.report_retention_days", "int", 0, "data", "نگهداری گزارش‌ها (روز؛ ۰ = همیشه)", "", min=0, max=3650),
    S("data.health_retention_days", "int", 0, "data", "نگهداری ثبت‌های سلامت (روز؛ ۰ = همیشه)", "", min=0, max=3650),
    # system
    S("system.public_url", "str", "https://katix.example.com", "system", "نشانی عمومی", "برای بررسی Origin و کوکی.", sens=SENSITIVE, pattern=r"https?://[^\s/]+", env="KATIX_PUBLIC_URL"),
    S("system.panic", "bool", False, "system", "حالت اضطراری (توقف همه کارهای خودکار)", "فراخوانی‌های زمان‌بندی‌شده مدل و اعلان‌های خروجی متوقف می‌شوند."),
    S("system.wizard_done", "bool", False, "system", "راه‌اندازی اولیه انجام شد", ""),
]
BY_KEY = {s.key: s for s in SETTINGS}


class Invalid(ValueError):
    """message is Persian, shown to the owner as-is."""


def validate(s: S, v):
    """Coerce + validate a value for a definition. Returns the canonical value."""
    t = s.type
    if t in ("str", "text", "secret"):
        if not isinstance(v, str):
            raise Invalid(tr("مقدار باید متن باشد."))
        v = v.strip() if t != "text" else v
        if s.max is not None and len(v) > s.max:
            raise Invalid(tr("حداکثر {max} نویسه مجاز است.", max=s.max))
        if t != "text" and len(v) > 4000:
            raise Invalid(tr("مقدار بیش از حد طولانی است."))
        if s.pattern and not re.fullmatch(s.pattern, v):
            raise Invalid(tr("قالب مقدار درست نیست."))
        if s.key == "owner.timezone":
            from zoneinfo import ZoneInfo
            try:
                ZoneInfo(v)
            except Exception:
                raise Invalid(tr("منطقه زمانی ناشناخته است."))
        return v
    if t == "int":
        if isinstance(v, bool):
            raise Invalid(tr("مقدار باید عدد باشد."))
        try:
            v = int(v)
        except (TypeError, ValueError):
            raise Invalid(tr("مقدار باید عدد باشد."))
        if (s.min is not None and v < s.min) or (s.max is not None and v > s.max):
            raise Invalid(tr("عدد باید بین {min} و {max} باشد.", min=s.min, max=s.max))
        return v
    if t == "bool":
        if not isinstance(v, bool):
            raise Invalid(tr("مقدار باید روشن/خاموش باشد."))
        return v
    if t == "enum":
        if v not in s.choices:
            raise Invalid(tr("گزینه نامعتبر است."))
        return v
    if t == "time":
        if v == "" and s.default == "":
            return v  # optional time: empty = off
        if not isinstance(v, str) or not re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", v):
            raise Invalid(tr("ساعت را مثل 07:30 بنویسید."))
        return v
    if t == "multi":
        if not isinstance(v, list) or not all(isinstance(x, str) and x in s.choices for x in v) or len(set(v)) != len(v):
            raise Invalid(tr("فهرست نامعتبر است."))
        return v
    if t == "matrix":
        if not isinstance(v, dict) or set(v) - {k for k, _ in NOTIFY_KINDS}:
            raise Invalid(tr("جدول نامعتبر است."))
        out = {}
        for k, chans in v.items():
            if not isinstance(chans, list) or not all(c in s.choices for c in chans):
                raise Invalid(tr("کانال نامعتبر است."))
            out[k] = list(dict.fromkeys(chans))
        return {**s.default, **out}
    if t == "words":
        if not isinstance(v, list) or len(v) > 100 or not all(isinstance(x, str) and 0 < len(x.strip()) <= 60 for x in v):
            raise Invalid(tr("فهرست کلمه‌ها نامعتبر است."))
        return [x.strip() for x in v]
    if t == "list":
        if not isinstance(v, list) or not all(isinstance(x, str) and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,62}", x) for x in v):
            raise Invalid(tr("فهرست نام‌ها نامعتبر است."))
        return v
    if t == "json":
        if not isinstance(v, dict):
            raise Invalid(tr("باید یک شیء JSON باشد."))
        if s.key == "health.reminders":
            for k, times in v.items():
                if k not in ("workout", "meal", "sleep", "water", "weight", "mood") or not isinstance(times, list) or len(times) > 12 or \
                        not all(isinstance(x, str) and re.fullmatch(r"([01]\d|2[0-3]):[0-5]\d", x) for x in times):
                    raise Invalid(tr("یادآورها: نوع و ساعت‌ها (مثل 10:00) را درست بنویسید."))
        if s.key == "health.training_plan":
            if not all(k in ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday") and isinstance(x, str) and len(x) <= 300 for k, x in v.items()):
                raise Invalid(tr("برنامه: کلیدها نام روزهای انگلیسی و مقدارها متن کوتاه باشند."))
        if s.key == "content.hashtag_sets" and not all(isinstance(x, list) and all(isinstance(t_, str) for t_ in x) for x in v.values()):
            raise Invalid(tr("هر مجموعه باید فهرستی از هشتگ‌ها باشد."))
        if s.key == "content.templates" and not all(isinstance(x, str) for x in v.values()):
            raise Invalid(tr("هر قالب باید متن باشد."))
        return v
    raise Invalid(tr("نوع تنظیم ناشناخته است."))


# Which API prefix / brain tool belongs to which module (central enforcement of modules.<m>.enabled).
MODULE_PREFIXES = {"/api/tasks": "tasks", "/api/notes": "notes", "/api/goals": "goals", "/api/reminders": "reminders",
                   "/api/reports": "reports", "/api/today": "tasks", "/api/servers": "servers", "/api/approvals": "servers",
                   "/api/monitor": "monitoring", "/api/manager": "manager", "/api/news": "news", "/api/wellness": "health", "/api/voice": "voice", "/api/content": "content", "/api/automations": "automations", "/api/events": "automations"}
TOOL_MODULE = {"list_tasks": "tasks", "add_task": "tasks", "update_task": "tasks", "add_note": "notes", "search_notes": "notes",
               "server_status": "servers", "propose_action": "servers", "summarize_logs": "servers", "news_digest": "news", "log_health": "health", "health_today": "health", "draft_content": "content", "list_goals": "goals", "add_goal": "goals", "update_goal": "goals", "add_reminder": "reminders", "list_reminders": "reminders"}
# Purposes that count as "scheduled/automatic" model calls (paused by the panic button). Interactive chat is not.
AUTOMATIC_PURPOSES = ("report:", "prompt:", "summary", "monitor", "news", "content", "automation")


# registry key -> (executor policy key, to_executor(value), from_executor(value))
EXEC_MAP = {
    "servers.approval_expiry_min": ("approval_expiry_s", lambda v: int(v) * 60, lambda v: int(v) // 60 if v is not None else 10),
    "servers.disabled_actions": ("disabled_actions", lambda v: v, lambda v: v or []),
    "servers.own_containers": ("own_containers", lambda v: v, lambda v: v or []),
    "servers.risk_overrides": ("risk_overrides", lambda v: v, lambda v: v or {}),
    "servers.deploy_recipes": ("deploy_recipes", lambda v: v, lambda v: v or {}),
}


# The "بخش‌ها" screen: one card per section (icon, one line, master switch) with sub-feature switches. `module` = modules.<x>.enabled; subs = plain boolean settings.
SECTION_CATALOG = [
    {"id": "tasks", "icon": "tasks", "title": "وظایف", "desc": "کارهای امروز با موعد و اولویت.", "module": "tasks", "subs": []},
    {"id": "notes", "icon": "notes", "title": "یادداشت‌ها", "desc": "یادداشت‌های جستجوپذیر با برچسب.", "module": "notes", "subs": []},
    {"id": "goals", "icon": "goals", "title": "اهداف", "desc": "هدف‌های بلندمدت و پیشرفتشان.", "module": "goals", "subs": []},
    {"id": "reminders", "icon": "clock", "title": "یادآورها", "desc": "یادآوری‌های زمان‌دار.", "module": "reminders", "subs": []},
    {"id": "reports", "icon": "reports", "title": "گزارش‌ها", "desc": "گزارش صبح، مرور شب و خلاصه‌ی هفته.", "module": "reports",
     "subs": ["reports.morning_enabled", "reports.night_enabled", "reports.weekly_enabled"]},
    {"id": "monitoring", "icon": "monitor", "title": "پایش", "desc": "بررسی خودکار سایت‌ها و سرورها و هشدار.", "module": "monitoring",
     "subs": ["monitoring.checks_enabled", "monitoring.alerts_enabled", "monitoring.orders_enabled"]},
    {"id": "servers", "icon": "servers", "title": "سرورها", "desc": "نمای سرور و کارهای نیازمند تأیید.", "module": "servers", "subs": []},
    {"id": "news", "icon": "news", "title": "اخبار", "desc": "چکیده‌ی روزانه‌ی منبع‌های شما.", "module": "news", "subs": ["news.digest_enabled"]},
    {"id": "content", "icon": "edit", "title": "محتوا", "desc": "پیش‌نویس پست؛ انتشار فقط با تأیید شما.", "module": "content", "subs": []},
    {"id": "health", "icon": "health", "title": "سلامت", "desc": "آب، خواب، غذا و تمرین.", "module": "health",
     "subs": [{"key": "health.track", "member": "water", "label": "آب"}, {"key": "health.track", "member": "sleep", "label": "خواب"},
              {"key": "health.track", "member": "meal", "label": "غذا و کالری"}, {"key": "health.track", "member": "workout", "label": "تمرین"}]},
    {"id": "voice", "icon": "mic", "title": "صدا", "desc": "گفتن و شنیدن پاسخ‌ها.", "module": "voice", "subs": ["voice.input_enabled", "voice.output_enabled"]},
    {"id": "telegram", "icon": "telegram", "title": "تلگرام", "desc": "گفتگو و تأیید کارها از تلگرام.", "module": "telegram", "subs": ["telegram.voice_replies"]},
    {"id": "automations", "icon": "spark", "title": "خودکارسازی", "desc": "قانون‌های «وقتی این شد، آن کن».", "module": "automations", "subs": []},
    {"id": "push", "icon": "bell", "title": "اعلان روی گوشی", "desc": "اعلان فوری؛ هر دسته را جدا خاموش کنید.", "module": None, "master": "push.enabled", "subs": [], "classes": True},
    {"id": "manager", "icon": "shield", "title": "مدیر", "desc": "عامل پروژه‌ی قدرتمند (با تأیید هویت جدا).", "module": "manager", "subs": []},
]
PUSH_CLASSES = [("reminder", "یادآورها"), ("report", "گزارش‌ها"), ("approval", "تأییدهای در انتظار"), ("order", "سفارش تازه"), ("alert", "هشدارهای پایش"), ("info", "اطلاعیه‌های عادی")]
# notification kinds that belong to a section: when the section is off, nothing of that kind is created or sent
KIND_MODULE = {"report": "reports", "approval": "servers", "order": "monitoring", "alert": "monitoring"}
