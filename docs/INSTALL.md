# Installing Katix

[فارسی](INSTALL.fa.md) · [README](../README.md)

Katix is one small web app (FastAPI + SQLite, no front-end build) in a memory-capped Docker container. It binds to `127.0.0.1` only; you
decide how it becomes reachable (SSH tunnel, the bundled HTTPS front door, or your own reverse proxy).

**Requirements:** a Linux server (x86_64; arm64 is experimental), 2 vCPU / 2 GB RAM (the app is capped at 450 MB), 8 GB free disk for the
first build, outbound HTTPS, root/sudo, and a Claude subscription (Katix uses Claude Code on your subscription — no API key).

## 1. The one-liner (recommended)

```sh
bash <(curl -fsSL https://raw.githubusercontent.com/alirezakatuk/katix/master/install.sh)
# or, non-interactively:
curl -fsSL https://raw.githubusercontent.com/alirezakatuk/katix/master/install.sh | sudo bash -s -- --yes --lang en --domain katix.example.com
```

It checks the machine (root, Linux, CPU, disk, RAM, ports), installs Docker/git/curl if missing, clones the code to `/opt/katix`, keeps
secrets in `/srv/katix-secrets` (mode 700, files 600), writes `.env`, builds, starts, waits until healthy, and prints a **single-use
setup link** plus next steps — in the language you chose. It is idempotent: run it again any time; your data and settings are kept.

| Option | Meaning |
|---|---|
| `--lang en\|fa` | language of the installer and default language of the web UI (asked when interactive) |
| `--domain katix.example.com` | adds the bundled Caddy front door with automatic HTTPS (ports 80/443 must be free; DNS must already point here). Without it Katix stays on `127.0.0.1:8470` |
| `--port N` | local port (default 8470) |
| `--no-voice` | image of ~730 MB instead of ~1.4 GB (no speech engines) |
| `--with-executor` | install the host-side executor service (approval-gated server actions) |
| `--with-manager` | install the host-side manager service (optional project agent) |
| `--yes` | never ask, take defaults |
| `--dir PATH` | install directory (default `/opt/katix`) |

Sub-commands (also available as the `katix` command the installer puts in `/usr/local/bin`):

```sh
katix status          # containers, health, URL, volume, disk
katix update          # git pull + rebuild + restart; data kept
katix backup          # /srv/katix-backups/katix-<time>.tar.gz (database snapshot + key file), mode 600
katix restore FILE    # stop, restore the archive into the data volume, start
katix setup-link      # a new single-use link (only while no owner exists)
katix logs            # follow the app log
katix uninstall       # remove containers; data and secrets are KEPT
katix uninstall --purge   # also delete the data volume, the secrets folder, the install directory
```

Environment overrides: `KATIX_DIR`, `KATIX_SECRETS_DIR`, `KATIX_PROJECT` (compose project name), `KATIX_PORT`, `KATIX_TAG` (image tag),
`KATIX_REPO`, `KATIX_BRANCH`, `KATIX_BIN`, `KATIX_BACKUP_DIR`, `KATIX_DRY_RUN=1` (print host-level actions such as systemd/package installs instead of doing them).
Everything the installer creates is named after the project (`<project>-app-1`, `<project>_katix-data`, `<project>_edge`), so a second copy
never collides with another stack on the same machine.

## 2. First run

1. Open the setup link (`http://127.0.0.1:8470/setup#…` — through an SSH tunnel: `ssh -L 8470:127.0.0.1:8470 user@server`; with a domain:
   `https://your-domain/setup#…`). **The first thing on the page is the language (English / فارسی)**, then choose a password (12+ characters).
2. Add the displayed key to an authenticator app (Passwords on iPhone, any TOTP app) and type the code.
3. Save the 8 **recovery codes** somewhere safe. Each works once instead of the code.
4. The wizard asks for the interface language again (changeable any time in Settings → Appearance), your name and form of address,
   the Claude token, optional Telegram details and the morning/night report times. Everything is editable later in **Settings**.

If the link expired or was lost: `katix setup-link` prints a new one (works only while no owner exists). Lost the authenticator and the
recovery codes? On the server: `katix exec python -m katix.admin reset-password` and see [RUNBOOK.md](RUNBOOK.md).

## 3. Getting the Claude token

On any machine where you are signed in to your Claude subscription run `claude setup-token` and paste the result into the wizard
(Settings → Personality & brain), or into `/srv/katix-secrets/katix.env` as `CLAUDE_CODE_OAUTH_TOKEN=...` followed by `katix update`.
It is stored encrypted in the database (write-only in the UI). Without it chat and the smart reports are off; everything else works.

## 4. Telegram bot (optional)

1. In Telegram talk to **@BotFather**: `/newbot`, copy the token.
2. Find your numeric user id (e.g. **@userinfobot**).
3. Settings → Telegram: token and id (needs a fresh authenticator code). Katix answers **only** that id and ignores everyone else silently.
   Reports, alerts and approval buttons then arrive in Telegram in your interface language.

