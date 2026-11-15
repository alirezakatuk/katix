<div dir="rtl">

# Katix

[English](README.md) · **فارسی**

دستیار شخصی هوش مصنوعی، خصوصی و روی سرور خودتان — «جارویس برای یک نفر». با شما متنی (وب و تلگرام) و صوتی حرف می‌زند، وظیفه‌ها، یادداشت‌ها، اهداف و یادآورها را نگه می‌دارد،
هر صبح گزارش و برنامه‌ی روز، هر شب مرور روز و هفته‌ای یک خلاصه می‌فرستد، سایت‌ها و سرورهایتان را زیر نظر دارد، خبرهای مهم را دنبال می‌کند، برای کانال‌هایتان پیش‌نویس محتوا می‌نویسد،
روال سلامتی‌تان را پیگیری می‌کند و کارهای سرور را **فقط بعد از تأیید صریح شما** انجام می‌دهد. روی سرور لینوکسی خودتان اجرا می‌شود و از اشتراک Claude شما استفاده می‌کند
(Claude Code بدون رابط) — **بدون کلید API**.

کل محصول — وب‌سایت، گزارش‌ها، پیام‌های تلگرام، اعلان‌های فوری — به **فارسی و انگلیسی** کار می‌کند (فارسی = چیدمان راست‌به‌چپ، تقویم شمسی، رقم فارسی، قلم وزیرمتن).
زبان را در اولین صفحه انتخاب می‌کنید و هر وقت خواستید عوض می‌کنید.

## نصب با یک خط

```sh
bash <(curl -fsSL https://raw.githubusercontent.com/alirezakatuk/katix/master/install.sh)
```

اگر Docker نباشد نصبش می‌کند، Katix را می‌سازد، روی `127.0.0.1:8470` راه می‌اندازد و یک پیوند راه‌اندازیِ یک‌بارمصرف چاپ می‌کند. برای HTTPS خودکار `--domain katix.example.com` و برای نصب‌کننده‌ی فارسی `--lang fa` اضافه کنید.
روش‌های دیگر (Docker Compose، فقط `docker run`، LXC/Proxmox، پشت Nginx/Caddy/Traefik/Cloudflare) در **[docs/INSTALL.fa.md](docs/INSTALL.fa.md)** است.

## قابلیت‌ها

* **گفتگو** با مغز واقعی (جریانی)، متنی یا صوتی؛ برایتان وظیفه، یادداشت، هدف، یادآور و درخواست کار سرور می‌سازد.
* **گزارش‌ها**: گزارش صبح و برنامه‌ی روز، مرور شب، خلاصه‌ی هفته (هفته‌ی ایرانی یا از دوشنبه)، در ساعت‌هایی که می‌خواهید.
* **وظایف، یادداشت‌ها، اهداف، یادآورها** با موعد، اولویت، سنجاق و برچسب؛ ثبت سریع، صف آفلاین، مقصد اشتراک‌گذاری.
* **پایش** با زمان‌سنج و بدون فراخوانی مدل: HTTP، انقضای گواهی TLS، درگاه TCP، کانتینرها، دیسک، حافظه، بار سیستم، سفارش‌های تازه‌ی فروشگاه؛ هشدار با تشدید.
* **سرورها**: نمای فقط‌خواندنی، لاگ خلاصه‌شده با مدل، و کارهای *نیازمند تأیید* (ری‌استارت، استقرار) از طریق اجراکننده‌ی جدای میزبان.
* **مدیر** (اختیاری): عامل پروژه که در جعبه‌ی ایمن کار می‌کند؛ هر تغییر روی چیزهای موجود کارت تأیید می‌خواهد.
* **اخبار** از کانال‌ها و فیدها؛ **محتوا**: پیش‌نویس برای تلگرام/اینستاگرام که فقط بعد از تأیید شما و کد دوم منتشر می‌شود.
* **سلامت**: برنامه‌ی تمرین، آب، خواب، غذا، وزن، حال و روز، پرسش‌های شبانه.
* **خودکارسازی**: «وقتی این شد (و این برقرار بود)، آن کن».
* **صدا** ورودی و خروجی روی همان دستگاه (موتورهای گفتار فارسی، اختیاری).
* **PWA قابل نصب** برای iPhone/اندروید با اعلان فوری، باز کردن با Face ID، صف آفلاین؛ پوسته‌ی تیره/روشن، اندازه‌ی متن و تراکم.
* **خصوصی از پایه**: یک مالک (رمز + برنامه‌ی احراز هویت، Face ID اختیاری)، CSRF، CSP سخت‌گیرانه، ممیزی زنجیره‌ای، دکمه‌ی توقف اضطراری.

