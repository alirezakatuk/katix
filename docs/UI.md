# Katix UI — design system and layouts (REQ-002)

Goal: a calm, precise personal command centre. Dark is the primary design; light is equally finished. One accent used sparingly,
a separate status palette (ok / warn / bad / info). No gradients on controls, no decoration that carries no information.
Everything is hand-written ES modules, no framework, no CDN, strict CSP (`script-src 'self'`, `style-src 'self'`, no inline style
attributes — dynamic sizes are set through the CSSOM / custom properties from JS).

## 1. Tokens (`/css/tokens.css`)
Colour roles (dark / light): `--bg` page, `--surface` cards, `--surface-2` raised/inputs, `--surface-3` hover, `--line` hairlines,
`--text`, `--text-2` secondary, `--text-3` tertiary, `--accent` (live from the appearance setting), `--accent-ink` text on accent,
`--accent-soft` (accent at 14 % for chips/selected), status `--ok --warn --bad --info` each with `-soft`. Dark background is deep blue-grey
(`#0b0f17`), never pure black; cards `#121826`.
Spacing: 4-pt scale `--s1…--s8` (4,8,12,16,20,24,32,40). Radii: `--r-sm 8`, `--r 12`, `--r-lg 16`, `--r-full`. Elevation: `--sh-1` (card),
`--sh-2` (popover), `--sh-3` (modal). Motion: `--t-fast 120ms`, `--t 200ms`, `--ease`; `prefers-reduced-motion` zeroes them.
Type scale (Vazirmatn variable, self-hosted): `--fs-title 1.5rem/700` page title, `--fs-h 1.0625rem/650` section title, `--fs-body .9375rem/400`,
`--fs-cap .8125rem/500` caption, `--fs-num` tabular figures for numbers/times (`font-variant-numeric: tabular-nums`). Numbers are shown in
Persian digits (`fa()`), commands/URLs/IDs in an LTR monospace island (`.ltr`).
Appearance settings drive tokens live: theme (auto/light/dark) → `data-theme`; accent → `--accent` (+ derived soft/ink); font size → root
font-size; density → `--density` (row padding 8/12 px).

## 2. Components (`/js/ui.js`, `/css/components.css`)
Button (primary / secondary / ghost / danger, sizes, icon-only, loading), IconButton, Input, Textarea, Select, Switch, Segmented, Slider, Chips (multi),
TimeField, ColorSwatches, Card (title, description, actions), Badge, Meter (linear), Ring, Sparkline, BarChart, LineChart, Tabs, Sheet (bottom
sheet on mobile / side panel on desktop), Dialog, ConfirmSheet (destructive), TotpDialog (two clear steps), Toast (live region), Skeleton,
EmptyState (icon + sentence + action), ErrorState (retry), OfflineBanner, Command palette (Ctrl/⌘+K), Avatar mark (logo).
Every list/card has designed empty, loading (skeleton), error and offline states. Focus rings are always visible (`:focus-visible`,
2 px accent + 2 px offset). Hit targets ≥ 44 px on mobile. Contrast ≥ WCAG AA in both themes.

## 3. Icons (`/js/icons.js`)
One inline-SVG set, 24 × 24 grid, 1.75 stroke, round caps/joins, `currentColor`; direction-sensitive icons (arrows, chevrons, back) mirror in RTL.

## 4. Shell
Desktop (≥ 1024): right-side (RTL start) slim sidebar, icon + label, grouped: **امروز** (Today, Chat) · **کارها** (Tasks, Notes, Goals, Health) ·
**عملیات** (Monitoring, Servers, Approvals) · **محتوا** (News, Content) · **گزارش** (Reports, Automations) · Settings pinned at the bottom.
Top bar: page title, command field (placeholder “جستجو یا فرمان… Ctrl+K”), notification bell with unread count, panic button, system-state dot
(ok / degraded / panic), account menu. Tablet: sidebar collapses to icons. Mobile (< 768): bottom tab bar (Today, Chat, Tasks, Health, More)
+ “More” sheet with every other destination; safe-area insets; floating “ask Katix” button on every page except Chat.
Routing: hash routes `#/today`, `#/chat/12`, `#/settings/security` so any screen is linkable and screenshot-able.

## 5. Pages
- **Login** centered card on a quiet background, logo mark + name, two steps (password → code) with progress, inline errors, no layout shift.
- **Wizard** full-screen multi-step flow with progress bar: you → tokens → reports → finish.
- **Today** greeting (time-aware, Jalali date), *now strip* (next reminder, pending approvals, open alerts, unread digest, each a tappable pill),
  then a responsive card grid: Tasks (check-off + quick add), Systems (meters + sparkline), Business (orders today + 7-day bars + last order),
  Goals (rings), Health today (sleep, training, meals, water with one-tap log), News (digest headlines), Latest report, Brain usage vs budget.
  Cards are reorderable/hideable (`ui.dashboard_cards`, drag handle + hide in an edit mode). Looks good empty (illustrated empty state per card).
- **Chat** conversation list (search, rename, delete) + thread. Bubbles with sanitised markdown, streaming caret, tool chips (“کار … اضافه شد”),
  inline approval cards (exact command in LTR block, approve/reject; risky asks for the executor code), suggested prompts when empty,
  composer with auto-grow, hold-to-talk mic (recording pulse + timer), transcript lands in the composer, speaker on replies.
- **Tasks** segmented views (امروز / پیش‌رو / بدون موعد / انجام‌شده), priority dots, Jalali due chips, quick add with natural date hint, drag handle reorder.
- **Notes** list + editor split, tags chips, pin, search; mobile drills into the editor.
- **Goals** cards with progress ring, due date, linked tasks list and quick add task.
- **Health** week strip (training / sleep / water bars), today trackers with steppers, meals list, streak badges, plan for today.
- **Monitoring** status board (up / degraded / down with colour + icon + word, never colour alone), per-check response-time line + 30-day uptime bar,
  alert timeline, maintenance toggle.
- **Servers / Approvals** live read-only panels (containers table, disk/memory/load meters, logs viewer limited to allowed sources), action catalogue with
  risk badges, approvals inbox + history, audit trail; command in LTR mono block; TOTP step is its own dialog.
- **News** digest reader (headline cards, source filter chips, “save to notes”, “make a post”), sources manager in a sheet.
- **Content** board columns (ideas · drafts · awaiting approval · published), editor with Telegram-style and Instagram-style preview, week calendar.
- **Reports** archive as readable articles (kind filter, date list + reader), print-friendly.
- **Automations** rule list as sentences with inline editing, builder sheet (when / if / then), run log, dry-run.
- **Settings** two-pane: groups with icons (mobile: list that drills in), titled cards, per-type controls, sticky save bar only when dirty, “changed”
  dot + reset per field, lock for sensitive, TOTP dialog, search with highlights; special panels: memory, scheduled prompts, proposals, security,
  config/history, system & backups, voice.

## 6. Charts (`/js/charts.js`)
Tiny SVG helpers: `sparkline`, `bars`, `ring`, `meter`, `line`. Each chart has a title and a direct value label; colours only from tokens; readable in both themes.

## 7. Process
Demo data (`python -m katix.admin demo-seed`, gated by `KATIX_DEMO=1`, used only by `./shots.sh`) → per page: shoot 1440×900 and 390×844 in dark and
light → inspect images → list defects → fix → re-shoot (≥ 2 rounds) → zero console errors, zero 404s. Final screenshots live in `docs/screenshots/`.
