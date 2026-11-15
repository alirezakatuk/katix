import { t as tt } from "/js/i18n.js";
import { h, Button, IconButton, Empty, Skeleton, Input, Textarea, confirmSheet, toast, Badge, Card } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { jget, send } from "/js/api.js";
import { ago } from "/js/fmt.js";

export async function render(ctx) {
  const root = h("div", { class: "split" });
  const listCol = h("div", { class: "listcol" }), edCol = h("div", { class: "edcol" });
  root.append(listCol, edCol);
  let notes = [], sel = null, q = "", tag = "", timer = null;
  const search = Input({ type: "search", placeholder: tt("notes.1"), "aria-label": tt("chat.6"), oninput: (e) => { q = e.target.value; load(); } });
  const tagsRow = h("div", { class: "chips" }), list = h("div", { class: "col", style: { gap: "var(--s2)" } });
  listCol.append(h("div", { class: "row" }, h("div", { class: "grow" }, search), Button({ icon: "plus", variant: "primary", title: tt("notes.2"), onclick: newNote })), tagsRow, list);
  async function load() {
    notes = await jget("/api/notes" + (q ? "?q=" + encodeURIComponent(q) : ""), []);
    const tags = [...new Set(notes.flatMap((n) => (n.tags || "").split(/[,\u060c]/).map((t) => t.trim()).filter(Boolean)))];
    tagsRow.replaceChildren(...tags.map((t) => h("button", { class: "chip", type: "button", "aria-pressed": String(tag === t), onclick: () => { tag = tag === t ? "" : t; load(); } }, icon("tag"), t)));
    drawList();
  }
  function drawList() {
    list.replaceChildren();
    const items = notes.filter((n) => !tag || (n.tags || "").includes(tag));
    if (!items.length) list.append(Empty({ icon: "notes", title: q ? tt("notes.3") : tt("notes.4"), text: q ? tt("notes.5") : tt("notes.6") }));
    items.forEach((n) => list.append(h("button", { class: "noteitem" + (sel && sel.id === n.id ? " on" : ""), type: "button", onclick: () => open(n) },
      h("b", {}, n.pinned ? icon("pin") : null, h("span", { class: "trunc" }, n.title || n.body.slice(0, 30))), h("p", {}, n.body), h("small", { class: "faint" }, ago(n.updated_at)))));
  }
  async function newNote() { const r = await send("POST", "/api/notes", { body: tt("notes.2"), title: "" }); const n = await r.json(); await load(); open(notes.find((x) => x.id === n.id) || n); }
  function open(n) {
    sel = n; root.classList.add("in-editor"); drawList();
    const title = Input({ class: "input title", value: n.title, placeholder: tt("goals.13"), "aria-label": tt("goals.13") }), body = Textarea({ value: n.body, "aria-label": tt("notes.7"), rows: 12 }), tags = Input({ value: n.tags, placeholder: tt("notes.8"), "aria-label": tt("notes.9") });
    const state = h("small", { class: "faint" }, tt("content.26"));
    const save = () => { state.textContent = tt("notes.10"); clearTimeout(timer); timer = setTimeout(async () => { const r = await send("PATCH", `/api/notes/${n.id}`, { title: title.value, body: body.value || " ", tags: tags.value }); state.textContent = r.ok ? tt("notes.11") : tt("notes.12"); load(); }, 600); };
    [title, body, tags].forEach((e) => e.addEventListener("input", save));
    edCol.replaceChildren(h("section", { class: "card editor" }, h("div", { class: "row" }, IconButton({ icon: "back", title: tt("notes.13"), onclick: () => { root.classList.remove("in-editor"); } }), h("div", { class: "grow" }), state,
      IconButton({ icon: "pin", title: n.pinned ? tt("notes.14") : tt("notes.15"), variant: n.pinned ? "primary" : "ghost", onclick: async () => { await send("PATCH", `/api/notes/${n.id}`, { pinned: !n.pinned }); n.pinned = n.pinned ? 0 : 1; await load(); open(notes.find((x) => x.id === n.id) || n); } }),
      IconButton({ icon: "trash", title: tt("automations.18"), onclick: async () => { if (await confirmSheet({ title: tt("notes.16"), text: n.title || n.body.slice(0, 40), confirm: tt("automations.18") })) { await send("DELETE", `/api/notes/${n.id}`); sel = null; edCol.replaceChildren(emptyEd()); root.classList.remove("in-editor"); load(); } } })), title, body, h("div", { class: "row" }, icon("tag"), h("div", { class: "grow" }, tags))));
  }
  const emptyEd = () => h("section", { class: "card", style: { height: "100%", justifyContent: "center" } }, Empty({ icon: "notes", title: tt("notes.17"), text: tt("notes.18") }));
  edCol.append(emptyEd());
  list.append(Skeleton(4, true));
  await load();
  if (ctx.q.new) newNote(); else if (notes[0] && matchMedia("(min-width:900px)").matches) open(notes[0]);
  return root;
}
