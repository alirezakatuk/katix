# Katix — Design

## 1. Overview

```
 Owner ── browser (PWA, Persian RTL) ──┐
 Owner ── Telegram (allow-listed id) ──┤
                                       ▼
        ┌────────────── katix-app container (127.0.0.1:8470, 450 MB cap) ───────────┐
        │ FastAPI: auth, REST+SSE API, static PWA                                     │
        │ Telegram poller   Scheduler (timer loop)   Monitor checks (plain code)      │
        │ Brain (claude -p subprocess, 1 at a time)  SQLite (/data/katix.db)          │
        └───────────────┬─────────────────────────────────────────────────────────────┘
                        │ unix socket (only thing shared with the host)
                        ▼
        katix-executor (host process, own user-level code, allow-list, approvals, audit)
                        │
                        ▼  docker ps / logs / restart / deploy script ... (read-only by default)
```

Everything user-visible is Persian; code, commits, docs are English.

## 2. Components and layout

```
app/katix/            python package
  api/                routers: auth, chat, tasks, notes, goals, reports, monitor, approvals, settings
  core/               config, db, security, jalali, clock
  brain/              Brain interface, ClaudeCliBrain, FakeBrain, tool bridge, context builder
  modules/            tasks, notes, goals, reminders, reports, monitor, news, content, health
  integrations/       telegram, executor client, orders source (read-only), rss
  web/                static PWA
executor/             host-side executor (single file + allow-list actions)
tests/                unit + e2e
migrations/           001_*.sql ...
```

## 3. Data model (SQLite)

- `owner(id=1, pw_hash, totp_secret_enc, created_at)`; `sessions(id, token_hash, csrf, created, expires, ua)`.
- `conversations(id, title, channel)`, `messages(id, conv_id, role, content, tool_calls_json, created_at)`.
- `tasks(id, title, notes, due_at, priority, status, goal_id, recurrence, done_at)`.
- `notes(id, title, body, tags, created_at, updated_at)` with FTS5 index.
- `goals(id, title, description, target_date, status, progress)`; `goal_checkins`.
- `reminders(id, text, fire_at, repeat_rule, sent_at)`.
- `reports(id, kind[morning|night|weekly], period_start, body_md, created_at, delivered_at)`.
- `checks(id, name, kind, target, interval_s, params_json, enabled)`, `check_results(check_id, ts, ok, detail)`,
  `alerts(id, check_id, opened_at, resolved_at, notified_at, summary)`.
- `approvals(id, action, params_json, risk, status[pending|approved|denied|expired|executed|failed], created_by,
  created_at, decided_at, decided_via, result)`; `audit_log(id, ts, actor, event, detail_json)` (append-only, hash chain).
- `sources(id, kind[rss|telegram_public|url], url, title)`, `news_items(id, source_id, url, title, body, fetched, summary)`.
- `content_drafts(id, channel[telegram|instagram], body, media, status[draft|approved|published], approval_id)`.
- `health_logs(id, day, kind[workout|meal|sleep|water|weight], value_json)`, `health_plan`.
- `settings(key, value)` (timezone, report times, quiet hours, cost budgets).
- All timestamps UTC; display conversion at the edge.

## 4. Auth and web security

- Single account created by a one-time CLI command (`katix-admin init`), never by a public signup route.
- Password: argon2id. TOTP (RFC 6238) required on login. Failed-login rate limit + exponential lockout per IP and global.
- Session: random 256-bit token in `HttpOnly; Secure; SameSite=Strict` cookie, hash stored in DB, 14-day sliding expiry,
  revocable. CSRF: per-session token required in `X-CSRF` header for every non-GET; Origin header must match.
- Strict CSP (no inline script), `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`.
- Bound to 127.0.0.1 only; TLS comes from the bundled Caddy profile or your own reverse proxy (docs/INSTALL.md).
- Telegram: the update's `from.id` must equal the configured owner id, else dropped with no reply and no log of content.

## 5. Safety / approval model (core)

Risk levels, assigned by the **executor's allow-list**, never by the model:

| level | meaning | examples | gate |
|-------|---------|----------|------|
| read  | no state change | `docker ps`, `df`, `free`, `journalctl` tail, `docker logs`, cert expiry | runs freely |
| low   | reversible, local, own project | restart a *Katix* container, rotate Katix logs | owner approval (tap) |
| risky | affects other services / deploys | restart any other container, deploy project, `systemctl restart X` | owner approval + TOTP code |