## تصاویر

با WebKit (موتور iPhone) روی داده‌ی نمایشی ساختگی گرفته شده‌اند. مجموعه‌ی کامل (هر دو زبان) در [docs/screenshots](docs/screenshots) است.

روند اولین اجرا (اول زبان، بعد رمز ← برنامه‌ی احراز هویت ← کدهای بازیابی ← ویزارد):

| راه‌اندازی | احراز هویت | کدهای بازیابی | ویزارد |
|---|---|---|---|
| <img src="docs/screenshots/fa/setup-1-password-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/setup-2-authenticator-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/setup-3-recovery-codes-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/wizard-1-you-iphone-dark.png" width="150"> |

| | iPhone تیره | iPhone روشن | دسکتاپ |
|---|---|---|---|
| ورود | <img src="docs/screenshots/fa/login-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/login-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/login-desktop-dark.png" width="260"> |
| امروز | <img src="docs/screenshots/fa/today-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/today-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/today-desktop-dark.png" width="260"> |
| گفتگو | <img src="docs/screenshots/fa/chat-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/chat-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/chat-desktop-dark.png" width="260"> |
| وظایف | <img src="docs/screenshots/fa/tasks-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/tasks-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/tasks-desktop-dark.png" width="260"> |
| یادداشت‌ها | <img src="docs/screenshots/fa/notes-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/notes-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/notes-desktop-dark.png" width="260"> |
| اهداف | <img src="docs/screenshots/fa/goals-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/goals-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/goals-desktop-dark.png" width="260"> |
| سلامت | <img src="docs/screenshots/fa/health-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/health-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/health-desktop-dark.png" width="260"> |
| پایش | <img src="docs/screenshots/fa/monitor-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/monitor-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/monitor-desktop-dark.png" width="260"> |
| سرورها | <img src="docs/screenshots/fa/servers-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/servers-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/servers-desktop-dark.png" width="260"> |
| تأییدها | <img src="docs/screenshots/fa/approvals-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/approvals-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/approvals-desktop-dark.png" width="260"> |
| مدیر | <img src="docs/screenshots/fa/manager-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/manager-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/manager-desktop-dark.png" width="260"> |
| اخبار | <img src="docs/screenshots/fa/news-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/news-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/news-desktop-dark.png" width="260"> |
| محتوا | <img src="docs/screenshots/fa/content-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/content-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/content-desktop-dark.png" width="260"> |
| گزارش‌ها | <img src="docs/screenshots/fa/reports-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/reports-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/reports-desktop-dark.png" width="260"> |
| خودکارسازی | <img src="docs/screenshots/fa/automations-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/automations-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/automations-desktop-dark.png" width="260"> |
| تنظیمات | <img src="docs/screenshots/fa/settings-owner-iphone-dark.png" width="150"> | <img src="docs/screenshots/fa/settings-owner-iphone-light.png" width="150"> | <img src="docs/screenshots/fa/settings-owner-desktop-dark.png" width="260"> |

## نیازمندی‌ها

سرور لینوکس (x86_64؛ arm64 آزمایشی)، ۲ هسته و ۲ گیگابایت حافظه (کانتینر برنامه حداکثر ۴۵۰ مگابایت؛ کل مجموعه زیر حدود ۹۰۰ مگابایت)، ۸ گیگابایت دیسک آزاد برای اولین ساخت،
Docker (خودکار نصب می‌شود)، اینترنت خروجی، دسترسی root/sudo و اشتراک Claude. دامنه اختیاری است.