## 5. Domain and TLS

*Bundled front door:* `--domain katix.example.com` (needs ports 80/443 free and DNS pointing at the server). It starts a Caddy container
(`<project>-caddy-1`, 128 MB, no capabilities except binding low ports), blocks `/internal/*`, gets Let's Encrypt certificates automatically and
sets `KATIX_PUBLIC_URL` / `KATIX_TRUST_PROXY=1` for you. Add or change the domain later by running the installer again:
`bash /opt/katix/install.sh install --yes --domain new.example.com`.

*Your own reverse proxy* (see §7.3). Either way set `KATIX_PUBLIC_URL=https://your-domain` and `KATIX_TRUST_PROXY=1` in `/opt/katix/.env` and run `katix update`
(rate limiting then sees real client IPs; Face ID and push need the real HTTPS origin).

## 6. iPhone app (PWA), push notifications, Face ID

1. Open the HTTPS address in **Safari** and sign in. Tap **Share → Add to Home Screen → Add**; open Katix from its icon (push only works for the installed app).
2. Inside: **Settings → Notifications & devices → Turn on notifications → Allow**, then **Test notification**.
3. **Settings → Account & sessions → Face ID** unlocks the app quickly; the first sign-in is always password + code.

## 7. Other ways to install

### 7.1 Docker Compose by hand
```sh
git clone https://github.com/alirezakatuk/katix.git /opt/katix && cd /opt/katix
mkdir -p /srv/katix-secrets/run && chmod 700 /srv/katix-secrets && cp .env.example /srv/katix-secrets/katix.env && chmod 600 /srv/katix-secrets/katix.env
printf 'KATIX_ENV_FILE=/srv/katix-secrets/katix.env\nKATIX_RUN_DIR=/srv/katix-secrets/run\nKATIX_UI_LANGUAGE=en\n' > .env
./build.sh && docker compose up -d
docker compose exec katix-app python -m katix.admin setup-link
```

### 7.2 Plain `docker run` (after `./build.sh`)
```sh
docker volume create katix-data
docker run -d --name katix-app-1 --restart unless-stopped -p 127.0.0.1:8470:8470 \
  -v katix-data:/data -v /srv/katix-secrets/run:/run/katix --env-file /srv/katix-secrets/katix.env \
  -e KATIX_PUBLIC_URL=http://127.0.0.1:8470 -e KATIX_SECURE_COOKIES=0 -e KATIX_BACKGROUND=1 -e KATIX_UI_LANGUAGE=en \
  --memory 450m --cpus 1 --read-only --tmpfs /tmp:size=128m --pids-limit 200 --cap-drop ALL --security-opt no-new-privileges:true \
  katix-app:dev
docker exec katix-app-1 python -m katix.admin setup-link
```
(`KATIX_SECURE_COOKIES=0` only for plain-http local use; leave it at 1 behind HTTPS.)

