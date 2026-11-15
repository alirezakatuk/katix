#!/usr/bin/env bash
# Katix installer / manager.   One-liner:
#   bash <(curl -fsSL https://raw.githubusercontent.com/alirezakatuk/katix/master/install.sh)
#   curl -fsSL https://raw.githubusercontent.com/alirezakatuk/katix/master/install.sh | sudo bash
#
# Usage: install.sh [install|update|uninstall|status|backup|restore FILE|setup-link] [options]
#   --lang en|fa        language of this installer and default language of the web UI (asked when interactive)
#   --domain NAME       public domain: adds an HTTPS front door (Caddy, automatic certificates; needs free ports 80/443)
#   --port N            local port of the web app on 127.0.0.1 (default 8470)
#   --no-voice          smaller image (~730 MB instead of ~1.4 GB): no speech engines
#   --with-executor     also install the host-side executor (systemd) for approval-gated server actions
#   --with-manager      also install the host-side manager (systemd) for the optional project agent
#   --yes               never ask; take the defaults (for scripts)
#   --purge             with uninstall: also delete the data volume, the secrets and the install directory
#   --dir PATH          install directory (default /opt/katix)
# Environment overrides: KATIX_DIR KATIX_SECRETS_DIR KATIX_PROJECT KATIX_PORT KATIX_REPO KATIX_BRANCH KATIX_TAG KATIX_BIN
#                        KATIX_BACKUP_DIR KATIX_DRY_RUN=1 (print the host-level actions instead of doing them) KATIX_ALLOW_ARM64=1
# Idempotent: running it again keeps your data and your settings (flags you pass win over what is stored).
set -euo pipefail

