import { t as tt } from "/js/i18n.js";
import { h, trackOverlay } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send } from "/js/api.js";
import { NAV } from "/js/nav.js";
import { moduleOn, store } from "/js/store.js";

let open = false, schema = null;
export function openPalette(prefill = "") {
  if (open) return; open = true;
  const input = h("input", { placeholder: tt("palette.1"), "aria-label": tt("palette.2"), autocomplete: "off", value: prefill });
  const ul = h("ul", { role: "listbox" });
  const ov = h("div", { class: "overlay", style: { alignItems: "flex-start" }, onclick: (e) => { if (e.target === ov) close(); } }, h("div", { class: "palette", role: "dialog", "aria-modal": "true", "aria-label": tt("palette.3") },
    h("div", { class: "q" }, icon("search"), input), ul, h("div", { class: "foot" }, h("span", {}, tt("palette.4")), h("span", {}, tt("palette.5")), h("span", {}, tt("palette.6")))));
  let untrack = () => {};
  const close = () => { untrack(); ov.remove(); open = false; document.removeEventListener("keydown", key); };
  let items = [], sel = 0;
  const hl = (t, q) => { if (!q) return t; const i = t.indexOf(q); if (i < 0) return t; return [t.slice(0, i), h("span", { class: "mark" }, q), t.slice(i + q.length)]; };
  const go = (hash) => () => { close(); location.hash = hash; };
  const build = async (q) => {
    q = q.trim();
    const r = [];
    NAV.filter((n) => moduleOn(n.module) && (!q || n.label.includes(q))).forEach((n) => r.push({ ic: n.icon, t: n.label, k: tt("palette.7"), run: go("#/" + n.id) }));
    const acts = [["plus", tt("palette.8"), tt("palette.9"), go("#/tasks?new=1")], ["plus", tt("palette.10"), tt("palette.9"), go("#/notes?new=1")], ["moon", store.cfg && store.cfg.ui.theme === "light" ? tt("palette.11") : tt("palette.12"), tt("palette.13"), async () => { close(); await send("PUT", "/api/settings", { changes: { "ui.theme": store.cfg.ui.theme === "light" ? "dark" : "light" } }); const { loadCfg } = await import("/js/store.js"); loadCfg(); }]];
    acts.filter(([, t]) => !q || t.includes(q)).forEach(([i, t, k, run]) => r.push({ ic: i, t, k, run }));
    if (q.length > 1) {
      if (!schema) schema = (await jget("/api/settings/schema", { settings: [] })).settings;
      schema.filter((s) => s.label.includes(q) || s.key.includes(q)).slice(0, 6).forEach((s) => r.push({ ic: "settings", t: s.label, k: tt("palette.14"), run: go("#/settings/" + s.group + "?q=" + encodeURIComponent(s.label)) }));
      r.push({ ic: "spark", t: tt("palette.ask", { q }), k: tt("main.1"), run: () => { close(); sessionStorage.setItem("katix_prompt", q); location.hash = "#/chat"; } });
    }
    items = r.slice(0, 12); sel = 0; paint(q);
  };
  const paint = (q) => { ul.replaceChildren(...items.map((it, i) => h("li", { role: "option", "aria-selected": String(i === sel), onclick: it.run, onmouseenter: () => { sel = i; ul.querySelectorAll("li").forEach((l, j) => l.setAttribute("aria-selected", String(j === i))); } }, icon(it.ic), h("span", {}, hl(it.t, q)), h("small", {}, it.k)))); };
  const key = (e) => {
    if (e.key === "Escape") close();
    else if (e.key === "ArrowDown") { sel = Math.min(items.length - 1, sel + 1); paint(input.value.trim()); e.preventDefault(); }
    else if (e.key === "ArrowUp") { sel = Math.max(0, sel - 1); paint(input.value.trim()); e.preventDefault(); }
    else if (e.key === "Enter" && items[sel]) { items[sel].run(); e.preventDefault(); }
  };
  input.addEventListener("input", () => build(input.value));
  document.addEventListener("keydown", key);
  document.body.append(ov); untrack = trackOverlay(ov, ul); input.focus({ preventScroll: true }); build(prefill);
}
document.addEventListener("keydown", (e) => { if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); openPalette(); } });
