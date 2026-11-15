<div dir="rtl">

# نصب Katix

[English](INSTALL.md) · [README](../README.fa.md)

Katix یک برنامه‌ی وب کوچک (FastAPI + SQLite، بدون مرحله‌ی build برای رابط) داخل یک کانتینر Docker با سقف حافظه است. فقط روی `127.0.0.1` گوش می‌دهد؛
شما تعیین می‌کنید چطور در دسترس شود (تونل SSH، درگاه HTTPS همراه، یا پروکسی معکوس خودتان).

**نیازمندی‌ها:** سرور لینوکس (x86_64؛ arm64 آزمایشی)، ۲ هسته و ۲ گیگابایت حافظه (خود برنامه حداکثر ۴۵۰ مگابایت)، ۸ گیگابایت فضای آزاد برای اولین ساخت،
اینترنت خروجی، دسترسی root/sudo و اشتراک Claude (Katix از Claude Code روی اشتراک شما استفاده می‌کند؛ کلید API لازم نیست).

## ۱. یک‌خطی (توصیه‌شده)

```sh
bash <(curl -fsSL https://raw.githubusercontent.com/alirezakatuk/katix/master/install.sh)
# یا بدون پرسش:
curl -fsSL https://raw.githubusercontent.com/alirezakatuk/katix/master/install.sh | sudo bash -s -- --yes --lang fa --domain katix.example.com
```

نصب‌کننده ماشین را بررسی می‌کند (root، لینوکس، پردازنده، دیسک، حافظه، درگاه‌ها)، در صورت نبود Docker/git/curl را نصب می‌کند، کد را در `/opt/katix` می‌گذارد،
رمزها را در `/srv/katix-secrets` نگه می‌دارد (پوشه ۷۰۰، فایل‌ها ۶۰۰)، `.env` را می‌نویسد، می‌سازد، راه می‌اندازد، منتظر سالم شدن می‌ماند و یک
**پیوند راه‌اندازیِ یک‌بارمصرف** و گام‌های بعدی را به زبان انتخابی شما چاپ می‌کند. تکرارپذیر است: هر وقت خواستید دوباره اجرا کنید؛ داده و تنظیمات حفظ می‌شود.

| گزینه | معنی |
|---|---|
| `--lang en\|fa` | زبان نصب‌کننده و زبان پیش‌فرض رابط وب (در حالت تعاملی پرسیده می‌شود) |
| `--domain katix.example.com` | درگاه Caddy با HTTPS خودکار را اضافه می‌کند (درگاه‌های ۸۰/۴۴۳ باید آزاد و DNS از قبل به این سرور اشاره کند). بدون آن Katix روی `127.0.0.1:8470` می‌ماند |
| `--port N` | درگاه محلی (پیش‌فرض ۸۴۷۰) |
| `--no-voice` | تصویر حدود ۷۳۰ مگابایت به‌جای ۱٫۴ گیگابایت (بدون موتور گفتار) |
| `--with-executor` | سرویس «اجراکننده»ی روی میزبان (کارهای سرور با تأیید شما) |
| `--with-manager` | سرویس «مدیر»ی روی میزبان (عامل پروژه‌ی اختیاری) |
| `--yes` | هیچ پرسشی نکن، پیش‌فرض‌ها |
| `--dir PATH` | پوشه‌ی نصب (پیش‌فرض `/opt/katix`) |

زیرفرمان‌ها (فرمان `katix` هم که نصب‌کننده در `/usr/local/bin` می‌گذارد همین‌ها را دارد):

```sh
katix status          # کانتینرها، سلامت، نشانی، حجم داده، دیسک
katix update          # git pull + ساخت دوباره + راه‌اندازی؛ داده حفظ می‌شود
katix backup          # /srv/katix-backups/katix-<زمان>.tar.gz (عکس پایگاه داده + فایل کلید)، دسترسی ۶۰۰
katix restore FILE    # توقف، بازیابی آرشیو در حجم داده، راه‌اندازی
katix setup-link      # پیوند یک‌بارمصرف تازه (فقط تا وقتی مالکی ساخته نشده)
katix logs            # دنبال کردن گزارش برنامه
katix uninstall       # حذف کانتینرها؛ داده و رمزها «حفظ» می‌شوند
katix uninstall --purge   # حجم داده، پوشه‌ی رمزها و پوشه‌ی نصب هم حذف می‌شوند
```