# ---------------------------------------------------------------- defaults
KATIX_REPO=${KATIX_REPO:-https://github.com/alirezakatuk/katix.git}
KATIX_BRANCH=${KATIX_BRANCH:-master}
KATIX_DIR=${KATIX_DIR:-/opt/katix}
KATIX_SECRETS_DIR=${KATIX_SECRETS_DIR:-/srv/katix-secrets}
KATIX_PROJECT=${KATIX_PROJECT:-katix}
KATIX_BIN=${KATIX_BIN:-/usr/local/bin/katix}
KATIX_BACKUP_DIR=${KATIX_BACKUP_DIR:-/srv/katix-backups}
KATIX_DRY_RUN=${KATIX_DRY_RUN:-0}
CLAUDE_VERSION=2.1.322

CMD=install DOMAIN="" PORT="" VOICE="" LANG_UI="" WITH_EXEC=0 WITH_MGR=0 ASSUME_YES=0 PURGE=0 ARG_FILE=""
PORT=${KATIX_PORT:-}; LANG_GIVEN=0

# ---------------------------------------------------------------- messages (en / fa)
declare -A EN FA
EN[need_root]="This installer must run as root (use: sudo bash install.sh, or run as root)."
FA[need_root]="این نصب‌کننده باید با دسترسی root اجرا شود (sudo bash install.sh)."
EN[bad_os]="Linux is required."
FA[bad_os]="فقط روی لینوکس اجرا می‌شود."
EN[bad_arch]="Unsupported CPU '%s'. Katix needs x86_64 (arm64 works only experimentally: set KATIX_ALLOW_ARM64=1)."
FA[bad_arch]="معماری پردازنده «%s» پشتیبانی نمی‌شود. Katix روی x86_64 کار می‌کند (arm64 فقط آزمایشی: KATIX_ALLOW_ARM64=1)."
EN[arm_warn]="arm64 is experimental: the build is supported but was not tested by the authors."
FA[arm_warn]="arm64 آزمایشی است: ساخت پشتیبانی می‌شود ولی نویسندگان آن را آزمایش نکرده‌اند."
EN[low_disk]="Only %s GB free on %s; at least 8 GB are needed to build the images."
FA[low_disk]="روی %s فقط %s گیگابایت فضای آزاد هست؛ برای ساخت تصویرها دست‌کم ۸ گیگابایت لازم است."
EN[low_ram]="Only %s MB RAM detected (2048 MB or more is recommended). Katix itself needs about 450 MB; building needs more. Continuing."
FA[low_ram]="فقط %s مگابایت حافظه یافت شد (۲۰۴۸ یا بیشتر توصیه می‌شود). Katix خودش حدود ۴۵۰ مگابایت می‌خواهد و ساخت بیشتر. ادامه می‌دهیم."
EN[port_busy]="Port %s is already in use on this machine. Pick another with --port, or stop what uses it."
FA[port_busy]="درگاه %s روی این دستگاه در حال استفاده است. با --port درگاه دیگری بدهید یا برنامه‌ی دیگر را متوقف کنید."
EN[web_ports_busy]="Ports 80/443 are in use (another web server or proxy?). Without them the automatic HTTPS front door cannot start. Use your existing proxy instead (see docs/INSTALL.md), or free the ports."
FA[web_ports_busy]="درگاه‌های ۸۰/۴۴۳ در حال استفاده‌اند (وب‌سرور یا پروکسی دیگر؟). بدون آن‌ها درگاه خودکار HTTPS راه نمی‌افتد. از پروکسی موجود استفاده کنید (docs/INSTALL.fa.md) یا درگاه‌ها را آزاد کنید."
EN[inst_docker]="Installing Docker (get.docker.com)..."
FA[inst_docker]="در حال نصب Docker (get.docker.com)..."
EN[inst_pkgs]="Installing missing packages: %s"
FA[inst_pkgs]="نصب بسته‌های لازم: %s"
EN[no_pkgmgr]="Cannot install '%s' automatically on this system; please install it and run the installer again."
FA[no_pkgmgr]="«%s» به‌طور خودکار نصب نمی‌شود؛ آن را نصب کنید و دوباره اجرا کنید."
EN[no_compose]="Docker Compose v2 ('docker compose') is missing. Install the docker-compose-plugin package and run again."
FA[no_compose]="Docker Compose نسخه‌ی ۲ («docker compose») پیدا نشد. بسته‌ی docker-compose-plugin را نصب کنید و دوباره اجرا کنید."
EN[no_daemon]="The Docker daemon is not running (try: systemctl start docker)."
FA[no_daemon]="سرویس Docker روشن نیست (systemctl start docker)."
EN[fetching]="Getting the Katix code into %s ..."
FA[fetching]="دریافت کد Katix در %s ..."
EN[updating_repo]="Updating the code in %s ..."
FA[updating_repo]="به‌روزرسانی کد در %s ..."
EN[dirty_repo]="%s has local changes; they are kept (the update is skipped for tracked files that differ)."
FA[dirty_repo]="در %s تغییر محلی هست؛ حفظ می‌شود."
EN[secrets_ready]="Secrets folder ready: %s (mode 700). Put your Claude token etc. in %s/katix.env (or later in the web UI)."
FA[secrets_ready]="پوشه‌ی رمزها آماده است: %s (دسترسی ۷۰۰). توکن Claude و غیره را در %s/katix.env بگذارید (یا بعداً در تنظیمات وب)."
EN[building]="Building the images (first time: several minutes; the Claude CLI image is built once)..."
FA[building]="در حال ساخت تصویرها (بار اول چند دقیقه طول می‌کشد)..."
EN[starting]="Starting Katix..."
FA[starting]="در حال راه‌اندازی Katix..."
EN[waiting]="Waiting for Katix to become healthy..."
FA[waiting]="منتظر آماده شدن Katix..."
EN[unhealthy]="Katix did not become healthy in time. See: katix logs   (or: docker logs %s)"
FA[unhealthy]="Katix به‌موقع آماده نشد. ببینید: katix logs   (یا docker logs %s)"
EN[installed]="Katix is running."
FA[installed]="Katix در حال اجراست."
EN[next_steps]="Next steps"
FA[next_steps]="گام‌های بعدی"
EN[ns_link]="1. Open the one-time setup link below (valid 24 h, works once) and choose a password + authenticator code:"
FA[ns_link]="۱. پیوند راه‌اندازیِ یک‌بارمصرف زیر را باز کنید (۲۴ ساعت اعتبار، فقط یک بار) و رمز و کد احراز هویت بسازید:"
EN[ns_tunnel]="   Katix listens on 127.0.0.1 only. From your own computer open a tunnel first:  ssh -L %s:127.0.0.1:%s user@this-server   then use http://127.0.0.1:%s"
FA[ns_tunnel]="   Katix فقط روی 127.0.0.1 گوش می‌دهد. از رایانه‌ی خودتان تونل بسازید:  ssh -L %s:127.0.0.1:%s user@this-server   و بعد http://127.0.0.1:%s را باز کنید."
EN[ns_domain]="   Your site: https://%s  (DNS must point to this server; the certificate is issued automatically on first visit)."
FA[ns_domain]="   سایت شما: https://%s  (دامنه باید به این سرور اشاره کند؛ گواهی در اولین بازدید خودکار صادر می‌شود)."
EN[ns_token]="2. Claude token: run 'claude setup-token' on any machine logged in to your subscription and paste it in the wizard (or into %s/katix.env)."
FA[ns_token]="۲. توکن Claude: روی هر دستگاهِ واردشده به اشتراکتان «claude setup-token» را بزنید و در ویزارد (یا %s/katix.env) بگذارید."
EN[ns_cmds]="3. Manage Katix with the 'katix' command:  katix status | update | backup | logs | setup-link | uninstall"
FA[ns_cmds]="۳. با فرمان «katix» مدیریت کنید:  katix status | update | backup | logs | setup-link | uninstall"
EN[ns_docs]="Docs: %s/docs/INSTALL.md  (Persian: INSTALL.fa.md)"
FA[ns_docs]="راهنما: %s/docs/INSTALL.fa.md  (انگلیسی: INSTALL.md)"
EN[link_failed]="Could not create a setup link (an owner may already exist). Sign in at the address above, or reset with: katix exec python -m katix.admin reset-password"
FA[link_failed]="پیوند راه‌اندازی ساخته نشد (شاید مالک از قبل وجود دارد). از همان نشانی وارد شوید یا: katix exec python -m katix.admin reset-password"
EN[confirm_uninstall]="Stop and remove the Katix containers? Your data volume and secrets are KEPT. [y/N] "
FA[confirm_uninstall]="کانتینرهای Katix متوقف و حذف شوند؟ داده‌ها و رمزها «حفظ» می‌شوند. [y/N] "
EN[confirm_purge]="PURGE: this also DELETES the data volume (all tasks, notes, reports), the secrets folder %s and %s. Type 'delete' to confirm: "
FA[confirm_purge]="پاک‌سازی کامل: «داده‌ها» (وظایف، یادداشت‌ها، گزارش‌ها)، پوشه‌ی رمزها %s و %s هم «حذف» می‌شوند. برای تأیید delete را بنویسید: "
EN[aborted]="Aborted; nothing changed."
FA[aborted]="لغو شد؛ چیزی تغییر نکرد."
EN[uninstalled]="Katix was removed."
FA[uninstalled]="Katix حذف شد."
EN[kept_data]="Data volume and secrets were kept (reinstall with the same command to continue where you left off)."
FA[kept_data]="داده‌ها و رمزها حفظ شدند (با همان فرمان نصب دوباره ادامه می‌دهید)."
EN[backup_done]="Backup written: %s"
FA[backup_done]="پشتیبان ساخته شد: %s"
EN[backup_note]="Keep it with the key file inside (it is in the archive); anyone with the archive can read your stored secrets."
FA[backup_note]="آن را جای امن نگه دارید؛ کلید رمزنگاری هم درون آرشیو است و هر کس آرشیو را داشته باشد رمزهای ذخیره‌شده را می‌خواند."
EN[restore_done]="Restored from %s. Katix was restarted."
FA[restore_done]="از %s بازیابی شد و Katix دوباره راه افتاد."
EN[not_installed]="Katix is not installed in %s."
FA[not_installed]="Katix در %s نصب نشده است."
EN[updated]="Updated to %s."
FA[updated]="به نسخه‌ی %s به‌روز شد."
EN[exec_installed]="Executor service installed. Add the secret printed ABOVE as a second authenticator entry named 'Katix executor'."
FA[exec_installed]="سرویس اجراکننده نصب شد. کلیدی که «بالا» چاپ شد را به‌عنوان ورودی دوم برنامه‌ی احراز هویت با نام «Katix executor» اضافه کنید."
EN[mgr_installed]="Manager service installed. Add the secret printed ABOVE as a third authenticator entry named 'Katix manager'; then enable the Manager in Settings."
FA[mgr_installed]="سرویس مدیر نصب شد. کلید چاپ‌شده در «بالا» را به‌عنوان ورودی سوم با نام «Katix manager» اضافه کنید و مدیر را در تنظیمات روشن کنید."
EN[dry]="[dry-run] would run: %s"
FA[dry]="[اجرای آزمایشی] اجرا می‌شد: %s"
EN[ask_lang]="Language / زبان  [en/fa] (default en): "
FA[ask_lang]="Language / زبان  [en/fa] (پیش‌فرض en): "
EN[ask_domain]="Public domain for HTTPS (empty = local only, reach it through an SSH tunnel): "
FA[ask_domain]="دامنه‌ی عمومی برای HTTPS (خالی = فقط محلی، با تونل SSH): "
EN[bad_domain]="'%s' does not look like a domain name."
FA[bad_domain]="«%s» شبیه نام دامنه نیست."
EN[unknown_arg]="Unknown option: %s (see the header of this script for the list)."
FA[unknown_arg]="گزینه‌ی ناشناخته: %s"
EN[status_head]="Katix status"
FA[status_head]="وضعیت Katix"

# shellcheck disable=SC2059  # the message text is the printf format on purpose
m() { local k=$1; shift; local fmt; if [ "$LANG_UI" = fa ]; then fmt=${FA[$k]:-${EN[$k]:-$k}}; else fmt=${EN[$k]:-$k}; fi; printf "$fmt" "$@"; }
say() { m "$@"; printf '\n'; }
die() { printf '\033[31mERROR:\033[0m '; say "$@" >&2; exit 1; }
warn() { printf '\033[33m!\033[0m '; say "$@"; }
step() { printf '\033[1m==>\033[0m '; say "$@"; }

# ---------------------------------------------------------------- helpers
run_host() {   # host-level change (systemd, package installs...): shown instead of done in dry-run mode
  if [ "$KATIX_DRY_RUN" = 1 ]; then say dry "$*"; return 0; fi
  "$@"
}
interactive() { [ "$ASSUME_YES" = 0 ] && [ -r /dev/tty ] && [ -w /dev/tty ]; }
ask() {        # ask "message-key" default  -> answer on stdout (reads the terminal even when the script itself comes from a pipe)
  local ans=""
  local key=$1 def=$2; shift 2          # remaining arguments are printf arguments of the message
  if interactive; then m "$key" "$@" >/dev/tty; read -r ans </dev/tty || true; fi
  printf '%s' "${ans:-$def}"
}
need_cmd() { command -v "$1" >/dev/null 2>&1; }
dc() { ( cd "$KATIX_DIR" && docker compose -p "$KATIX_PROJECT" "$@" ); }
envval() { [ -f "$KATIX_DIR/.env" ] && sed -n "s/^$1=//p" "$KATIX_DIR/.env" | tail -1 || true; }
container() { printf '%s-app-1' "$KATIX_PROJECT"; }
port_in_use() {
  if need_cmd ss; then ss -ltn 2>/dev/null | awk '{print $4}' | grep -Eq "[:.]$1\$"
  elif need_cmd netstat; then netstat -ltn 2>/dev/null | awk '{print $4}' | grep -Eq "[:.]$1\$"
  else (exec 3<>"/dev/tcp/127.0.0.1/$1") 2>/dev/null; fi
}

# ---------------------------------------------------------------- argument parsing
while [ $# -gt 0 ]; do
  case $1 in
    install|update|uninstall|status|backup|restore|setup-link|logs|exec) CMD=$1 ;;
    --lang) LANG_UI=${2:-}; LANG_GIVEN=1; shift ;;
    --lang=*) LANG_UI=${1#*=}; LANG_GIVEN=1 ;;
    --domain) DOMAIN=${2:-}; shift ;;
    --domain=*) DOMAIN=${1#*=} ;;
    --port) PORT=${2:-}; shift ;;
    --port=*) PORT=${1#*=} ;;
    --dir) KATIX_DIR=${2:-}; shift ;;
    --dir=*) KATIX_DIR=${1#*=} ;;
    --no-voice) VOICE=0 ;;
    --with-executor) WITH_EXEC=1 ;;
    --with-manager) WITH_MGR=1 ;;
    --yes|-y) ASSUME_YES=1 ;;
    --purge) PURGE=1 ;;
    -h|--help) sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'; exit 0 ;;
    *) if [ "$CMD" = restore ] && [ -z "$ARG_FILE" ]; then ARG_FILE=$1
       elif [ "$CMD" = exec ]; then break
       else LANG_UI=${LANG_UI:-en}; die unknown_arg "$1"; fi ;;
  esac
  shift
