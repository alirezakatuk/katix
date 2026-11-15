# Katix

**English** · [فارسی](README.fa.md)

A private, self-hosted personal AI assistant — "Jarvis for one person". It talks with you by text (web and Telegram) and by voice, keeps your
tasks, notes, goals and reminders, sends a morning brief, a nightly review and a weekly summary, watches your sites and servers, follows the news
you care about, drafts content for your channels, tracks your health routine, and can run server actions **only after you explicitly approve
them**. It runs on your own Linux server and uses your Claude subscription (Claude Code, headless) — **no API key**.

The whole product — website, reports, Telegram messages, push notifications — works in **English and Persian** (Persian = RTL layout, Jalali calendar,
Persian digits, Vazirmatn font). You pick the language on the first screen and can switch it any time.

## Install in one line

```sh
bash <(curl -fsSL https://raw.githubusercontent.com/alirezakatuk/katix/master/install.sh)
```

It installs Docker if needed, builds Katix, starts it on `127.0.0.1:8470` and prints a single-use setup link. Add `--domain katix.example.com` for automatic
HTTPS, `--lang fa` for a Persian installer. Every other way (Docker Compose, plain `docker run`, LXC/Proxmox, behind Nginx/Caddy/Traefik/Cloudflare)
is in **[docs/INSTALL.md](docs/INSTALL.md)**.

## Features

* **Chat** with the real brain (streaming), by text or voice; it creates tasks, notes, goals, reminders and server requests for you.
* **Reports**: morning brief and daily plan, nightly review, weekly summary (Iranian week or Monday-first), at the times you choose.
* **Tasks, notes, goals, reminders** with due dates, priorities, pins and tags; quick capture, offline queue, share-sheet target.
* **Monitoring** on a timer with no model calls: HTTP, TLS certificate expiry, TCP ports, containers, disk, memory, load, new shop orders; alerts with escalation.
* **Servers**: read-only views, logs summarised by the model, and *approval-gated* actions (restart, deploy recipes) through a separate host-side executor.
* **Manager** (optional): a project agent that works in a sandbox; every change to existing things needs an approval card.
* **News** digest from channels and feeds; **content** drafts for Telegram/Instagram — published only after your approval and a second code.
* **Health**: training plan, water, sleep, food, weight, mood, nightly questions.
* **Automations**: "when this happens (and this holds), do that".
* **Voice** in and out on the same machine (Persian speech engines, optional).
* **Installable PWA** for iPhone/Android with push notifications, Face ID unlock, offline queue; dark/light themes, text size, density.
* **Private by design**: one owner (password + authenticator, optional Face ID), CSRF, strict CSP, audit log with a hash chain, emergency stop button.

## Screenshots

Taken with WebKit (the iPhone engine) against fictional demo data. The full set (both languages) is in [docs/screenshots](docs/screenshots).

First-run flow (language first, then password → authenticator → recovery codes → wizard):

| Setup | Authenticator | Recovery codes | Wizard |
|---|---|---|---|
| <img src="docs/screenshots/en/setup-1-password-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/setup-2-authenticator-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/setup-3-recovery-codes-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/wizard-1-you-iphone-dark.png" width="150"> |