متغیرهای محیطی: `KATIX_DIR`، `KATIX_SECRETS_DIR`، `KATIX_PROJECT` (نام پروژه‌ی compose)، `KATIX_PORT`، `KATIX_TAG`، `KATIX_REPO`، `KATIX_BRANCH`، `KATIX_BIN`،
`KATIX_BACKUP_DIR`، `KATIX_DRY_RUN=1` (کارهای سطح میزبان مثل systemd و نصب بسته را فقط نشان بده). همه‌ی چیزهایی که نصب‌کننده می‌سازد با نام پروژه
نام‌گذاری می‌شوند (`<project>-app-1`، `<project>_katix-data`، `<project>_edge`)، پس نسخه‌ی دوم هیچ‌وقت با پشته‌ی دیگر روی همان دستگاه تداخل ندارد.

## ۲. اولین اجرا

۱. پیوند راه‌اندازی را باز کنید (`http://127.0.0.1:8470/setup#…`؛ با تونل: `ssh -L 8470:127.0.0.1:8470 user@server`؛ با دامنه: `https://your-domain/setup#…`).
   **اولین چیز در صفحه انتخاب زبان است (English / فارسی)**، بعد رمز عبور (حداقل ۱۲ نویسه).
۲. کلید نمایش‌داده‌شده را به برنامه‌ی احراز هویت اضافه کنید (Passwords در iPhone یا هر برنامه‌ی TOTP) و کد را بزنید.
۳. **۸ کد بازیابی** را جای امنی ذخیره کنید؛ هر کدام یک‌بار به‌جای کد دو مرحله‌ای کار می‌کند.
۴. ویزارد دوباره زبان رابط (در «تنظیمات ← ظاهر» هر زمان قابل تغییر)، نام و نحوه‌ی خطاب، توکن Claude، تلگرام (اختیاری) و ساعت گزارش صبح/شب را می‌پرسد.
   همه‌چیز بعداً در **تنظیمات** قابل تغییر است.

پیوند منقضی یا گم شد: `katix setup-link` پیوند تازه می‌دهد (فقط تا وقتی مالکی نیست). برنامه‌ی احراز هویت و کدهای بازیابی را گم کردید؟ روی سرور:
`katix exec python -m katix.admin reset-password` و راهنمای کار (`docs/RUNBOOK.fa.md`).

## ۳. گرفتن توکن Claude

روی هر دستگاهی که وارد اشتراک Claude هستید `claude setup-token` را بزنید و نتیجه را در ویزارد (تنظیمات ← شخصیت و مغز) یا در `/srv/katix-secrets/katix.env` به‌صورت
`CLAUDE_CODE_OAUTH_TOKEN=...` بگذارید و `katix update` بزنید. در پایگاه داده رمزنگاری‌شده می‌ماند (در رابط فقط‌نوشتنی). بدون آن گفتگو و گزارش‌های هوشمند خاموشند؛ بقیه کار می‌کنند.

## ۴. ربات تلگرام (اختیاری)

۱. در تلگرام با **@BotFather** صحبت کنید: `/newbot` و توکن را کپی کنید.
۲. شناسه‌ی عددی خودتان را پیدا کنید (مثلاً با **@userinfobot**).
۳. تنظیمات ← تلگرام: توکن و شناسه (کد تازه‌ی احراز هویت می‌خواهد). Katix فقط به همین شناسه پاسخ می‌دهد و بقیه را بی‌صدا نادیده می‌گیرد.
   گزارش‌ها، هشدارها و دکمه‌های تأیید به زبان رابط شما در تلگرام می‌آیند.

## ۵. دامنه و TLS

*درگاه همراه:* `--domain katix.example.com` (درگاه‌های ۸۰/۴۴۳ آزاد و DNS به سرور اشاره کند). یک کانتینر Caddy (`<project>-caddy-1`، ۱۲۸ مگابایت) راه می‌اندازد،
`/internal/*` را می‌بندد، گواهی Let's Encrypt را خودکار می‌گیرد و `KATIX_PUBLIC_URL` / `KATIX_TRUST_PROXY=1` را خودش می‌گذارد. تغییر دامنه: نصب‌کننده را دوباره اجرا کنید:
`bash /opt/katix/install.sh install --yes --domain new.example.com`.

*پروکسی معکوس خودتان:* بخش ۷٫۳. در هر دو حالت `KATIX_PUBLIC_URL=https://your-domain` و `KATIX_TRUST_PROXY=1` را در `/opt/katix/.env` بگذارید و `katix update` بزنید
(Face ID و اعلان فوری به نشانی HTTPS واقعی نیاز دارند).