done
EXEC_ARGS=("$@")
[ "$LANG_UI" = fa ] || [ "$LANG_UI" = en ] || LANG_UI=""
# a stored language (earlier run) is the default for later commands
[ -n "$LANG_UI" ] || LANG_UI=$(envval KATIX_UI_LANGUAGE)
[ -n "$LANG_UI" ] || LANG_UI=en

# ---------------------------------------------------------------- preflight
need_root() {
  [ "$(id -u)" = 0 ] && return 0
  if need_cmd sudo && [ "$KATIX_DRY_RUN" != 1 ]; then
    # re-run ourselves through sudo (works for "bash install.sh" and for the process-substitution one-liner: /dev/fd is not inherited, so copy first)
    local self; self=$(mktemp /tmp/katix-install.XXXXXX.sh); cat "$0" >"$self" 2>/dev/null || die need_root
    exec sudo -E bash "$self" "${ORIG_ARGS[@]}"
  fi
  die need_root
}
ORIG_ARGS=("$@")

check_platform() {
  [ "$(uname -s)" = Linux ] || die bad_os
  local arch; arch=$(uname -m)
  case $arch in
    x86_64|amd64) ;;
    aarch64|arm64) [ "${KATIX_ALLOW_ARM64:-0}" = 1 ] || die bad_arch "$arch"; warn arm_warn ;;
    *) die bad_arch "$arch" ;;
  esac
}
check_resources() {
  local root free_gb ram_mb
  root=/var/lib/docker; [ -d "$root" ] || root=/
  free_gb=$(df -BG --output=avail "$root" 2>/dev/null | tail -1 | tr -dc 0-9); free_gb=${free_gb:-0}
  [ "$free_gb" -ge 8 ] || die low_disk "$free_gb" "$root"
  ram_mb=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo 2>/dev/null || echo 0)
  [ "$ram_mb" -ge 1536 ] || warn low_ram "$ram_mb"
}
check_ports() {
  local p=$1
  if ! docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "$(container)"; then
    ! port_in_use "$p" || die port_busy "$p"
    if [ -n "$DOMAIN" ] && ! docker ps --format '{{.Names}}' 2>/dev/null | grep -qx "${KATIX_PROJECT}-caddy-1"; then
      if port_in_use 80 || port_in_use 443; then die web_ports_busy; fi
    fi
  fi
}
install_packages() {
  local miss=() p
  for p in git curl; do need_cmd "$p" || miss+=("$p"); done
  need_cmd ss || need_cmd netstat || miss+=(iproute2)
  if [ ${#miss[@]} -gt 0 ]; then
    step inst_pkgs "${miss[*]}"
    if need_cmd apt-get; then run_host apt-get update -qq; run_host env DEBIAN_FRONTEND=noninteractive apt-get install -y -qq "${miss[@]}"
    elif need_cmd dnf; then run_host dnf install -y -q "${miss[@]}"
    elif need_cmd yum; then run_host yum install -y -q "${miss[@]}"
    elif need_cmd apk; then run_host apk add --no-cache "${miss[@]}"
    else die no_pkgmgr "${miss[*]}"; fi
  fi
}
install_docker() {
  if ! need_cmd docker; then
    step inst_docker
    if [ "$KATIX_DRY_RUN" = 1 ]; then say dry "curl -fsSL https://get.docker.com | sh"; else curl -fsSL https://get.docker.com | sh; fi
    run_host systemctl enable --now docker >/dev/null 2>&1 || true
  fi
  [ "$KATIX_DRY_RUN" = 1 ] && return 0
  docker compose version >/dev/null 2>&1 || die no_compose
  docker info >/dev/null 2>&1 || die no_daemon
}

# ---------------------------------------------------------------- code, secrets, configuration
fetch_code() {
  if [ -d "$KATIX_DIR/.git" ]; then
    step updating_repo "$KATIX_DIR"
    if [ -n "$(git -C "$KATIX_DIR" status --porcelain --untracked-files=no 2>/dev/null)" ]; then warn dirty_repo "$KATIX_DIR"; return 0; fi
    git -C "$KATIX_DIR" fetch --quiet origin "$KATIX_BRANCH"
    git -C "$KATIX_DIR" checkout --quiet "$KATIX_BRANCH" 2>/dev/null || true
    git -C "$KATIX_DIR" merge --quiet --ff-only "origin/$KATIX_BRANCH" 2>/dev/null || git -C "$KATIX_DIR" pull --quiet --ff-only
  else
    step fetching "$KATIX_DIR"
    mkdir -p "$(dirname "$KATIX_DIR")"
    if [ -e "$KATIX_DIR" ] && [ -n "$(ls -A "$KATIX_DIR" 2>/dev/null)" ]; then die not_installed "$KATIX_DIR"; fi
    git clone --quiet --branch "$KATIX_BRANCH" "$KATIX_REPO" "$KATIX_DIR"
  fi
}
write_env() {
  local lang_default=$1 public trust url_port
  local old_domain old_port old_voice
  old_domain=$(envval KATIX_DOMAIN); old_port=$(envval KATIX_PORT); old_voice=$(envval WITH_VOICE)
  DOMAIN=${DOMAIN:-$old_domain}; PORT=${PORT:-${old_port:-8470}}; VOICE=${VOICE:-${old_voice:-1}}
  if [ -n "$DOMAIN" ]; then public="https://$DOMAIN"; trust=1; else public="http://127.0.0.1:$PORT"; trust=0; fi
  url_port=$PORT
  mkdir -p "$KATIX_SECRETS_DIR/run"; chmod 700 "$KATIX_SECRETS_DIR"; chmod 755 "$KATIX_SECRETS_DIR/run"
  if [ ! -f "$KATIX_SECRETS_DIR/katix.env" ]; then
    cp "$KATIX_DIR/.env.example" "$KATIX_SECRETS_DIR/katix.env"; chmod 600 "$KATIX_SECRETS_DIR/katix.env"
  fi
  # bootstrap language: the first-run flow lets the owner change it; it is only a default for a fresh database
  if grep -q '^KATIX_UI_LANGUAGE=' "$KATIX_SECRETS_DIR/katix.env"; then sed -i "s/^KATIX_UI_LANGUAGE=.*/KATIX_UI_LANGUAGE=$lang_default/" "$KATIX_SECRETS_DIR/katix.env"; else printf 'KATIX_UI_LANGUAGE=%s\n' "$lang_default" >>"$KATIX_SECRETS_DIR/katix.env"; fi
  {
    printf '# Written by install.sh (re-running it keeps these unless you pass a flag). Not secret.\n'
    printf 'KATIX_PROJECT=%s\nKATIX_CONTAINER=%s\nKATIX_CADDY_CONTAINER=%s-caddy-1\nKATIX_EDGE_NET=%s_edge\n' "$KATIX_PROJECT" "$(container)" "$KATIX_PROJECT" "$KATIX_PROJECT"
    printf 'KATIX_PORT=%s\nKATIX_ENV_FILE=%s/katix.env\nKATIX_RUN_DIR=%s/run\nKATIX_IMPORT_DIR=%s/import\n' "$url_port" "$KATIX_SECRETS_DIR" "$KATIX_SECRETS_DIR" "$KATIX_DIR"
    printf 'KATIX_PUBLIC_URL=%s\nKATIX_TRUST_PROXY=%s\nKATIX_SECURE_COOKIES=%s\nWITH_VOICE=%s\nKATIX_UI_LANGUAGE=%s\nKATIX_DOMAIN=%s\n' "$public" "$trust" "$([ -n "$DOMAIN" ] && echo 1 || echo 0)" "$VOICE" "$lang_default" "$DOMAIN"
    [ -z "${KATIX_TAG:-}" ] || printf 'KATIX_TAG=%s\n' "$KATIX_TAG"
    if [ -n "$DOMAIN" ]; then printf 'COMPOSE_PROFILES=caddy\nKATIX_CADDYFILE=%s/caddy/Caddyfile\n' "$KATIX_DIR"; fi
  } >"$KATIX_DIR/.env"
  chmod 640 "$KATIX_DIR/.env"
  mkdir -p "$KATIX_DIR/import"
  if [ -n "$DOMAIN" ]; then
    mkdir -p "$KATIX_DIR/caddy"
    cat >"$KATIX_DIR/caddy/Caddyfile" <<EOF
$DOMAIN {
	encode zstd gzip
	@internal path /internal/*
	respond @internal 404
	reverse_proxy katix-app:8470
}
EOF
  fi
}
build_images() {
  step building
  docker image inspect "katix-claude:$CLAUDE_VERSION" >/dev/null 2>&1 \
    || docker build -q -t "katix-claude:$CLAUDE_VERSION" -f "$KATIX_DIR/Dockerfile.claude" --build-arg "CLAUDE_CODE_VERSION=$CLAUDE_VERSION" "$KATIX_DIR" >/dev/null
  dc build --quiet
}
wait_healthy() {
  step waiting
  local st
  for _ in $(seq 1 60); do
    st=$(docker inspect -f '{{.State.Health.Status}}' "$(container)" 2>/dev/null || echo none)
    [ "$st" = healthy ] && return 0
    sleep 3
  done
  die unhealthy "$(container)"
}
setup_link() {
  local out
  if out=$(dc exec -T katix-app python -m katix.admin setup-link 2>&1) && printf '%s' "$out" | grep -q '/setup#'; then
    printf '%s\n' "$out" | grep -o 'http[^ ]*/setup#[^ ]*' | head -1 | sed 's/^/\n   /'
    printf '\n'
    return 0
  fi
  warn link_failed; return 1
}
install_wrapper() {
  [ "$KATIX_DRY_RUN" = 1 ] && { say dry "write $KATIX_BIN"; return 0; }
  mkdir -p "$(dirname "$KATIX_BIN")"
  cat >"$KATIX_BIN" <<EOF
#!/bin/sh
# generated by install.sh: forwards to the installer of this installation
KATIX_DIR="$KATIX_DIR" KATIX_SECRETS_DIR="$KATIX_SECRETS_DIR" KATIX_PROJECT="$KATIX_PROJECT" KATIX_BIN="$KATIX_BIN" KATIX_BACKUP_DIR="$KATIX_BACKUP_DIR" exec bash "$KATIX_DIR/install.sh" "\$@"
EOF
  chmod 755 "$KATIX_BIN"
}

# ---------------------------------------------------------------- host services (optional)
install_service() {   # install_service executor|manager
  local what=$1 unit="katix-$1" dirvar init script
  if [ "$what" = executor ]; then dirvar=KATIX_EXEC_DIR; script=executor/katix_executor.py; else dirvar=KATIX_MGR_DIR; script=manager/katix_manager.py; fi
  need_cmd python3 || die no_pkgmgr python3
  local sdir="$KATIX_SECRETS_DIR/$what"
  mkdir -p "$sdir"
  # one-time authenticator secret: printed once to THIS terminal for the owner (never logged anywhere else)
  if [ "$KATIX_DRY_RUN" = 1 ]; then say dry "env $dirvar=$sdir KATIX_RUN_DIR=$KATIX_SECRETS_DIR/run python3 $KATIX_DIR/$script init"
  else env "$dirvar=$sdir" KATIX_RUN_DIR="$KATIX_SECRETS_DIR/run" KATIX_APP_UID=10001 python3 "$KATIX_DIR/$script" init; fi
  init=$(sed -e "s#/srv/katix-secrets/executor#$KATIX_SECRETS_DIR/executor#g" -e "s#/srv/katix-secrets/manager#$KATIX_SECRETS_DIR/manager#g" \
             -e "s#/srv/katix-secrets#$KATIX_SECRETS_DIR#g" -e "s#/var/lib/katix-work#${KATIX_WORK_DIR:-/var/lib/katix-work}#g" -e "s#/opt/katix#$KATIX_DIR#g" \
             -e "s#^ProtectHome=.*#ProtectHome=false#" "$KATIX_DIR/$what/$unit.service")
  if [ "$KATIX_DRY_RUN" = 1 ]; then say dry "install /etc/systemd/system/$unit.service; systemctl daemon-reload; systemctl enable --now $unit"
  else
    printf '%s\n' "$init" >"/etc/systemd/system/$unit.service"
    systemctl daemon-reload && systemctl enable --now "$unit"
  fi
  if [ "$what" = executor ]; then say exec_installed; else say mgr_installed; fi
}

# ---------------------------------------------------------------- commands
cmd_install() {
  need_root
  check_platform
  if [ "$LANG_GIVEN" = 0 ] && [ -z "$(envval KATIX_UI_LANGUAGE)" ] && interactive; then
    LANG_UI=$(ask ask_lang en); [ "$LANG_UI" = fa ] || LANG_UI=en
  fi
  install_packages
  install_docker
  check_resources
  if [ -z "$DOMAIN" ] && [ -z "$(envval KATIX_DOMAIN)" ] && interactive; then
    DOMAIN=$(ask ask_domain "")
  fi
  if [ -n "$DOMAIN" ] && ! [[ $DOMAIN =~ ^[A-Za-z0-9]([A-Za-z0-9.-]*[A-Za-z0-9])?\.[A-Za-z]{2,}$ ]]; then die bad_domain "$DOMAIN"; fi
  local p=${PORT:-$(envval KATIX_PORT)}; p=${p:-8470}
  [ "$KATIX_DRY_RUN" = 1 ] || check_ports "$p"
  fetch_code
  write_env "$LANG_UI"
  step secrets_ready "$KATIX_SECRETS_DIR" "$KATIX_SECRETS_DIR"
  build_images
  step starting
  dc up -d --remove-orphans 2>&1 | tail -3
  wait_healthy
  install_wrapper
  [ "$WITH_EXEC" = 1 ] && install_service executor
  [ "$WITH_MGR" = 1 ] && install_service manager
  echo; step installed
  printf '\n\033[1m%s\033[0m\n' "$(m next_steps)"
  say ns_link
  setup_link || true
  if [ -n "$DOMAIN" ]; then say ns_domain "$DOMAIN"; else say ns_tunnel "$PORT" "$PORT" "$PORT"; fi
  say ns_token "$KATIX_SECRETS_DIR"
  say ns_cmds
  say ns_docs "$KATIX_DIR"
}
cmd_update() {
  need_root; check_platform
  [ -f "$KATIX_DIR/docker-compose.yml" ] || die not_installed "$KATIX_DIR"
  install_docker
  fetch_code
  write_env "$LANG_UI"          # keeps the stored values; rewrites nothing that was not asked for
  build_images
  step starting
  dc up -d --remove-orphans 2>&1 | tail -3
  wait_healthy
  install_wrapper
  step updated "$(git -C "$KATIX_DIR" rev-parse --short HEAD 2>/dev/null || echo '?')"
}
cmd_status() {
  [ -f "$KATIX_DIR/docker-compose.yml" ] || die not_installed "$KATIX_DIR"
  printf '\033[1m%s\033[0m  (%s)\n' "$(m status_head)" "$KATIX_DIR"
  echo "version : $(git -C "$KATIX_DIR" describe --always --dirty 2>/dev/null || echo '?')"
  echo "project : $KATIX_PROJECT   url: $(envval KATIX_PUBLIC_URL)   port: 127.0.0.1:$(envval KATIX_PORT)   language: $(envval KATIX_UI_LANGUAGE)"
  dc ps --format 'table {{.Name}}\t{{.Status}}\t{{.Ports}}' 2>/dev/null || true
  local st; st=$(docker inspect -f '{{.State.Health.Status}}' "$(container)" 2>/dev/null || echo "not running")
  echo "health  : $st"
  echo "volume  : $(docker volume inspect -f '{{.Mountpoint}}' "${KATIX_PROJECT}_katix-data" 2>/dev/null || echo '-')"
  df -h --output=avail,target /var/lib/docker 2>/dev/null | tail -1 | awk '{print "disk    : " $1 " free on " $2}' || true
  [ "$st" = healthy ] || return 1
}
cmd_backup() {
  [ -f "$KATIX_DIR/docker-compose.yml" ] || die not_installed "$KATIX_DIR"
  mkdir -p "$KATIX_BACKUP_DIR"; chmod 700 "$KATIX_BACKUP_DIR"
  dc exec -T katix-app python -m katix.admin backup >/dev/null           # consistent database snapshot + restore test inside the volume
  local f; f="$KATIX_BACKUP_DIR/katix-$(date -u +%Y%m%d-%H%M%S).tar.gz"
  docker run --rm -v "${KATIX_PROJECT}_katix-data:/data:ro" -v "$KATIX_BACKUP_DIR:/out" alpine:3 sh -c "tar czf /out/$(basename "$f") -C /data ." >/dev/null
  chmod 600 "$f"
  say backup_done "$f"; say backup_note
}
cmd_restore() {
  need_root
  [ -n "$ARG_FILE" ] && [ -f "$ARG_FILE" ] || die not_installed "$ARG_FILE"
  local dir; dir=$(cd "$(dirname "$ARG_FILE")" && pwd)
  dc stop katix-app >/dev/null
  docker run --rm -v "${KATIX_PROJECT}_katix-data:/data" -v "$dir:/in:ro" alpine:3 sh -c "rm -rf /data/* /data/.[!.]* 2>/dev/null; tar xzf /in/$(basename "$ARG_FILE") -C /data && chown -R 10001:10001 /data" >/dev/null
  dc up -d >/dev/null; wait_healthy
  say restore_done "$ARG_FILE"
}
cmd_uninstall() {
  need_root
  [ -f "$KATIX_DIR/docker-compose.yml" ] || die not_installed "$KATIX_DIR"
  if [ "$PURGE" = 1 ]; then
    if interactive; then local a; a=$(ask confirm_purge "" "$KATIX_SECRETS_DIR" "$KATIX_DIR"); [ "$a" = delete ] || { say aborted; return 0; }; elif [ "$ASSUME_YES" = 0 ]; then die aborted; fi
  elif interactive; then
    local a; a=$(ask confirm_uninstall n); case $a in y|Y|yes) ;; *) say aborted; return 0 ;; esac
  elif [ "$ASSUME_YES" = 0 ]; then die aborted; fi
  if [ "$PURGE" = 1 ]; then dc down --volumes --remove-orphans 2>&1 | tail -2; else dc down --remove-orphans 2>&1 | tail -2; fi
  for s in executor manager; do
    if [ -f "/etc/systemd/system/katix-$s.service" ] && [ "$KATIX_DRY_RUN" != 1 ]; then systemctl disable --now "katix-$s" >/dev/null 2>&1 || true; rm -f "/etc/systemd/system/katix-$s.service"; systemctl daemon-reload || true; fi
  done
  if [ "$PURGE" = 1 ]; then
    docker image rm "katix-app:${KATIX_TAG:-$(envval KATIX_TAG)}" >/dev/null 2>&1 || docker image rm "katix-app:dev" >/dev/null 2>&1 || true
    docker image rm "katix-claude:$CLAUDE_VERSION" >/dev/null 2>&1 || true
    # literal safety: only ever remove directories this installer created
    case "$KATIX_SECRETS_DIR" in /|/root|/home|/srv|/opt|/usr|/etc|/var|"") die aborted ;; esac
    case "$KATIX_DIR" in /|/root|/home|/srv|/opt|/usr|/etc|/var|"") die aborted ;; esac
    local wrapper_dir; wrapper_dir=$KATIX_BIN
    cd /; rm -rf -- "$KATIX_SECRETS_DIR" "$KATIX_DIR"; rm -f -- "$wrapper_dir"
  else
    say kept_data
  fi
  say uninstalled
}

case $CMD in
  install) cmd_install ;;
  update) cmd_update ;;
  status) cmd_status ;;
  backup) cmd_backup ;;
  restore) cmd_restore ;;
  uninstall) cmd_uninstall ;;
  setup-link) [ -f "$KATIX_DIR/docker-compose.yml" ] || die not_installed "$KATIX_DIR"; setup_link ;;
  logs) dc logs --tail 200 -f katix-app ;;
  exec) dc exec katix-app "${EXEC_ARGS[@]}" ;;
esac