Flow:
1. Brain (or UI) calls tool `propose_action(action, params)`. The app validates it against the schema and inserts an
   `approvals` row `pending`, and notifies the owner (web + Telegram button) with the exact human-readable command.
2. Only the owner can approve: web (session + CSRF) or Telegram (allow-listed id, inline button with random callback id).
   For `risky`, the owner must also type the current TOTP code.
3. The app sends the executor `{approval_id, action, params, decision_proof}`. The executor holds its **own** copy of the
   rules: it recomputes the risk level from its allow-list, and for `low`/`risky` requires that (a) the approval id was
   registered with the executor at proposal time with the same action+params hash, (b) the proof is valid: for risky a
   TOTP code verified by the executor against a secret the web container never sees; for low an HMAC attestation by the app (link key). The executor's TOTP secret is SEPARATE from the web login's TOTP, so even a
   fully compromised web app cannot mint a risky approval.
4. Single use: an approval is consumed on execution; expires after 10 minutes; params are hash-bound.
5. Every step is written to `audit_log` (and the executor keeps its own append-only log file) with a hash chain.
6. The model never sees the means to approve. Tools available to the model: read-only tools + `propose_action`.

Threat note: a fully compromised app container can ask the executor to *register* proposals, but cannot produce a valid
TOTP for a risky action without the owner typing one, and each TOTP step is accepted once, bound to one approval id
and params hash; the executor displays nothing on its own so a substituted action would need the owner to type a code
for an approval whose text they saw in the app (residual risk, documented). `low` actions are limited by the allow-list
to Katix's own containers, so the worst case is a restart of Katix itself.

Allow-list: fixed Python table in the executor, `action -> argv template, param regex validators, risk`. No shell,
no string concatenation into commands (`subprocess` with argv list), output truncated, timeout per action. Anything
not in the table is rejected. Deploy actions map to per-project scripts owner has put under `/srv/katix-secrets/deploy/`.

## 6. Brain (Claude on the subscription)