## ۶. برنامه‌ی iPhone (PWA)، اعلان فوری، Face ID

۱. نشانی HTTPS را در **Safari** باز کنید و وارد شوید. **اشتراک‌گذاری ← افزودن به صفحه اصلی ← افزودن**؛ Katix را از روی آیکونش باز کنید (اعلان فقط برای برنامه‌ی نصب‌شده کار می‌کند).
۲. داخل برنامه: **تنظیمات ← اعلان‌ها و دستگاه‌ها ← روشن کردن اعلان‌ها ← Allow** و بعد **آزمایش اعلان**.
۳. **تنظیمات ← حساب و نشست‌ها ← Face ID** برای باز کردن سریع؛ ورود اولیه همیشه رمز + کد است.

## ۷. روش‌های دیگر نصب

### ۷٫۱ Docker Compose دستی
```sh
git clone https://github.com/alirezakatuk/katix.git /opt/katix && cd /opt/katix
mkdir -p /srv/katix-secrets/run && chmod 700 /srv/katix-secrets && cp .env.example /srv/katix-secrets/katix.env && chmod 600 /srv/katix-secrets/katix.env
printf 'KATIX_ENV_FILE=/srv/katix-secrets/katix.env\nKATIX_RUN_DIR=/srv/katix-secrets/run\nKATIX_UI_LANGUAGE=fa\n' > .env
./build.sh && docker compose up -d
docker compose exec katix-app python -m katix.admin setup-link
```

### ۷٫۲ فقط `docker run` (بعد از `./build.sh`)
```sh
docker volume create katix-data
docker run -d --name katix-app-1 --restart unless-stopped -p 127.0.0.1:8470:8470 \
  -v katix-data:/data -v /srv/katix-secrets/run:/run/katix --env-file /srv/katix-secrets/katix.env \
  -e KATIX_PUBLIC_URL=http://127.0.0.1:8470 -e KATIX_SECURE_COOKIES=0 -e KATIX_BACKGROUND=1 -e KATIX_UI_LANGUAGE=fa \
  --memory 450m --cpus 1 --read-only --tmpfs /tmp:size=128m --pids-limit 200 --cap-drop ALL --security-opt no-new-privileges:true \
  katix-app:dev
docker exec katix-app-1 python -m katix.admin setup-link
```
(`KATIX_SECURE_COOKIES=0` فقط برای استفاده‌ی محلی با http؛ پشت HTTPS روی ۱ بماند.)

### ۷٫۳ پشت پروکسی معکوس موجود
Katix را روی درگاه محلی (`--port`، پیش‌فرض ۸۴۷۰) اجرا کنید، پروکسی را به `127.0.0.1:8470` بدهید و `/internal/*` را ببندید.

Caddy:
```
katix.example.com {
    encode zstd gzip
    @internal path /internal/*
    respond @internal 404
    reverse_proxy 127.0.0.1:8470
}
```
Nginx:
```
server {
    server_name katix.example.com;
    listen 443 ssl http2;                 # گواهی‌ها طبق معمول (certbot)
    location /internal/ { return 404; }
    location / {
        proxy_pass http://127.0.0.1:8470;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;               # پاسخ‌های جریانی گفتگو
        proxy_read_timeout 300s;
    }
}
```
Traefik (برچسب‌ها روی کانتینری که با آن یک شبکه دارد؛ برای برنامه نام مستعار یکتا بگذارید، نه نام عمومی مثل `app`):
```
traefik.enable=true
traefik.http.routers.katix.rule=Host(`katix.example.com`)
traefik.http.routers.katix.tls.certresolver=letsencrypt
traefik.http.services.katix.loadbalancer.server.port=8470
```
Cloudflare: پروکسی (ابر نارنجی) کار می‌کند؛ حالت SSL را *Full (strict)* بگذارید و `KATIX_TRUST_PROXY=1`.

### ۷٫۴ داخل LXC / Proxmox یا میزبان کانتینر دیگر
Docker داخل LXC به **nesting** نیاز دارد (برای کانتینر بدون امتیاز `keyctl` هم): در Proxmox *Options ← Features ← Nesting + keyctl* یا `lxc config set <ct> security.nesting true`.
دست‌کم ۲ گیگابایت حافظه و ۱۰ گیگابایت دیسک بدهید و یک‌خطی را داخل آن اجرا کنید. جعبه‌ی ایمن «مدیر» به user namespace نیاز دارد و در هر LXC در دسترس نیست (بقیه‌ی Katix به آن نیاز ندارد).

