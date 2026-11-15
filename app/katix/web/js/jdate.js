// Jalali calendar helpers + a compact date(+time) picker. Uses Intl (persian calendar); no dependencies.
import { t as tt } from "/js/i18n.js";
import { h, Sheet, Button, Input } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { fa, dateOf, calendar } from "/js/fmt.js";
import { lang, isRtl } from "/js/i18n.js";
import { store } from "/js/store.js";

const F = new Intl.DateTimeFormat("en-u-ca-persian-nu-latn", { timeZone: "UTC", year: "numeric", month: "numeric", day: "numeric" });
export const jparts = (d) => { const p = Object.fromEntries(F.formatToParts(d).filter((x) => x.type !== "literal").map((x) => [x.type, parseInt(x.value, 10)])); return { y: p.year, m: p.month, d: p.day }; };
const utc = (y, m, d) => new Date(Date.UTC(y, m, d, 12));
export function fromJalali(jy, jm, jd) {
  let g = new Date(Date.UTC(jy + 621, 2, 21, 12) + ((jm - 1) * 30.44 + jd - 1) * 864e5);
  for (let i = 0; i < 12; i++) {
    const p = jparts(g), diff = (p.y - jy) * 372 + (p.m - jm) * 31 + (p.d - jd);
    if (!diff) return g;
    g = new Date(g.getTime() - Math.sign(diff) * 864e5);
  }
  return g;
}
export const monthLen = (jy, jm) => (jm <= 6 ? 31 : jm <= 11 ? 30 : jparts(fromJalali(jy, 12, 30)).m === 12 ? 30 : 29);
const MONTHS = [tt("jdate.1"), tt("jdate.2"), tt("jdate.3"), tt("jdate.4"), tt("jdate.5"), tt("jdate.6"), tt("jdate.7"), tt("jdate.8"), tt("jdate.9"), tt("jdate.10"), tt("jdate.11"), tt("jdate.12")];
const WD = [tt("jdate.13"), tt("jdate.14"), tt("jdate.15"), tt("jdate.16"), tt("jdate.17"), tt("jdate.18"), tt("jdate.19")];
export const iso = (d) => d.toISOString().slice(0, 10);
const addDays = (d, n) => new Date(d.getTime() + n * 864e5);
export const labelOf = (isoDate) => (isoDate ? dateOf(isoDate + "T12:00:00Z", { day: "numeric", month: "long" }) : "");
const WS = { saturday: 6, sunday: 0, monday: 1 };                                   // JS getUTCDay() of the first column
const gparts = (d) => ({ y: d.getUTCFullYear(), m: d.getUTCMonth() + 1, d: d.getUTCDate() });
const gmonthName = (m) => new Intl.DateTimeFormat(lang === "fa" ? "fa-IR-u-nu-arabext" : "en-GB", { month: "long", timeZone: "UTC" }).format(new Date(Date.UTC(2024, m - 1, 1)));
const gweekdays = (first) => Array.from({ length: 7 }, (_, i) => new Intl.DateTimeFormat(lang === "fa" ? "fa-IR" : "en-GB", { weekday: "narrow", timeZone: "UTC" }).format(new Date(Date.UTC(2024, 0, 7 + ((first + i) % 7), 12))));

// value: "YYYY-MM-DD" or "YYYY-MM-DD HH:MM" (Gregorian, Tehran local) or "". onpick(value|"")
export function datePicker({ value = "", withTime = true, onpick, placeholder = tt("jdate.20") } = {}) {
  let cur = value;
  const btn = Button({ variant: "outline", size: "sm", icon: "calendar", label: "", onclick: open });
  const paint = () => { btn.replaceChildren(icon("calendar"), h("span", {}, cur ? `${labelOf(cur.slice(0, 10))}${cur.length > 10 ? " · " + fa(cur.slice(11, 16)) : ""}` : placeholder)); btn.classList.remove("icon"); };
  function open() {
    const base = cur ? new Date(cur.slice(0, 10) + "T12:00:00Z") : new Date();
    const greg = calendar() === "gregory", wsDay = WS[(store.cfg && store.cfg.week_start) || (lang === "fa" ? "saturday" : "monday")];
    let view = greg ? gparts(base) : jparts(base);
    const title = h("b", {}), grid = h("div", { class: "cal" }), time = Input({ type: "time", value: cur.length > 10 ? cur.slice(11, 16) : "09:00", "aria-label": tt("jdate.21"), style: { width: "110px" } });
    const draw = () => {
      title.textContent = `${greg ? gmonthName(view.m) : MONTHS[view.m - 1]} ${fa(view.y)}`;
      const first = greg ? new Date(Date.UTC(view.y, view.m - 1, 1, 12)) : fromJalali(view.y, view.m, 1), off = greg ? (first.getUTCDay() - wsDay + 7) % 7 : (first.getUTCDay() + 1) % 7, today = iso(new Date());
      grid.replaceChildren(...(greg ? gweekdays(wsDay) : WD).map((w) => h("span", { class: "wd" }, w)), ...Array.from({ length: off }, () => h("span")));
      for (let d = 1; d <= (greg ? new Date(Date.UTC(view.y, view.m, 0)).getUTCDate() : monthLen(view.y, view.m)); d++) {
        const g = iso(addDays(first, d - 1));
        grid.append(h("button", { type: "button", class: "day" + (g === today ? " today" : "") + (cur.slice(0, 10) === g ? " sel" : ""), "aria-label": labelOf(g), onclick: () => pick(g) }, fa(d)));
      }
    };
    const pick = (g) => { cur = g ? g + (withTime ? " " + time.value : "") : ""; paint(); onpick && onpick(cur); s.close(); };
    const step = (n) => { view = { ...view, m: view.m + n }; if (view.m > 12) { view.m = 1; view.y++; } if (view.m < 1) { view.m = 12; view.y--; } draw(); };
    const preset = (t, n) => h("button", { type: "button", class: "chip", onclick: () => pick(iso(addDays(new Date(), n))) }, t);
    const nextB = Button({ icon: "chevron", variant: "ghost", size: "sm", title: tt("jdate.23"), onclick: () => step(1) }), prevB = Button({ icon: "back", variant: "ghost", size: "sm", title: tt("jdate.24"), onclick: () => step(-1) });
    const s = Sheet({ title: tt("jdate.22"), body: h("div", { class: "col" },
      h("div", { class: "row between" }, ...(isRtl ? [nextB, title, prevB] : [prevB, title, nextB])),
      grid, h("div", { class: "chips" }, preset(tt("jdate.25"), 0), preset(tt("jdate.26"), 1), preset(tt("jdate.27"), 2), preset(tt("jdate.28"), 7), h("button", { type: "button", class: "chip", onclick: () => pick("") }, tt("jdate.29"))),
      withTime ? h("div", { class: "row" }, h("span", { class: "muted" }, tt("jdate.21")), time) : null) });
    draw();
  }
  paint();
  // NOT Object.assign: it would copy the getter's value once ("") and the picked date was never returned (found by dialogs2-qa)
  Object.defineProperty(btn, "value", { get: () => cur, set: (v) => { cur = v; paint(); }, configurable: true });
  return btn;
}
