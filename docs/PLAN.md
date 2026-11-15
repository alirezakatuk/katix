# Katix — Plan

Each phase ends with tag `phase-N-done`. "Acceptance" items are verified by running something.

**0. Design.** DESIGN.md, PLAN.md, DECISIONS.md, STATUS.md committed. *Accept:* files exist, committed.

**1. Skeleton + auth.** Repo layout, Dockerfile, compose (`katix` project, 127.0.0.1:8470, 450 MB cap), SQLite
migrations, `katix-admin init` (password + TOTP), login/logout, sessions, CSRF, rate limit, security headers, Persian RTL
shell page. *Accept:* pytest auth suite green (wrong pw, wrong TOTP, lockout, CSRF reject, cookie flags); `docker compose up`
and `curl` login flow works; unauthenticated API returns 401.

**2. Brain + chat.** Brain interface, FakeBrain, ClaudeCliBrain (works once token supplied; tested with a stub `claude`
script emitting stream-json), conversations/messages, SSE streaming, chat UI, budget ledger. *Accept:* e2e chat against
running stack with FakeBrain; stub-CLI test; budget exceeded returns a clear Persian message.

**2b. REQ-001 settings foundation (DONE).** Registry, gated API, secrets, history/revert, export/import, live apply, modules switches, memory editor, scheduled prompts, panic, account security, wizard, appearance. *Accept:* unit tests (registry coverage, TOTP gating, secrets, model boundary, live apply) + e2e changing one setting per group without restart.

**Rule for phases 6–10 (REQ-001):** every tunable of a phase is registered in the registry, editable in the UI and tested; the phase's e2e makes one live change of it.

**3. Tasks / notes / goals / reminders.** CRUD API + UI + brain tools (write tools w/o approval), Jalali dates,
FTS search. *Accept:* unit + e2e; brain tool call "add task" via FakeBrain creates the row; Jalali converter tests on known dates.

**4. Telegram front door.** Long-poll client, owner-id allow-list, text chat, reminder delivery, inline buttons. Tested
against a fake Telegram HTTP server. *Accept:* non-owner update gets no reply; owner text round-trips; the token is entered in the UI/env.

**5. Scheduled reports.** Scheduler, morning/night/weekly generators (data gathering as code, one model call each),
delivery to web + Telegram, Tehran time/week logic. *Accept:* time-travel tests for DST-free Tehran, week boundaries; e2e report generation with FakeBrain.

**6. Executor + approvals.** Host executor, allow-list, risk levels, approval flow, TOTP-verified risky actions,
audit chain, approval UI + Telegram buttons. *Accept:* adversarial tests (forged proof, replay, param swap, expired,
unknown action, shell metacharacters) all rejected; read actions work against real docker (read-only).

**7. Monitoring + events + automations.** Check engine (CRUD from UI, maintenance windows), generic *orders source* integration (configurable), event bus and owner-defined automations ("when event [and condition] then notify/task/propose action/scheduled prompt" with dry-run and log), alert lifecycle, dashboard. Original scope: check engine, HTTP/TLS/disk/mem/container checks, alert lifecycle, new-order watcher (generic orders source)
(read-only, fake until configured), dashboard. *Accept:* simulated outage opens/resolves alert and notifies once; no model calls in the check path (asserted by test).

**8. News + content.** RSS/public sources, untrusted-data summarisation pipeline, daily digest; content drafts for
Telegram/Instagram with approve→publish via fake publisher. *Accept:* injection test corpus never reaches a tool-enabled call; publish impossible without approval.

**9. Health + voice.** Health logs/plan/reminders; voice in/out measured and chosen. *Accept:* memory numbers recorded; Telegram voice note → transcript → reply in test with fake STT.

**10. Polish + hardening.** (adds: backups schedule/retention/restore test, data retention and delete-per-module, storage usage, system health/logs viewer, restart as approved action, PWA.) Original scope: Design pass with screenshots, PWA install, backups + restore test, restart test, security
review, RUNBOOK.md (en + fa), INSTALL.md. *Accept:* full test run, `docker compose restart`/host-reboot-simulated (container restart) keeps data, `PROJECT_COMPLETE`.

**Optional late:** importer from another health tracker.

**11. Manager agent (REQ-004) — after REQ-003 §1–2 and the iPhone-first redesign.** 11a manager service skeleton + job store + FakeRuntime + step-up verification + socket channel + audit chain (tests: forged/replayed/expired proofs, no brain/automation/Telegram path). 11b permission layer: scopes + hard denies + approval cards for existing projects (tests). 11c real runtime (Claude Code stream-json, resume, queue, workers, budgets, rate-limit wait/resume). 11d UI (job view, composer with voice, activity log, diffs, waiting-for-you cards, jobs list, projects board, settings group, panic integration, pushes). 11e self-update pipeline (worktree → tests → e2e → image tag → backup → switch → smoke → auto-rollback), safe mode, watchdog unit, Persian changelog. 11f docs (DESIGN threat model done above, Persian RUNBOOK) and one real e2e run when the Claude token exists. Nav slot "مدیر" already exists behind `modules.manager.enabled` (default off).