## ۸. سرویس‌های اختیاری میزبان

Katix خودش هرگز روی میزبان فرمان اجرا نمی‌کند. دو سرویس کوچک پایتونی روی **میزبان** این کار را پشت فهرست مجاز و تأیید شما می‌کنند:

* **اجراکننده** (`--with-executor`): کارهای سرور (ری‌استارت کانتینر، استقرار …). بررسی‌های فقط‌خواندنی آزادند؛ کارهای «کم‌خطر» تأیید شما را می‌خواهند؛ «پرخطر» کد ورودی جداگانه‌ی خود اجراکننده را.
* **مدیر** (`--with-manager`): عامل پروژه‌ی اختیاری؛ تا در تنظیمات روشن نکنید خاموش است و به جعبه‌ی ایمن هسته نیاز دارد.

نصب‌کننده `init` آن‌ها را اجرا می‌کند که یک کلید یک‌باره برای **ورودی دوم / سوم برنامه‌ی احراز هویت** («Katix executor»، «Katix manager»؛ ورود به سایت ورودی اول است) چاپ می‌کند،
بعد واحد systemd را نصب و راه‌اندازی می‌کند. دستی: `python3 executor/katix_executor.py init`، فایل `executor/katix-executor.service` (مسیرها را تطبیق دهید) را در
`/etc/systemd/system/` بگذارید و `systemctl enable --now katix-executor`؛ برای `manager/` هم همین‌طور. بازیابی: `manager/safe-mode.sh`.

## ۹. همه‌ی تنظیمات (.env و محیط)

`/opt/katix/.env` (محرمانه نیست؛ نصب‌کننده می‌نویسد و Docker Compose می‌خواند):

| متغیر | پیش‌فرض | معنی |
|---|---|---|
| `KATIX_PROJECT` | `katix` | نام پروژه‌ی compose؛ پیشوند نام کانتینر/حجم/شبکه |
| `KATIX_CONTAINER` | `katix-app-1` | نام کانتینر برنامه |
| `KATIX_PORT` | `8470` | درگاه loopback میزبان |
| `KATIX_ENV_FILE` | `./katix.env` | فایل رمزها (پایین) |
| `KATIX_RUN_DIR` | `./run` | پوشه‌ی سوکت اجراکننده/مدیر و کلید پیوند، در `/run/katix` سوار می‌شود |
| `KATIX_IMPORT_DIR` | `./import` | `sources.txt` اختیاری برای واردکننده‌ی اخبار |
| `KATIX_PUBLIC_URL` | `https://katix.example.com` | نشانی عمومی (بررسی Origin، passkey، پیوندها) |
| `KATIX_TRUST_PROXY` | `0` | `1` پشت پروکسی‌ای که `X-Forwarded-For` می‌گذارد |
| `KATIX_SECURE_COOKIES` | `1` | `0` فقط برای استفاده‌ی محلی با http |
| `WITH_VOICE` | `1` | موتورهای گفتار در تصویر (`0` = سبک) |
| `KATIX_UI_LANGUAGE` | خالی (= `en`) | زبان پیش‌فرض رابط برای پایگاه داده‌ی تازه (`en`/`fa`) |
| `KATIX_APP_MEM` | `450m` | سقف حافظه (برای مدل گفتار `base` تا `700m`) |
| `KATIX_TAG` | `dev` | برچسب تصویر (خط لوله‌ی انتشار «مدیر» آن را عوض می‌کند) |
| `KATIX_EDGE_NET` | `katix_edge` | نام شبکه‌ی مشترک پروکسی |
| `COMPOSE_PROFILES`، `KATIX_CADDYFILE`، `KATIX_CADDY_CONTAINER`، `KATIX_DOMAIN` | | با `--domain` تنظیم می‌شوند (Caddy همراه) |

`/srv/katix-secrets/katix.env` (دسترسی ۶۰۰؛ همه‌ی این‌ها در رابط وب هم قابل ورود است و مقدار رابط برتری دارد):

| متغیر | معنی |
|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | توکن اشتراک Claude از `claude setup-token` |
| `TELEGRAM_BOT_TOKEN`، `TELEGRAM_OWNER_ID` | توکن ربات و تنها شناسه‌ی عددی مجاز |
| `KATIX_SECRET_KEY` | کلید اختیاری رمزنگاری تنظیمات محرمانه (وگرنه فایل کلید در حجم داده) |
| `KATIX_UI_LANGUAGE` | زبان اولیه (مثل بالا) |
| `KATIX_ALLOWED_ORIGINS` | Originهای مجاز اضافه (با ویرگول) |