- `ClaudeCliBrain` runs `claude -p --output-format stream-json --max-turns N --allowedTools ...` with a Katix system
  prompt and an MCP-less tool bridge: Katix tools are exposed through a tiny local MCP stdio server (`katix-tools`)
  inside the container that calls the app's internal API with an internal token. Tools are split into **read tools**
  and **write tools** (own DB: create task/note/goal/reminder — these are the owner's own data and need no approval) and
  `propose_action` (outside effects).
- Cost control on a subscription: a global semaphore (1 concurrent call), per-day and per-hour call budgets in settings
  (default conservative), short rolling context (last ~20 messages + retrieved notes/tasks summary, not full history),
  sonnet-class model by default, `--max-turns` cap, timeouts, and a ledger table `brain_calls(ts, purpose, tokens_in,
  tokens_out, duration)` visible in the UI. Scheduled reports are one call each; monitoring never calls the model unless
  an alert needs a summary (cached, de-duplicated). On rate limit errors the app backs off and tells the owner.
- Prompt injection: content from news, channels, web pages, logs and order/customer text is wrapped in
  `<untrusted_data>` blocks, summarised in a **tool-less** call (`--allowedTools ""`) that cannot act; the summary text is
  then treated as data in later turns. Calls that have tools never receive raw untrusted text. `propose_action` is the
  only exit and always needs the owner, who sees the literal command. Executor allow-list is the last line.

## 7. Scheduling and monitoring

- Scheduler loop inside the app, ticking every 30 s, jobs stored in DB with next-run in UTC computed from Tehran time.
  Morning brief (default 07:00), night review (22:00), weekly summary (Friday 20:00). Iranian week Sat→Fri.
- Monitor: checks are ordinary code (HTTP status/latency, TLS expiry, container health via executor `read` actions, disk,
  memory, new orders via a generic, configurable *orders source* (HTTP/JSON endpoint or read-only SQL query) — phase 7). Alert opens after 2 consecutive
  failures, notifies the owner on Telegram + web, repeats at backoff, sends a recovery notice. Quiet hours respected
  except for critical.

## 8. Voice

- In: Telegram voice notes (OGG/Opus) and browser MediaRecorder uploads → ffmpeg → STT. Candidate: `faster-whisper`
  `tiny`/`base` int8 (≈150–300 MB RAM while running, loaded on demand and unloaded after use) — to be measured in phase 9;
  Persian quality of `base` is mediocre, `small` (≈500 MB) probably exceeds budget; fallback is asking Claude to
  correct the transcript. Out: Persian TTS candidates measured in phase 9 (Piper fa voice if available, else browser
  `speechSynthesis`). Decision and numbers go to DECISIONS.md then.

## 9. Integrations

Telegram bot (owner chat, approvals, alerts, voice); RSS/public channel pages for news (fetched as data); Telegram
channel/Instagram drafts only publish after approval (phase 8 uses a fake publisher until tokens exist); orders source
read-only and configurable. Missing secrets are entered in the web UI (Settings) or `katix.env`.

## 10. Threat model (summary)

| threat | mitigation |
|---|---|
| Stolen password | TOTP, lockout, session revocation |
| XSS / CSRF | CSP, cookie flags, CSRF header + Origin check, escaped rendering of all model/user text |
| Prompt injection via news/logs | untrusted wrapping, tool-less summarisation, approvals, allow-list |
| Compromised app container | no docker socket, no host root, executor verifies approvals itself, memory/CPU caps |
| Confused model runs risky command | model can only propose; owner sees literal command; TOTP for risky |
| Secret leakage | secrets in `/srv/katix-secrets` mounted read-only, redacted in logs, never in git |
| Telegram spoofing | numeric id allow-list, webhook-less long polling (no inbound port) |
| Data loss | nightly `sqlite3 .backup` to `/opt/katix/data/backups`, restart test |
| Resource hog hurting other services on the host | cgroup limits, one model call at a time, no heavy builds concurrently |

## 11. Settings system (REQ-001: everything configurable from the website)

- **Registry** (`core/registry.py`) is the single source of truth: key, type, default, group, Persian label/help, sensitivity,
  validation, optional bootstrap env var. The settings UI (`/api/settings/schema`), API validation, the brain's `get_setting` /
  `propose_setting_change` tools and the wizard are generated from it. Tests fail if code reads a setting or env var that
  is not registered/whitelisted.
- **Resolution order:** database value > bootstrap env (`/srv/katix-secrets/katix.env` etc.) > registry default. Env is
  only a first-install convenience.
- **Applied live:** values are read at use time (scheduler, notifier, brain options, lockout policy); listeners rebuild the
  Telegram bot, locale (timezone/calendar/week start) on change; module switches are enforced centrally in the HTTP
  middleware and the brain tool choke point (`app.state.call_tool`).
- **Sensitivity:** `normal` (session+CSRF), `sensitive` (fresh TOTP, single-use per 30 s step, bound to the request),
  `critical` (TOTP **and** enforced by the executor with its own secret — `store="executor"` definitions are refused by the
  app-side service; the web container cannot widen its own powers; implemented with the executor in phase 6).
- **Secrets:** write-only in UI/API (`set`, last 4, source), Fernet-encrypted at rest, key outside the DB (env or 0600 file
  in the data dir), never in history/audit/logs/prompts. Test buttons: Telegram `getMe`, one-line Claude call.
- **History/revert/export/import:** every change recorded (secrets masked); revert is one click (TOTP if sensitive);
  export excludes secrets unless a passphrase is given (scrypt + Fernet) and a TOTP is supplied; import validates every key
  atomically.
- **Model boundary:** the model reads non-secret settings and can only *propose*; proposals wait for the owner (TOTP if the
  setting is sensitive). It can `remember`/`forget` long-term facts (visible/editable in the memory editor).
- **Panic:** one switch pauses scheduled/automatic model calls and all outgoing messages; interactive chat still works;
  lifting it needs TOTP. The executor will honour it in phase 6.
- **Extras in the same shell:** memory editor, user-defined scheduled prompts, sessions list/revoke, audit viewer with chain
  verification, password change, TOTP re-enrolment, recovery codes, first-run wizard.
- **Rule for every later phase:** each tunable of the phase is registered, editable in the UI, covered by a test, and the
  e2e acceptance includes one live change of it.

## 12. Manager agent (REQ-004) — design, threat model and implementation notes

**What:** a second, powerful mode next to the everyday brain: a host-side service `katix-manager` running Claude Code sessions (Agent SDK or
`claude -p --output-format stream-json --resume`) as durable *jobs* for the owner: plan, execute, delegate to cheaper workers, develop and redeploy Katix
itself, and report. The web container stays unprivileged; the manager is reached over an authenticated, nonce-protected unix socket (same channel style as the
executor). The everyday brain stays propose-only and has **no** path to the manager.

**Components:** `manager/` host service (stdlib + the Claude CLI) · job store (SQLite in its own state dir: jobs, events, transcripts, approvals, hash-chained audit) ·
runtime adapter (`RealRuntime` = Claude Code; `FakeRuntime` for tests) · permission layer (deny rules + scope policy evaluated in the service, not by the model) ·
worker pool (cap) · release pipeline (git worktree → tests → e2e → image tag → backup → switch → smoke → auto-rollback) · watchdog unit.

**Who may command it:** only the owner, only with a recent *step-up* (TOTP or a Face ID passkey assertion). The step-up proof is verified **by the manager service**
with a secret the web container never holds (its own TOTP secret + a passkey registered with the manager's relying-party record), bound to the job request and
single-use; each job start re-checks it; lifetime is a setting (default 30 min). Forged, replayed and expired proofs are rejected (tested). Telegram may display
progress and send "stop"; starting/steering from Telegram is off by default (enabling needs TOTP, then each command needs a code).

**Scopes** (each changed only with a manager-verified TOTP, never by the agent): Katix itself (default full autonomy); new projects under a dedicated root (full);
existing projects on the server (default read + propose: any mutation becomes an approval card with exact plan/diff/commands, risk, rollback; per-project override).
**Hard denies, whatever the scope** (enforced in the service's permission layer and unit-tested): reading/printing other projects' secrets, deleting volumes/databases/backups,
`rm -rf` outside workspaces, force-push, touching its own guard rails/audit/executor/auth/scope settings, messages/posts/emails to third parties or spending money without
an approval card, reboot without approval. Mutations of shared resources are preceded by a backup + stated rollback and followed by a health check with auto-rollback.

**Self-update:** work on a branch/worktree, full unit + e2e, build a new image tag, verified backup, switch the stack, health + smoke test (login, API, scheduler, push),
automatic switch-back on failure; migrations must be backward compatible or stop and ask; keep the last N images; Persian changelog; security-critical diffs always need an
owner approval card; the manager updates itself only via the same path with a systemd watchdog; `safe mode` (previous image, Manager disabled) via one host command.

**Threat model (summary):**
| threat | mitigation |
|---|---|
| web container compromised tries to start/steer a job | step-up proof verified by the manager service with its own secret; nonce/ts/MAC channel; no standing credential in the web tier |
| prompt injection through content the agent reads | untrusted-content rules in the agent system prompt; scope policy and deny rules enforced outside the model; sensitive actions are approval cards |
| agent widens its own powers | scope/deny settings live in the manager service, changeable only with TOTP at the service; the agent has no tool for them |
| brain / automations / news / Telegram reaching the manager | no brain tool; Telegram start/steer off by default; no internal route |
| destructive action on other projects | read+propose scope; backup+rollback+health check; hard denies |
| broken self-update locks the owner out | worktree + tests + e2e + smoke + auto-rollback; safe mode; watchdog |
| resource exhaustion | one heavy job at a time, disk/RAM guard before builds, usage caps per job/day, panic stops all jobs |
| tampered history | full transcripts + hash-chained audit records (who/step-up/scope/commands/files/approvals/deploys) |

**Implementation notes (as built).** `manager/katix_manager.py` (service, stdlib, Python 3.10 on the host), `policy.py` (scopes + hard denies + shell analysis; unknown
commands become approval cards, never silent allows), `runtime.py` (Claude Code `-p --output-format stream-json --verbose --resume`, `--permission-prompt-tool` via
`permission_mcp.py` which **fails closed**, no bypassPermissions), `release.py` (pipeline, injected runner so it is tested against a fake host), `safe-mode.sh`,
`katix-watchdog.sh`, `katix-manager.service`. Step-up = TOTP of the *manager's own* secret, verified by the service; it issues a random session id (stored hashed) that the
web app keeps per login session; Telegram/automation/brain sources are refused for every mutating op in the service itself. Stop and panic are always allowed
(stopping is safe); releasing panic and changing scopes need fresh codes. Residual risks, stated honestly: (1) a compromised web container that sees a live step-up sid can
use it until it expires (default 30 min) for job start/steer/approve, but never for scope changes, project autonomy, or panic release (fresh code each);
(2) Face ID/passkey step-up is not implemented in the manager (host Python lacks a modern `cryptography`; TOTP only); (3) the hard-deny shell analysis is conservative
pattern matching, so exotic obfuscation falls into "unknown -> approval card", which is why existing-project changes always show the exact command to the owner.

**OS-level containment (second, independent layer; manager review 03:15).** Tool-call analysis (`policy.py`) is the first layer; the kernel is the second, and the
promises "existing projects are read + propose only" and "other projects' secrets are unreadable" hold even when the analysis is fooled. Every job's Claude process
tree runs through `sandbox.py`: `systemd-run --scope` (cgroup: MemoryMax, MemorySwapMax=0, TasksMax, CPUQuota; one scope per job) + `unshare` (mount, pid, ipc, uts
namespaces) + `sandbox_init.py` (private /dev with only null/zero/full/random/urandom/tty; hidden = empty mode-000 tmpfs or /dev/null bind: `/root/*-secrets`,
`/root/.ssh`, `/root/.claude`, `/var/lib/docker`, backups, the manager state dir, `/run/katix`, a generated list of `.env`/key files of existing projects, the docker
sockets; private /tmp; the whole filesystem remounted read-only mount by mount; rw only for the job workspace, the new-projects root and paths of projects the
owner raised to full; then `setpriv --no-new-privs --bounding-set=-all`). The service re-runs a canary before every job start and **refuses to start jobs if the
sandbox cannot be set up**. `docker` and `systemctl` inside the sandbox are front commands forwarding to a **broker** in the service: `policy.Broker` decides on
structured arguments (no `--privileged`/host namespaces/`--cap-add`/`--device`, bind mounts only from the agent's own roots, compose files scanned for host
access, memory/cpu/pids limits and a job label injected, `systemctl` only Katix units, everything else a card) and executes **outside** the sandbox. Approved
changes to existing projects (Bash/Write/Edit/Read) are executed **by the manager service itself** from the exact approved input (file edits keep a backup under
the manager state dir) and the sandboxed agent only receives the result. The release pipeline treats every script it executes from the agent's clone as
security-critical (needs a card), runs git against the clone with hooks/external diff/fsmonitor disabled and pulls tested commits into the real repo by `fetch` + `merge --ff-only`.
Proof: `./host-tests.sh` (tests/host/sandbox_check.py, 26 probes on this host's real kernel: write to an "existing project", read its `.env`, docker socket, signal a
process outside the cgroup/pid namespace, memory hog, fork bomb, capabilities, raw devices, and an end-to-end job through the real manager+runtime with policy.py forced to
allow everything).
**Network containment (closes the earlier gap).** The job runs in its own network namespace (`unshare --net`) with only a loopback interface: no route to the host's
loopback (other services' admin ports, databases), to docker bridges, private networks or the cloud metadata address. Its only way out is `HTTP(S)_PROXY=127.0.0.1:3128`,
a relay (`netrelay.py`, inside the namespace) to a unix socket served by `netproxy.py` in the manager service (outside the sandbox), which resolves the name itself,
refuses the whole name if ANY answer is not globally routable (no rebinding games), connects to the validated literal IP, refuses mail ports (25/465/587/2525), reports every
denial to the audit log, and honours only exact `ip:port` entries the owner put in the policy `net_allow` (TOTP-gated like every policy change). No firewall rule is
involved. Proof: 12 probes in `./host-tests.sh` (direct connect to a host-loopback listener and to a public IP fail; the proxy answers 403 for loopback, metadata,
RFC1918/docker, `localhost`, mail ports; the listener is never touched; a public CONNECT works) plus unit tests. Limits: programs that ignore proxy variables simply have
no network (fail closed); raw non-HTTP protocols (ssh, git://) do not work from jobs; the real Claude CLI's use of `HTTPS_PROXY` is documented behaviour but untested until the
owner's token exists.
**Known residual risks (honest):** (1) a job can still talk to any PUBLIC address over HTTP(S) (package installs, docs, but also exfiltration of whatever it can read);
(2) existing projects are readable (code, non-secret config) by design; secrets are hidden by name patterns, so a secret stored under an unusual file name inside a
project is visible; (3) a job can burn its cgroup limits (1 GB RAM by default, 512 tasks, 1 CPU, plus the free-memory guard) — the shop shares the machine; (4) the release pipeline's tests and docker build
run user-controlled code in containers, not in the sandbox (gated by cards for build files).

### 12.1 Manager sandbox — review guide (read this before installing `katix-manager`)
**Claim:** a Manager job (Claude Code plus everything it spawns) cannot change anything outside its own workspace, cannot read other projects' secrets, cannot reach the
docker socket, cannot reach non-public network destinations, cannot exceed its CPU/RAM/process budget — **even if `policy.py` allowed everything**. The kernel enforces it;
the policy engine is only the first layer.

| Property | Mechanism | Code | Proof (run `./host-tests.sh`, 38 probes, needs root on the real host) |
|---|---|---|---|
| Whole filesystem read-only; rw only: job workspace, `/srv/katix-projects`, projects the owner raised to "full" | private mount namespace, every mount point remounted `ro`, then rw bind mounts | `manager/sandbox_init.py`, profile in `sandbox.build_profile` | write to a fake existing project fails; workspace/new-projects writes work; `/etc`, `/usr`, `/root` read-only |
| Secrets/state invisible | empty mode-000 tmpfs over dirs, `/dev/null` over files: `/root/*-secrets`, `/root/.ssh`, `/root/.claude`, `/var/lib/docker`, backups, manager state dir, `/run/katix`, generated list of `.env`/key files of existing projects | `sandbox.STATIC_HIDE`, `env_files()` | fake `.env` content unreadable; state dir unreadable |
| No docker socket, no raw devices | sockets bound to `/dev/null`; private `/dev` with only null/zero/full/random/urandom/tty | `sandbox_init.py` | docker socket connect fails, `/dev/sda` absent |
| No privilege | `setpriv --no-new-privs --bounding-set=-all` before the job command | `sandbox_init.py` | CapEff=CapBnd=0, NoNewPrivs=1, `mount` fails |
| Cannot touch other processes | own pid namespace (+ ipc/uts) | `sandbox.wrap` | `kill` on a host PID fails, victim stays alive |
| Resource limits | one systemd scope per job: MemoryMax `job_memory_mb` (default 1 GB), swap 0, TasksMax 512, CPUQuota 100 %; jobs are refused (and queued jobs wait) while host MemAvailable < `min_free_mb` (default 700 MB) | `sandbox.wrap` | memory hog killed; fork bomb capped |
| Network | own netns with loopback only; only exit = relay → filtering proxy outside the sandbox (global addresses only, mail ports blocked, rebinding-safe, denials audited, exceptions only via `net_allow`) | `netrelay.py`, `netproxy.py` | direct connect to host loopback/public IP fails; proxy 403 for loopback, metadata, RFC1918/docker, `localhost`, port 25; public CONNECT works |
| Real power only via broker | `docker`/`systemctl` inside the sandbox are front commands → broker in the service decides on structured arguments (no privileged/host namespaces/host mounts outside roots/device/cap-add; limits injected; only Katix units) and runs outside | `policy.Broker`, `Manager.broker_call`, `runtime._write_fronts` | broker answers DENIED for `--privileged`, host mounts; real docker socket unusable |
| Approved changes to existing projects | executed by the **manager service** from the exact approved input (file edits keep a backup), never by the sandboxed agent | `Manager._execute_approved` | unit tests: approved write/bash executed outside, rejected one never touches the file |
| Fails closed | the service re-runs a canary (write denied, docker socket hidden, no direct network) before every job; refuses to start jobs otherwise | `sandbox.selfcheck`, `op_job_start` | unit test `sandbox_unavailable` |

**Who can start a job / change the rules:** only the owner's step-up (manager TOTP, verified by the service with its own secret); scope, `net_allow`, per-project autonomy need a *fresh*
code on top; stop and panic are always allowed; Telegram/brain/automation sources are refused for every mutating operation (tests in `tests/test_manager.py`, `tests/test_manager_api.py`).

**Self-update:** `release.py` (tests → e2e → build → verified backup → switch → smoke → auto-rollback); scripts it executes from the agent's clone are security-critical (owner card);
git runs against the clone with hooks/external diff/fsmonitor disabled; tested commits are pulled into the real repo by `fetch` + `merge --ff-only`.

**Honest residual risks (what a reviewer should weigh):**
1. A job may reach any *public* address over HTTP(S) → data it can read (existing projects' code and non-secret config, its workspace) could be sent out. Secrets are hidden by file-name patterns; a secret in an oddly named file inside an existing project is visible.
2. The sandbox protects the host, not the owner's data inside rw paths: a job at "full" autonomy on a project can destroy that project (backups are the job's duty; the pipeline backs up Katix itself).
3. Programs that ignore `HTTP(S)_PROXY` have no network (fail closed); raw protocols (ssh, git://) do not work from jobs.
4. The release pipeline's tests and docker build run agent-influenced code in containers (not this sandbox); build files are card-gated.
5. The real Claude CLI has never run inside this sandbox (needs the owner's token): behind-the-proxy behaviour is documented-not-verified. First real job should be a harmless one and watched.
6. Host tools required: `systemd-run`, `unshare`, `setpriv`, python ≥ 3.10 (all present; `./preflight.sh` checks them and runs the canary).

**To install (manager):** `./preflight.sh` → `python3 manager/katix_manager.py init` (3rd authenticator entry) → copy `manager/katix-manager.service` → `systemctl enable --now katix-manager` → in Katix: Settings → Modules → Manager on → Manager page → step-up → one harmless job.

## 13. Passkeys (Face ID) everywhere a code was asked — REQ-005
**Model.** One passkey (ES256, resident, user verification REQUIRED, RP ID = the public https host) per owner device. Three independent verifiers, none trusting the others:
1. **The app** (`api/passkeys.py`): *login* — a passkey assertion with UV counts as both factors (possession + biometric/passcode), no password, no TOTP; sessions record the `factor`. *Step-up* — an assertion (or a TOTP/login) opens a per-session window (`security.stepup_minutes`, default 10) in which sensitive settings, secrets, backups, content publication, adding/removing passkeys need no code; `need_totp()` consults the window first, then a fresh single-use TOTP.
2. **The executor** and 3. **the manager** (`shared/hostpasskey.py`, used by both services): each stores the passkey public keys itself, issues its OWN random challenge bound to the exact thing approved — `approve|id|params-hash`, `policy|hash(changes)`, `panic_off`, `stepup`, `project_full|id|name`, `release`, `remove|id` — and verifies origin, rpIdHash, UV, signature, challenge (single use, 120 s) and the sign counter itself, with the host's `cryptography` (3.4.8 suffices). The web app only relays; a compromised web container holds no key and cannot mint a challenge the service would accept. Enrolling a key in a service needs **that service's TOTP code plus proof of possession** (an assertion by that key over a fresh `import|credential-id` challenge), so the web layer cannot register its own key.
**Fallbacks and non-weakening:** TOTP and recovery codes remain everywhere; removing the last passkey returns to codes; adding/removing a passkey needs an existing strong factor (window, passkey or code); a wrong or replayed assertion is rejected and the challenge is burnt; Telegram approvals still need a code (outside the app); the audit log records the factor (`factor: passkey|totp|password+totp`).
**Remaining prompts and why (after friction review):** reading settings, toggling modules, appearance, ordinary CRUD (tasks/notes/goals/health) never ask — they are `NORMAL` sensitivity. What still asks for a strong factor (once per 10-minute window with Face ID): sensitive settings (14 keys: model limits and token, Telegram token/owner id, push key, notification routing, orders URL/token, log sources, public URL, lockout limits), critical executor settings (5 keys, executor proof), backup download/restore, content publication approval, adding/removing a passkey, panic release, account password/TOTP/recovery changes, secret reveal. Every risky server action still needs the **executor's** proof (Face ID registered there, or its code) and every Manager step-up the **manager's** — by design these are never covered by the web window.
**Tests:** `tests/test_hostpasskey.py` (executor + manager: enrolment, possession proof, UV/origin/rp/type/signature/counter/replay/expiry/wrong-action negatives), `tests/test_passkey_app.py` (login, step-up window, relay end to end through real executor and manager services), `tests/test_passkeys.py` (unlock). A WebKit virtual authenticator is not available in Playwright's WebKit build, so the browser ceremony itself (the `navigator.credentials` calls in `webauthn.js`) is verified only on a real iPhone (ops/NEEDS_OWNER.md).
