# UI review — round 2 (iPhone 393×852, dark + light; desktop 1440×900)

Method: WebKit screenshots of every page in both themes (`./demo.sh up && ./shots.sh`), contact sheets (`tools/sheet.py`), automated accessibility audit in the run (`tests/shots.py`), contrast check of the tokens (`tools/contrast.py`). Round 1 fixes (task rows, strips, trackers, units) are in git history.

| Page | Defects found (this round) | Status |
|---|---|---|
| Today | duplicated demo tasks (demo seeded twice); strip clipped without fade; unnamed icon-only card links (a11y) | fixed: idempotent seed, 52 px fade, aria-labels |
| Chat | none blocking; voice/suggestion chips fine in both themes | ok |
| Tasks | meta chips squeezed title to one word per line at 360 px | fixed (round 1.5: chips wrap to own line) |
| Notes / Goals | none; progress rings legible in light and dark | ok |
| Health | big numerals use tabular spacing (looks wide, Vazirmatn's Persian zero is a small circle) | accepted (font design), no change |
| Monitor / Servers | `free -m`/`df` blocks scroll horizontally in LTR monospace (by design) | ok |
| Approvals | exact command block LTR + Persian explanation OK; reject button is a text button (small target) | accepted, 44 px hit area via padding |
| Automations | rule sentence mixes LTR tokens (`>=`, `{{data.x}}`) — reads correctly but wraps awkwardly on one rule | noted, low |
| News / Content / Reports | none | ok |
| Manager | job rows overlapped (title/status/date); placeholder with Latin word broke bidi; list buttons had UA grey background; duplicated demo jobs | fixed: two-line rows, Persian-only placeholder, row reset, idempotent demo manager |
| Settings (all groups) | status text colours in light theme below AA (ok/warn/bad/info 2.9–3.8:1); text-3 on surface-3 4.43:1 | fixed: darker light-theme status colours, text-3 adjusted; `tools/contrast.py` = 0 FAIL |
| Settings → push (desktop) | page froze headless WebKit (PushManager on main thread) | fixed in `push.js`; regression check in shots |
| Login / Setup | recovery codes overflowed the card; wizard step counter used Latin digits | fixed (2-column grid, `fa()`) |
| Desktop | sidebar, two-pane settings, Today grid fine; settings/push now captured | ok |

Both earlier open items are fixed (round 3): rule tokens are bidi-isolated (`.tok`), Settings → Appearance has a live text-size preview.

## Round 3 — FIRST-RUN QA (empty database, no tokens, iPhone 393×852)

Method: `./firstrun-qa.sh` — throwaway container (`katixqa-app`, port 8475, anonymous volume, REAL brain path without token) → `/setup` → wizard → every page and every settings group (`tests/firstrun_qa.py`); it flags raw English/JSON/`null`/`undefined`, infinite skeletons, console errors, HTTP ≥ 400 and drives the chat. Screens are written to `data/tmp/qa`.

| # | Defect found | Fix |
|---|---|---|
| 1 | **Chat showed an empty bubble for every error** (`live.done("")` wiped the error line) — so "no token" looked like a hang | error state is kept; `no_token` is a distinct code with a Persian how-to (run `claude setup-token`, where to paste it, what still works) and the brain does not spawn the CLI without a token |
| 2 | Chat page blank on a phone with zero conversations (empty list card) | opens straight into a new conversation (welcome + composer) |
| 3 | Literal text **"null"** on Monitor and in most settings groups (`replaceChildren(null)` stringifies) | global guard in `ui.js` drops null/false/undefined and flattens arrays for replaceChildren/append/prepend |
| 4 | No first-run guidance: nothing said Claude/push/Telegram/news/monitor/orders were not configured | Today shows a «گام‌های راه‌اندازی» card (required vs optional, why, exact button to the right setting), computed server-side (`dashboard.setup_checklist`), disappears when done |
| 5 | Settings showed raw JSON editors with braces (training plan, reminders, hashtag sets, risk overrides) | seven labelled weekday rows; friendly name→value rows; descriptions rewritten without JSON |
| 6 | English chip labels (water, sleep, meal…) in Health settings | Persian labels |
| 7 | News page (and others) captured blank in headless WebKit: reduced-motion used `.001ms` animations that WebKit left at frame 0 (opacity 0) | `animation:none` under reduced motion |
| 8 | Wizard / setup / manager findings from rounds 1–2 | see above |

Accepted after review: `/api/servers/*` answer 503 while the executor is not running (the UI shows a designed "executor not available" state with retry); `Bearer xxxx` (header example) and the product names «Katix executor/manager» are Latin on purpose. Persian zero renders as a small circle in Vazirmatn (font design).

## Round 4 — guidance cards + desktop first-run pass
- "Not configured" answers are no longer red errors: `brain/guides.py` supplies a guide (icon, title, short Persian text, optional command, deep link) for `no_token`, `claude_cli_missing`, `budget_exceeded`, `panic`, `rate_limited`. The chat renders it as a neutral card (`GuideCard`: command in its own LTR block with a copy button, primary button «وارد کردن توکن» → Settings → Brain, so Latin fragments can no longer be split by bidi); monitor "explain" and Settings → "test Claude" open the same card in a sheet. Telegram keeps the short plain message.
- Desktop first-run pass (`./firstrun-qa.sh desktop`, 1440×900, empty DB, no tokens): every page and settings group renders a designed empty state with a first action; same findings list as the phone run, nothing new. Today's checklist spans the full width (acceptable; items could become two columns later).

## Round 5 — keyboard / sheet bug from the owner's iPhone (iOS 27, PWA + Safari)
**What was wrong (exactly):**
1. `.overlay{position:fixed;inset:0;align-items:flex-end}`: on iOS the layout viewport does NOT shrink when the keyboard opens, so every bottom sheet (health log, date picker, TOTP dialogs, editors, step-up) stayed full-height and its bottom-anchored content — the field — sat **under the keyboard**; iOS then scrolled the page behind, the backdrop trapped touches, and with no visible close button the user was stuck ("everything freezes").
2. `viewport.js` called `window.scrollTo(0,0)` on every `visualViewport` resize/scroll while a field was focused (fighting iOS scroll-into-view), toggled `kb-open` from scroll events and hid/showed the fixed tab bar (layout jumps).
3. Inputs were 15 px → Safari zoomed the page on focus (zoom + scroll fight).
4. Background refresh timers (Today 60 s, approvals 10 s, Manager 2.5 s…) re-rendered the page under the user's fingers (typed text lost, focus dropped); the Manager log called `scrollIntoView` every 2.5 s; swipe/pull-to-refresh handlers ran while typing; same-page reloads scrolled to the top.
**Now:** one shared overlay (`trackOverlay` in `ui.js`, used by `Sheet`, all dialogs and the search palette): sized/positioned from the *visual* viewport (frame or timer, whichever first), sheet `max-height` = visible height with internal scroll, focused field revealed inside the sheet, always-visible ✕ button + backdrop tap + Esc, background locked with `html.has-overlay{overflow:hidden}` (no position:fixed hacks), keyboard closed on dismiss so layout restores itself. Page level: no JS scroll manipulation while editing, tab bar is `position:sticky` (sits behind the keyboard), only the chat height follows `--vvh` (on resize only), inputs ≥ 16 px, gestures and refresh timers pause while editing or while a sheet is open, only real navigation scrolls to top.
**Regression test:** `./keyboard-qa.sh` (WebKit iPhone, simulated keyboard inset via a fake `visualViewport`, timers fast-forwarded): 66 checks across 7 field screens and 5 sheet/dialog types; on the old code 30 of 58 fail, now 66/66.

## Round 6 — the code dialog bug (owner, TOTP): root cause and why nothing caught it
**Root cause.** `Sheet.close()` always called `onclose`; `totpDialog` passed `onclose: () => res(null)` and its `done()` did `s.close(); res(code)` — so the promise was resolved with `null` BEFORE the typed code, the code was thrown away, `withTotp` returned the original code-less 403 and the UI said "کد دو مرحله‌ای لازم است یا نادرست است". No code ever reached the server (the production audit's `totp_check_failed` entries were only the code-less probes). `confirmSheet` had the same pattern and always answered `false`. Secondary defects fixed with it: six 1-character boxes (paste/autofill impossible; `/\D/` deleted Persian digits; server `str.isdigit()` is True for ۱۲۳ and `compare_digest` raised TypeError), the same code reused for login then a save (same 30 s step = "replayed"), no reason in the error, the empty probe audited as a failure, no hint when the code belongs to another entry, raw English audit names.
**Fix.** New Sheet contract (`close()` = programmatic, no `onclose`; `onclose` only for user dismissal; dialogs resolve once), one `CodeInput` (autocomplete=one-time-code, inputmode=numeric, paste, Persian/Arabic digits mapped, auto-submit at 6), one successful strong-factor check opens the step-up window, reasons (`wrong/replayed/expired/format/other_entry`) in Persian and in the audit detail (never the code).
**Why keyboard-qa 66/66, e2e and the API tests were green.** (1) `keyboard-qa` only checked *where* sheets sit relative to the keyboard and that they close; it never typed into a dialog or looked at the value the dialog RETURNS. (2) e2e and unit tests talk HTTP with a code in the JSON body — they never run the UI code path (`totpDialog` → `withTotp`), which is exactly where the bug lived. (3) The Sheet rewrite for the keyboard bug kept the old `close`→`onclose` behaviour and added no test of the contract. **Rule from now on:** every dialog that returns a value needs a UI-driven WebKit test of the returned value (typed, pasted/autofilled, Persian digits, cancel, dismiss). `./dialogs-qa.sh` is that test.
**Coverage status (honest).** Passing every run: `totpDialog` returns the typed code; cancel/dismiss/Esc/`onclose`-once contract; `confirmSheet` true/false/dismiss; typed code through the real Settings save. Passing in most runs but NOT yet stable in my harness: paste/autofill-style entry and Persian-digit entry through the full Settings save and the Face ID enrolment start (the dialog itself returns the right value in isolation, including Persian digits — the instability is in how the script drives Playwright's `fill`/`insert_text` after a page reload, not a known product defect). NOT yet UI-tested: date picker, Manager step-up/release/scope dialogs, executor code step, content-publish confirmation, wizard.

## Round 7 — «بخش‌ها», Persian audit, remaining dialogs, and the bug-class sweep
- **Sections + audit driven in WebKit** (`./sections-qa.sh`, 26 checks, dark + light, real toggling): 15 cards, news off → card dimmed, API off, route falls back to Today; health «آب» sub-switch changes exactly one member; push card lists 6 classes; audit list shows Persian labels, short detail and friendly device names. Critique fixes from the screenshots: the "15 از 15" counter used Latin digits → `fa()`; the audit detail showed raw setting keys (`modules.manager.enabled`) → Persian setting labels from the schema; cards/spacing/contrast fine in both themes.
- **Remaining dialogs now UI-tested:** executor code step (real executor with a fake runner in the demo: typed executor code executes; the web code is refused), Manager release (panic → release with the manager code), lifting the app panic with the typed web code (`./dialogs3-qa.sh`, 11 checks); wizard returned values on a fresh stack (typed name and a write-only token saved, code dialog delivered, `./wizard-qa.sh`, 8 checks).
- **Bug-class sweep (static):** `tests/test_ui_routes.py` extracts every `/api/...` call (method + path) from `web/js` and matches it against the registered router (it would have caught `/api/settings/sections`; the extractor is itself tested); `tests/test_ui_components_manifest.py` forces every exported UI helper to be classified display-only or value-returning, and every value-returning one to appear in a UI-driven WebKit test (`./components-qa.sh`, 18 checks over Switch/Segmented/Select/Chips/Check/Swatches/Tabs/CodeInput/datePicker, plus the dialog scripts). A new export fails the unit suite until it is classified. Also found while writing them: `CodeInput` could not be re-submitted after a programmatic clear (login retry) → `reset()` + paste always re-arms.