## اولین اجرا

۱. پیوند راه‌اندازیِ چاپ‌شده را باز کنید. **اول زبان را انتخاب کنید**، بعد رمز (حداقل ۱۲ نویسه).
۲. کلید را به برنامه‌ی احراز هویت اضافه و کد را وارد کنید؛ ۸ کد بازیابی را ذخیره کنید.
۳. به ویزارد پاسخ دهید (نام، نحوه‌ی خطاب، توکن Claude، تلگرام اختیاری، ساعت گزارش‌ها). همه‌چیز بعداً در تنظیمات قابل تغییر است.
۴. توکن Claude: روی هر دستگاهِ واردشده به اشتراکتان `claude setup-token` را بزنید. تلگرام: با @BotFather ربات بسازید و شناسه‌ی عددی خودتان را بدهید.
۵. روی iPhone: نشانی HTTPS را در Safari باز کنید ← اشتراک‌گذاری ← افزودن به صفحه اصلی ← داخل برنامه اعلان را روشن کنید.

جزئیات، دامنه و TLS، اجراکننده و مدیر، **همه‌ی متغیرهای `.env`**، فرمان‌های به‌روزرسانی / پشتیبان / بازیابی / انتقال / حذف، عیب‌یابی و مدل امنیت: **[docs/INSTALL.fa.md](docs/INSTALL.fa.md)**.
انگلیسی: [docs/INSTALL.md](docs/INSTALL.md). راهنمای کار روزمره: [docs/RUNBOOK.fa.md](docs/RUNBOOK.fa.md).

## به‌روزرسانی، پشتیبان، حذف

```sh
katix update        # دریافت + ساخت دوباره + راه‌اندازی؛ داده حفظ می‌شود
katix backup        # عکس پایگاه داده + فایل کلید ← /srv/katix-backups/…tar.gz
katix uninstall     # حذف کانتینرها (داده می‌ماند)؛  katix uninstall --purge  همه‌چیز را پاک می‌کند
```

## ساختار (خلاصه)

یک برنامه‌ی کوچک FastAPI (SQLite، رابط جاوااسکریپت ساده بدون build) در کانتینر با سقف حافظه و فقط‌خواندنی. «مغز» همان `claude` است که بدون رابط با سیاست مدل/بودجه برای هر فراخوانی اجرا می‌شود.
هر چیزی که بیرون از پایگاه داده‌ی خود Katix را تغییر دهد از تأیید صریح مالک با ردپای ممیزی می‌گذرد که اجراکننده‌ی جدای میزبان (فهرست مجاز، سطح خطر، توکن تأییدی که خودش راستی‌آزمایی می‌کند) اجرا می‌کند.
متن نامطمئن (اخبار، لاگ، صفحه‌ی وب) «داده» است و هرگز به فراخوانیِ دارای ابزار نمی‌رسد. رابط دوزبانه: `js/i18n.js` و `js/locales/{fa,en}.json` در مرورگر، `katix/i18n.py` و `locales/en.json` در سرور.
ببینید: `docs/DESIGN.md`، `docs/DECISIONS.md`، `docs/SECURITY-REVIEW-2.md`.

## توسعه و آزمون

```sh
./run-tests.sh                 # آزمون‌های واحد/یکپارچه در کانتینر موقت (شامل تطابق i18n و اسکن ایستا)
./e2e.sh                       # آزمون سرتاسری روی پشته‌ی تازه با مغز و تلگرام جعلی
./demo.sh up                   # پشته‌ی نمایشی روی 127.0.0.1:8471 (با DEMO_LANG=en داده‌ی انگلیسی)
./i18n-qa.sh                   # WebKit: تعویض زبان و چیدمان rtl/ltr روی iPhone و دسکتاپ
./shots.sh                     # تصویرها به هر دو زبان ← docs/screenshots/{en,fa}/
tests/install-test.sh          # آزمون سرتاسری نصب‌کننده (پروژه/درگاه/حجم جدا؛ تولید دست‌نخورده)
```

</div>
