# Decisions

Each entry: decision, reason. Newest at the bottom.

1. **Backend: Python 3.12 + FastAPI + SQLite (WAL).** One process, tiny RAM, no DB server to run next to other services. Single user, so SQLite is ample; backup = `sqlite3 .backup`. Migrations: plain numbered SQL files.
2. **Frontend: no build step.** Preact + htm vendored as ES modules, hand-written CSS, Vazirmatn font vendored. Avoids a
   Node toolchain/builds on a 3.7 GB box and lets tests serve the exact shipped files. PWA via manifest + service worker.
3. **Brain: Claude Code CLI in headless mode (`claude -p --output-format stream-json`)** inside the app container,
   authenticated by `CLAUDE_CODE_OAUTH_TOKEN` (subscription). No API key anywhere.
   A `Brain` interface with a `FakeBrain` for tests.
4. **Server executor: separate host process**, talks over a unix socket, owns an allow-list, verifies approvals itself
   (see DESIGN §5). Web container never gets the Docker socket and never runs as host root.
5. **Telegram: plain HTTPS long polling with httpx** (no framework) inside the app container; one allow-listed user id.
6. **Voice**: speech-to-text and text-to-speech are chosen in phase 9 after measuring RAM; see DESIGN §8.
7. **Dates**: stored UTC ISO-8601; shown Jalali (own small converter, tested against known dates) in Asia/Tehran.
8. **Docker memory limits**: app 450 MB, no other always-on container. Executor on host ~40 MB. Total target < 600 MB.
9. **Executor install**: a plain process during development (`executor/run-dev.sh`); in production the systemd
   unit `executor/katix-executor.service` (installed by `install.sh --with-executor`).
13. **Public URL** is a setting (`system.public_url`, neutral default); the deployment's value lives in `.env` (`KATIX_PUBLIC_URL`).
14. **Edge network** katix_edge named network; a reverse proxy can attach to it (the bundled Caddy profile does not need it). Frontend stays vanilla ES modules (no Preact) to keep the shipped files tiny.
15. **Settings (REQ-001)**: one typed registry drives UI/API/tools; DB > env > default; Fernet-encrypted secrets with key outside the DB; TOTP gating by sensitivity; executor-owned settings refused by the app.
16. **Image size**: multi-stage build copies only the native `claude` binary (no Node/npm): 1.61 GB -> 728 MB.
17. **Test runner image** `katix-e2e:dev` (python+chromium) built once; `./e2e.sh` (API) and `./shots.sh` (screenshots) are separate.
18. **Voice stack (measured on this 2 vCPU / 3.7 GB host with `tools/voice_bench.sh`, int8, CPU)**
    - TTS: Piper `fa_IR-gyro-medium` — model 63 MB, load 2.7 s, peak RSS 235 MB, 0.6 s to synthesise 4.3 s of speech. Output encoded to OGG/Opus (PyAV) for Telegram voice notes and the browser.
    - STT: faster-whisper, 4.3 s Persian clip, each model in its own process: `tiny` peak 269 MB, 1.3 s; `base` peak 444 MB, 7–12 s (2 vCPU shared with other services); `small` 904 MB / 90 s — unusable here.
    - Decision: default `tiny` (fits the 450 MB app cap with the app idle at ~50 MB), `base` selectable but silently downgraded to `tiny` unless the cgroup limit is high enough (`KATIX_APP_MEM`); workers are short-lived child processes so RAM is returned after each use; transcripts are flagged to the brain as possibly misheard (the brain corrects/asks). Quality is only fair on Persian: tiny garbles words (see bench output), which is why Telegram replies echo the heard text.
    - Models are downloaded only by an explicit owner action (Settings → Voice → install) into the data volume; STT workers run `local_files_only`. Image cost of the engines: +~670 MB (1.4 GB total) — `WITH_VOICE=0` builds the lean 730 MB image.
30. **Bilingual UI (REQ-006, English + Persian)**
    - **Frontend**: `js/i18n.js` (no build step). The catalog (`js/locales/{fa,en}.json`, ~1,150 keys) is fetched with top-level `await` *before* any page module runs, so module-level constants may call `t()`. `t(key, {name})` replaces `{name}`; `{{ }}` are literal braces; an array value is `[one, other]` chosen by `params.n`. Keys are `<file>.<n>` (generated from the original Persian by a one-off codemod, then translated by hand); identical strings share one key. Switching language stores the choice and **reloads the page** (simplest correct way to re-evaluate every module-level string); the server's `ui.language` wins after login (`followServer`).
    - **Server**: gettext-style. The *Persian text is the msgid*; `locales/en.json` maps it to English; `tr(msgid, **params)` in `katix/i18n.py` reads the owner's `ui.language` (one owner per install, so no per-request plumbing). Chosen over key ids because ~600 server strings (settings labels, reports, Telegram, push, errors) stay readable in the code and nothing needs renaming. Registry labels/help are translated when the schema is built (`Settings.schema`), message templates that are setting *defaults* follow the language (`Settings.default_of`).
    - **Tests keep their Persian assertions**: `tests/conftest.py` sets `KATIX_UI_LANGUAGE=fa` (env is the bootstrap source of `ui.language`); QA scripts that start throwaway stacks pass `KATIX_UI_LANGUAGE=fa` unless `QA_UI_LANGUAGE` says otherwise. `tests/test_i18n.py` is the guard: fa/en key parity, placeholder parity, every `t("key")` used exists and no key is orphaned, every Persian string constant in Python has an English entry and none is unused, no Persian letters or Persian punctuation in JS/HTML/CSS/manifest outside the catalogs.
    - **`ui.language`**: enum fa|en, default `en` for a fresh install; migration `017` writes `fa` when an owner already exists, so existing installs do not change. Selectable on the login screen (stored on the device; sent with the sign-in only when the owner actually switched there), on the `/setup` page before the password (the one-time token is parked in sessionStorage for the single reload), in wizard step 1 and in Settings → Appearance.
    - **Calendar/week/reply language**: `owner.calendar` gained `auto` (default; follows the language), `owner.week_start` gained `auto` (fa → Saturday, en → Monday) and `owner.reply_language` gained `ui` (default; follows the interface). Existing explicit values are untouched and every one stays separately overridable. Digits follow the language (`fa()` in JS / `to_persian_digits()` in Python keep their historical names but now return Latin digits in English).
    - **Layout**: the CSS was already written with logical properties; the remaining physical bits (select caret, chat bubble side/corner, scroll-strip fade, skeleton shimmer, icon flip) are direction-aware. Charts stay chronological left → right in both languages. English font: Inter/system stack with Vazirmatn as fallback so Persian user content still renders well.
    - **Manifest** is generated per language (`/manifest.webmanifest`, `manifest_i18n.py`); the service worker notification uses the language carried in the payload (`lg`); the iOS declarative push payload carries `lang`/`dir`.
    - **Not translated on purpose**: user data (names, notes, task titles, news, check names) and the host-side executor/manager services' own messages are translated only when they match a known msgid; the brand "Katix" stays Latin.
    - **Screenshots**: `./shots.sh` shoots both languages (`SHOT_LANG`), re-seeding the demo stack per language (`./demo.sh reset <lang>`; demo texts have English versions in `locales/demo_en.json`), plus the first-run flow on a throwaway stack (`shots-setup.sh`).