### 7.3 Behind an existing reverse proxy
Run Katix on its loopback port (`--port`, default 8470) and proxy to `127.0.0.1:8470`; block `/internal/*`.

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
    listen 443 ssl http2;                 # certificates as usual (certbot)
    location /internal/ { return 404; }
    location / {
        proxy_pass http://127.0.0.1:8470;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_buffering off;               # streaming chat answers
        proxy_read_timeout 300s;
    }
}
```
Traefik (labels on a container that shares a network with it; give the app a unique network alias, never a generic one such as `app`):
```
traefik.enable=true
traefik.http.routers.katix.rule=Host(`katix.example.com`)
traefik.http.routers.katix.tls.certresolver=letsencrypt
traefik.http.services.katix.loadbalancer.server.port=8470
```
Cloudflare: proxying (orange cloud) works; keep SSL mode *Full (strict)*, and WebSockets/streaming are not required. Set `KATIX_TRUST_PROXY=1`.

### 7.4 Inside LXC / Proxmox / another container host
Docker inside an LXC container needs **nesting** (and for unprivileged containers `keyctl`): in Proxmox *Options → Features → Nesting + keyctl*,
or `lxc config set <ct> security.nesting true`. Give the container ≥ 2 GB RAM and 10 GB disk; run the one-liner inside it. The Manager's
sandbox needs user namespaces and is not available in every LXC setup (the rest of Katix does not need it).

## 8. Optional host services

Katix never runs host commands itself. Two small stdlib-only Python services on the **host** do, behind allow-lists and your approvals:

* **Executor** (`--with-executor`): server actions (restart a container, deploy a recipe …). Read-only checks run freely; "low" actions need your tap;
  "risky" ones need a code from the executor's own authenticator entry.
* **Manager** (`--with-manager`): the optional project agent. Off in Settings until you switch it on; needs a kernel sandbox, checked at start.

The installer runs their `init`, which prints a one-time secret for a **second / third authenticator entry** ("Katix executor", "Katix manager";
the website sign-in is the first), installs the systemd unit and starts it. By hand: `python3 executor/katix_executor.py init`, copy
`executor/katix-executor.service` (paths adapted) to `/etc/systemd/system/`, `systemctl enable --now katix-executor`; same for `manager/`. Recovery: `manager/safe-mode.sh`.

## 9. All settings (.env and environment)

`/opt/katix/.env` (not secret; written by the installer, read by Docker Compose):

| Variable | Default | Meaning |
|---|---|---|
| `KATIX_PROJECT` | `katix` | Compose project name; prefixes container/volume/network names |
| `KATIX_CONTAINER` | `katix-app-1` | app container name |
| `KATIX_PORT` | `8470` | host loopback port |
| `KATIX_ENV_FILE` | `./katix.env` | secrets file (below) |
| `KATIX_RUN_DIR` | `./run` | folder holding the executor/manager sockets and link keys, mounted at `/run/katix` |
| `KATIX_IMPORT_DIR` | `./import` | optional `sources.txt` for the news importer |
| `KATIX_PUBLIC_URL` | `https://katix.example.com` | public origin (Origin checks, passkeys, links) |
| `KATIX_TRUST_PROXY` | `0` | `1` behind a proxy that sets `X-Forwarded-For` |
| `KATIX_SECURE_COOKIES` | `1` | `0` only for plain-http local use |
| `WITH_VOICE` | `1` | build speech engines into the image (`0` = lean) |
| `KATIX_UI_LANGUAGE` | empty (= `en`) | default UI language of a fresh database (`en`/`fa`) |
| `KATIX_APP_MEM` | `450m` | memory cap (raise to `700m` for the `base` speech model) |
| `KATIX_TAG` | `dev` | image tag (the Manager's release pipeline switches it) |
| `KATIX_EDGE_NET` | `katix_edge` | name of the shared proxy network |
| `COMPOSE_PROFILES`, `KATIX_CADDYFILE`, `KATIX_CADDY_CONTAINER`, `KATIX_DOMAIN` | | set by `--domain` (bundled Caddy) |

`/srv/katix-secrets/katix.env` (mode 600; everything here can also be entered in the web UI, which wins):

| Variable | Meaning |
|---|---|
| `CLAUDE_CODE_OAUTH_TOKEN` | Claude subscription token from `claude setup-token` |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_OWNER_ID` | Telegram bot token and the single allowed numeric user id |
| `KATIX_SECRET_KEY` | optional key for encrypting secret settings (otherwise a key file in the data volume) |
| `KATIX_UI_LANGUAGE` | bootstrap language (same as above) |
| `KATIX_ALLOWED_ORIGINS` | extra allowed Origins (comma separated) |

Host services: `KATIX_EXEC_DIR`, `KATIX_MGR_DIR`, `KATIX_WORK_ROOT`, `KATIX_CLAUDE_BIN`, `KATIX_APP_UID` (uid of the container user, 10001). Installer: see §1.
Everything else about behaviour (timezone, calendar, report times, quiet hours, limits …) is a **setting** in the web UI, not an environment variable.

## 10. Update, backup, restore, move, uninstall

```sh
katix update                      # or: cd /opt/katix && git pull && ./build.sh && docker compose up -d
katix backup                      # the archive contains the database AND the key that decrypts stored secrets
katix restore /srv/katix-backups/katix-20260101-120000.tar.gz
```
Katix also makes a nightly consistent snapshot with a restore test inside the data volume (Settings → System & backup).

**Move to another server:** on the old one `katix backup` and copy the archive; on the new one run the one-liner, then `katix restore <archive>`
(and, if you use a domain, point DNS at the new server). The setup link is not needed after a restore.

**Uninstall:** `katix uninstall` (keeps data), `katix uninstall --purge` (deletes everything the installer created; asks you to type `delete`).

## 11. Troubleshooting / FAQ

* *The installer says a port is busy* — pick `--port`, or free 80/443 (for `--domain`) or use your own proxy (§7.3).
* *`unhealthy` after install* — `katix logs`; most often too little memory/disk. `docker stats` shows the 450 MB cap.
* *Setup link says invalid/expired* — `katix setup-link` (valid 24 h, single use, only while no owner exists).
* *"Code not accepted" at sign-in* — the phone clock must be correct; a code works once; type the **Katix** entry, not the executor/manager ones.
* *Chat says Katix is not connected to Claude* — add the token (§3).
* *No push on iPhone* — only the app installed from Safari's Share sheet gets push (iOS 16.4+), over HTTPS.
* *Face ID asks to enroll again after moving domains* — passkeys are bound to the domain; register again in Settings.
* *Language* — Settings → Appearance → Interface language; the login screen also has a switch. Dates, digits and reports follow it.

## 12. Security model in short

Single owner: password + TOTP (+ optional Face ID), rate limiting, CSRF, strict CSP, sessions revocable. Anything that changes something outside
Katix's own database (server commands, deploys, publishing, messages to others) goes through an explicit **approval** with an audit log; the
host-side executor verifies the approval itself, so a compromised web container or a confused model cannot run a risky action. News, logs and web
pages are treated as data, never as instructions. Details: `docs/DESIGN.md`.
