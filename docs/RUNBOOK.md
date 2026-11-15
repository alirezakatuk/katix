# Katix runbook (for the owner)

[فارسی](RUNBOOK.fa.md) · install and all settings: [INSTALL.md](INSTALL.md)

## 1. iPhone: install and push notifications
1. Open the HTTPS address in **Safari**, sign in (password + code).
2. **Share → Add to Home Screen → Add.** From now on open Katix from its icon (push only works for the installed app, iOS 16.4+).
3. Inside: **Settings → Notifications & devices → Turn on notifications → Allow**, then **Test notification**.
If nothing arrives: iPhone Settings → Notifications → Katix on; Focus/Do Not Disturb off; the app opened from the home-screen icon.
iOS limits: no buttons inside notifications (opening one opens the right page); no push without the home-screen app; approving a risky server action always happens inside the app.
Android: Chrome menu → *Install app*, then step 3.

## 2. Face ID for quick unlock
Settings → Account & sessions → Face ID → Add. The first sign-in is always password + code; Face ID only unlocks and confirms sensitive changes. Passkeys are bound to the domain.

## 3. Notifications
Route each kind (reminder, report, alert, approval, order, info) to web / push / Telegram in Settings → Notifications. A notification that reached the phone is not repeated on Telegram
("don't ring twice"); critical alerts escalate to Telegram after a delay. Quiet hours hold ordinary notifications; critical alerts pass. "Hide details on the lock screen" shows a generic text.
**Emergency mode** (red button in Security) stops all automatic model calls, outgoing notifications and Manager jobs at once; turning it off needs a code.

## 4. Backup and restore
Nightly automatic snapshot with a restore test (Settings → System & backup). Manual: `katix backup` (archive = database + the key that decrypts stored secrets). Restore: `katix restore FILE`.
Offline restore of one snapshot: `docker compose stop katix-app && docker compose run --rm katix-app python -m katix.admin restore /data/backups/<file>`.

## 5. Something is wrong
* `katix status`, `katix logs`, `docker compose ps`.
* Katix listens on `127.0.0.1` (and the edge network); public access only through your proxy.
* "Executor unavailable": check `systemctl status katix-executor`. Manager greyed out: `katix-manager` not running or the module is off.
* After an update the site does not come up: `manager/safe-mode.sh --list`, then `./manager/safe-mode.sh <version>` (previous image, Manager disabled).
* Sign-in "code not accepted": phone clock on automatic; each code works once; use the **Katix** entry (not executor/manager).
* Offline phone: quick captures are queued and sent when the connection returns.

## 6. The Manager (optional project agent)
Off by default (Settings → Modules). Setup once on the server: `python3 manager/katix_manager.py init` → add the printed key as a THIRD authenticator entry "Katix manager", install
`manager/katix-manager.service`, enable the module. In the Manager page tap *Confirm identity* and give the manager code (valid for the configured time), then write a job.
It works autonomously on Katix itself and new projects (under `/srv/katix-projects`); for anything existing on the server it only reads and proposes — each change is an approval card.
Always forbidden: deleting volumes/databases/backups, `rm -rf` outside its workspace, force-push, touching its own audit/authentication/scope. Scope changes need a fresh manager code.
Every job runs in a kernel sandbox (read-only filesystem except its workspace, secrets hidden, its own network namespace with a filtering proxy to public internet only).
Free memory below the threshold refuses new jobs.

## 7. Second and third authenticator entries
Settings → Account & sessions → "The second and third entries": one key for approving risky server actions ("Katix executor"), one for the Manager ("Katix manager"). Each key is shown **once**; if you missed it,
the server administrator runs `enroll-reset` on the host.

## 8. Language
Settings → Appearance → Interface language (English / فارسی). Dates, digits, reports, Telegram messages and notifications follow it; calendar, week start and reply language can be overridden separately.