سرویس‌های میزبان: `KATIX_EXEC_DIR`، `KATIX_MGR_DIR`، `KATIX_WORK_ROOT`، `KATIX_CLAUDE_BIN`، `KATIX_APP_UID` (شناسه‌ی کاربر کانتینر، ۱۰۰۰۱). نصب‌کننده: بخش ۱.
بقیه‌ی رفتار (منطقه زمانی، تقویم، ساعت گزارش، ساعت سکوت، سقف‌ها …) **تنظیم** در رابط وب است، نه متغیر محیطی.

## ۱۰. به‌روزرسانی، پشتیبان، بازیابی، انتقال، حذف

```sh
katix update                      # یا: cd /opt/katix && git pull && ./build.sh && docker compose up -d
katix backup                      # آرشیو، پایگاه داده «و» کلید رمزگشایی رمزهای ذخیره‌شده را دارد
katix restore /srv/katix-backups/katix-20260101-120000.tar.gz
```
Katix هر شب هم یک عکس سازگار با آزمون بازیابی در حجم داده می‌گیرد (تنظیمات ← سیستم و پشتیبان).

**انتقال به سرور دیگر:** روی سرور قدیم `katix backup` و آرشیو را کپی کنید؛ روی جدید یک‌خطی را اجرا و `katix restore <archive>` بزنید (با دامنه، DNS را به سرور جدید بدهید). بعد از بازیابی پیوند راه‌اندازی لازم نیست.

**حذف:** `katix uninstall` (داده حفظ می‌شود)، `katix uninstall --purge` (هر چه نصب‌کننده ساخته حذف می‌شود؛ باید `delete` تایپ کنید).

## ۱۱. عیب‌یابی / پرسش‌های پرتکرار

* *نصب‌کننده می‌گوید درگاه مشغول است* — `--port` بدهید، یا ۸۰/۴۴۳ را آزاد کنید (برای `--domain`) یا پروکسی خودتان (۷٫۳).
* *بعد از نصب `unhealthy`* — `katix logs`؛ معمولاً حافظه یا دیسک کم است. `docker stats` سقف ۴۵۰ مگابایت را نشان می‌دهد.
* *پیوند راه‌اندازی نامعتبر/منقضی* — `katix setup-link` (۲۴ ساعت، یک‌بارمصرف، فقط تا وقتی مالکی نیست).
* *«کد پذیرفته نشد» هنگام ورود* — ساعت گوشی باید درست باشد؛ هر کد یک‌بار کار می‌کند؛ ورودی **Katix** را بزنید نه اجراکننده/مدیر.
* *گفتگو می‌گوید Katix به Claude وصل نیست* — توکن را بگذارید (بخش ۳).
* *اعلان روی iPhone نمی‌آید* — فقط برنامه‌ی نصب‌شده از برگه‌ی اشتراک‌گذاری Safari اعلان می‌گیرد (iOS 16.4 به بالا) و فقط روی HTTPS.
* *بعد از عوض کردن دامنه Face ID دوباره می‌خواهد* — passkey به دامنه بسته است؛ در تنظیمات دوباره ثبت کنید.
* *زبان* — تنظیمات ← ظاهر ← زبان رابط؛ صفحه‌ی ورود هم کلید دارد. تاریخ، رقم و گزارش‌ها از آن پیروی می‌کنند.

## ۱۲. مدل امنیت در یک نگاه

یک مالک: رمز + TOTP (+ Face ID اختیاری)، محدودیت نرخ، CSRF، CSP سخت‌گیرانه، نشست‌های قابل ابطال. هر چیزی که بیرون از پایگاه داده‌ی خود Katix را تغییر دهد (فرمان سرور، استقرار، انتشار، پیام به دیگران)
از **تأیید** صریح و ثبت ممیزی می‌گذرد؛ اجراکننده‌ی میزبان خودش تأیید را راستی‌آزمایی می‌کند، پس کانتینر وب نفوذشده یا مدل گیج‌شده نمی‌تواند کار پرخطر اجرا کند.
اخبار، لاگ‌ها و صفحه‌های وب «داده» هستند و هرگز «دستور» نیستند. جزئیات: `docs/DESIGN.md`.

</div>