| | iPhone dark | iPhone light | Desktop |
|---|---|---|---|
| Sign in | <img src="docs/screenshots/en/login-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/login-iphone-light.png" width="150"> | <img src="docs/screenshots/en/login-desktop-dark.png" width="260"> |
| Today | <img src="docs/screenshots/en/today-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/today-iphone-light.png" width="150"> | <img src="docs/screenshots/en/today-desktop-dark.png" width="260"> |
| Chat | <img src="docs/screenshots/en/chat-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/chat-iphone-light.png" width="150"> | <img src="docs/screenshots/en/chat-desktop-dark.png" width="260"> |
| Tasks | <img src="docs/screenshots/en/tasks-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/tasks-iphone-light.png" width="150"> | <img src="docs/screenshots/en/tasks-desktop-dark.png" width="260"> |
| Notes | <img src="docs/screenshots/en/notes-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/notes-iphone-light.png" width="150"> | <img src="docs/screenshots/en/notes-desktop-dark.png" width="260"> |
| Goals | <img src="docs/screenshots/en/goals-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/goals-iphone-light.png" width="150"> | <img src="docs/screenshots/en/goals-desktop-dark.png" width="260"> |
| Health | <img src="docs/screenshots/en/health-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/health-iphone-light.png" width="150"> | <img src="docs/screenshots/en/health-desktop-dark.png" width="260"> |
| Monitoring | <img src="docs/screenshots/en/monitor-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/monitor-iphone-light.png" width="150"> | <img src="docs/screenshots/en/monitor-desktop-dark.png" width="260"> |
| Servers | <img src="docs/screenshots/en/servers-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/servers-iphone-light.png" width="150"> | <img src="docs/screenshots/en/servers-desktop-dark.png" width="260"> |
| Approvals | <img src="docs/screenshots/en/approvals-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/approvals-iphone-light.png" width="150"> | <img src="docs/screenshots/en/approvals-desktop-dark.png" width="260"> |
| Manager | <img src="docs/screenshots/en/manager-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/manager-iphone-light.png" width="150"> | <img src="docs/screenshots/en/manager-desktop-dark.png" width="260"> |
| News | <img src="docs/screenshots/en/news-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/news-iphone-light.png" width="150"> | <img src="docs/screenshots/en/news-desktop-dark.png" width="260"> |
| Content | <img src="docs/screenshots/en/content-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/content-iphone-light.png" width="150"> | <img src="docs/screenshots/en/content-desktop-dark.png" width="260"> |
| Reports | <img src="docs/screenshots/en/reports-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/reports-iphone-light.png" width="150"> | <img src="docs/screenshots/en/reports-desktop-dark.png" width="260"> |
| Automations | <img src="docs/screenshots/en/automations-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/automations-iphone-light.png" width="150"> | <img src="docs/screenshots/en/automations-desktop-dark.png" width="260"> |
| Settings | <img src="docs/screenshots/en/settings-owner-iphone-dark.png" width="150"> | <img src="docs/screenshots/en/settings-owner-iphone-light.png" width="150"> | <img src="docs/screenshots/en/settings-owner-desktop-dark.png" width="260"> |

## Requirements

Linux server (x86_64; arm64 experimental), 2 vCPU / 2 GB RAM (the app container is capped at 450 MB; the whole stack stays under ~900 MB),
8 GB free disk for the first build, Docker (installed for you), outbound HTTPS, root/sudo, a Claude subscription. A domain is optional.

## First run

1. Open the setup link the installer printed. **Choose the language first**, then a password (12+ characters).
2. Add the key to an authenticator app and type the code; save the 8 recovery codes.
3. Answer the wizard (name, form of address, Claude token, optional Telegram, report times). Everything is editable later in Settings.
4. Claude token: run `claude setup-token` on any machine signed in to your subscription. Telegram: create a bot with @BotFather and give Katix your numeric id.
5. On iPhone: open the HTTPS address in Safari → Share → Add to Home Screen → enable notifications inside the app.

Details, domain/TLS, optional executor and manager, **all `.env` variables**, update / backup / restore / move / uninstall one-liners, troubleshooting and the security
model: **[docs/INSTALL.md](docs/INSTALL.md)**. Persian: [docs/INSTALL.fa.md](docs/INSTALL.fa.md). Day-to-day use: [docs/RUNBOOK.md](docs/RUNBOOK.md).

## Update, backup, uninstall

```sh
katix update        # pull + rebuild + restart, data kept
katix backup        # database snapshot + key file → /srv/katix-backups/…tar.gz
katix uninstall     # remove containers (data kept);  katix uninstall --purge  deletes everything
```

## How it is built (short)

One small FastAPI app (SQLite, no-build vanilla-JS frontend) in a memory-capped, read-only container. The "brain" is the `claude` CLI run headless with a per-call
model/budget policy. Anything that changes something outside Katix's own database goes through an explicit owner approval with an audit trail, enforced by a separate
host-side executor (allow-list, risk levels, approval tokens it verifies itself). Untrusted text (news, logs, web pages) is data and never reaches a tool-enabled call.
Bilingual UI: `js/i18n.js` + `js/locales/{fa,en}.json` in the browser, `katix/i18n.py` + `locales/en.json` on the server. See `docs/DESIGN.md`, `docs/DECISIONS.md`, `docs/SECURITY-REVIEW-2.md`.

## Development and tests

```sh
./run-tests.sh                 # unit/integration tests in a throwaway container (incl. i18n parity and static scans)
./e2e.sh                       # end-to-end against a fresh stack with a fake brain and fake Telegram
./demo.sh up                   # demo stack on 127.0.0.1:8471 (DEMO_LANG=en for English demo data)
./i18n-qa.sh                   # WebKit: language switching + rtl/ltr layout on iPhone and desktop widths
./keyboard-qa.sh ./dialogs-qa.sh ./sections-qa.sh ...   # other WebKit UI checks
./shots.sh                     # screenshots in both languages → docs/screenshots/{en,fa}/
tests/install-test.sh          # installer end to end (own project/port/volume; production untouched)
```

Licence: see the repository.
