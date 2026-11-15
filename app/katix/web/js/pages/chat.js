import { t as tt, lang } from "/js/i18n.js";
import { h, Button, IconButton, Empty, Skeleton, Sheet, Input, confirmSheet, toast, markdown, Badge, totpDialog, GuideCard, clear } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { hostAssertion } from "/js/strong.js";
import { api, send, jget, net, errOf } from "/js/api.js";
import { ago, fa } from "/js/fmt.js";
import { store } from "/js/store.js";
import { playBlob, stopAudio } from "/js/audio.js";

const SUGGEST = [tt("chat.1"), tt("chat.2"), tt("chat.3"), tt("chat.4")];
const CHIP_IC = { task: "tasks", note: "notes", goal: "goals", bell: "bell", server: "servers", shield: "shield", heart: "health", news: "news", content: "content", brain: "spark", settings: "settings", clock: "clock", tool: "tool" };
let audio = null;

export async function render(ctx) {
  const wide = matchMedia("(min-width:900px)").matches;
  const convId = ctx.params[0] ? Number(ctx.params[0]) : null;
  const root = h("div", { class: "chatpage" + (convId ? " in-thread" : "") });
  const list = h("aside", { class: "convs card" });
  const thread = h("section", { class: "thread card" });
  root.append(list, thread);
  let convs = [];
  const loadList = async (q = "") => {
    convs = await jget("/api/conversations" + (q ? "?q=" + encodeURIComponent(q) : ""), []);
    if (!q && !convId && !convs.length) root.classList.add("in-thread");       // first run on a phone: straight into the new conversation (welcome + composer), no empty list
    drawList(q);
  };
  const search = Input({ type: "search", placeholder: tt("chat.5"), "aria-label": tt("chat.6"), oninput: (e) => loadList(e.target.value) });
  function drawList() {
    clear(list);
    list.append(h("div", { class: "row" }, h("div", { class: "grow" }, search), Button({ icon: "plus", variant: "primary", title: tt("chat.7"), onclick: () => { location.hash = "#/chat"; } })));
    const items = h("div", { class: "list scroll" });
    if (!convs.length) items.append(Empty({ icon: "chat", title: tt("chat.8"), text: tt("chat.9") }));
    convs.forEach((c) => items.append(h("a", { class: "convitem" + (c.id === convId ? " on" : ""), href: "#/chat/" + c.id }, h("div", { class: "grow" }, h("div", { class: "trunc", style: { fontWeight: 600 } }, c.title || tt("chat.10")), h("small", { class: "faint" }, (c.channel === "telegram" ? tt("chat.11") : "") + ago(c.updated_at))),
      IconButton({ icon: "edit", title: tt("chat.12"), size: "sm", onclick: async (e) => { e.preventDefault(); e.stopPropagation(); renameSheet(c); } }))));
    list.append(items);
  }
  function renameSheet(c) {
    const inp = Input({ value: c.title });
    const s = Sheet({ title: tt("chat.13"), body: inp, actions: [Button({ label: tt("chat.14"), variant: "danger", onclick: async () => { s.close(); if (await confirmSheet({ title: tt("chat.15"), text: tt("chat.16"), confirm: tt("automations.18") })) { await send("DELETE", "/api/conversations/" + c.id); if (c.id === convId) location.hash = "#/chat"; loadList(); } } }),
      Button({ label: tt("automations.34"), variant: "primary", onclick: async () => { await send("PATCH", "/api/conversations/" + c.id, { title: inp.value }); s.close(); loadList(); } })] });
  }

  // ---- thread
  const msgs = h("div", { class: "msgs scroll", "aria-live": "polite" });
  const composer = buildComposer((text) => sendMsg(text), ctx);
  const head = h("header", { class: "thead" }, IconButton({ icon: "back", title: tt("chat.17"), cls: "backbtn", onclick: () => { location.hash = "#/chat"; } }), h("b", {}, tt("chat.18")), h("div", { class: "grow" }), Badge(tt("chat.19"), "accent"));
  thread.append(head, msgs, composer.el);
  let current = convId;
  async function open() {
    clear(msgs);
    if (!current) {
      msgs.append(h("div", { class: "welcome" }, h("div", { class: "art" }, icon("spark")), h("h3", {}, tt("chat.20", { p0: store.cfg.owner_name ? " " + store.cfg.owner_name : "" })), h("p", { class: "muted" }, tt("chat.21")),
        h("div", { class: "suggest" }, SUGGEST.map((t) => h("button", { class: "chip", type: "button", onclick: () => sendMsg(t) }, icon("spark"), t)))));
      return;
    }
    msgs.append(Skeleton(3, true));
    const ms = await jget(`/api/conversations/${current}/messages`, null);
    clear(msgs);
    if (!ms) { msgs.append(Empty({ icon: "alert", title: tt("chat.22") })); return; }
    ms.forEach((m) => msgs.append(bubble(m)));
    msgs.scrollTop = msgs.scrollHeight;
  }
  async function sendMsg(text) {
    text = text.trim(); if (!text || composer.busy) return;
    composer.setBusy(true);
    msgs.querySelector(".welcome")?.remove();
    msgs.append(bubble({ role: "user", content: text, tools: [] }));
    const live = bubble({ role: "assistant", content: "", tools: [] }, true);
    msgs.append(live.el); msgs.scrollTop = msgs.scrollHeight;
    let acc = "", isNew = !current, failed = false;
    try {
      const r = await api("/api/chat", { method: "POST", body: JSON.stringify({ text, conv_id: current }) });
      if (!r.ok) throw new Error(r.status);
      const rd = r.body.getReader(), dec = new TextDecoder(); let buf = "";
      for (;;) {
        const { value, done } = await rd.read(); if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const line = buf.slice(0, i); buf = buf.slice(i + 2);
          if (!line.startsWith("data: ")) continue;
          const ev = JSON.parse(line.slice(6));
          if (ev.type === "conv") current = ev.conv_id;
          else if (ev.type === "delta") { acc += ev.text; live.setText(acc); msgs.scrollTop = msgs.scrollHeight; }
          else if (ev.type === "tool") { live.addChip(ev); msgs.scrollTop = msgs.scrollHeight; }
          else if (ev.type === "error") { failed = true; live.fail(ev.message || tt("chat.23"), ev.guide); }
        }
      }
      if (!failed) live.done(acc);
    } catch { live.fail(tt("chat.24")); }
    composer.setBusy(false);
    if (isNew && current) { history.replaceState(null, "", "#/chat/" + current); root.classList.add("in-thread"); }
    loadList();
    if (store.cfg.ui.voice_autoplay && acc) speak(acc);
  }
  await loadList();
  await open();
  const pre = sessionStorage.getItem("katix_prompt");
  if (pre) { sessionStorage.removeItem("katix_prompt"); sendMsg(pre); }
  return root;
}

function bubble(m, live = false) {
  const el = h("div", { class: "msg " + m.role });
  const body = h("div", { class: "mbody" });
  const chips = h("div", { class: "chipsrow" });
  const foot = h("div", { class: "mfoot" });
  if (m.role === "assistant") { body.append(m.content ? markdown(m.content) : live ? h("span", { class: "typing" }, h("i"), h("i"), h("i")) : ""); el.append(h("div", { class: "avatar" }, icon("spark")), h("div", { class: "mcol" }, chips, body, foot)); }
  else { body.append(h("p", {}, m.content)); el.append(h("div", { class: "mcol" }, body)); }
  const addChip = (c) => {
    chips.append(h("span", { class: "toolchip" }, icon(CHIP_IC[c.kind] || "tool"), c.text));
    if (c.approval_id) chips.append(approvalCard(c.approval_id));
  };
  (m.tools || []).forEach(addChip);
  const speakBtn = () => foot.append(IconButton({ icon: "volume", title: tt("chat.25"), size: "sm", onclick: () => speak(body.textContent) }));
  if (m.role === "assistant" && m.content && store.cfg.modules.voice) speakBtn();
  if (!live) return el;
  return { el, addChip,
    setText: (t) => { clear(body); body.append(markdown(t), h("span", { class: "caret" })); },
    done: (t) => { clear(body); body.append(t ? markdown(t) : ""); if (t && store.cfg.modules.voice) speakBtn(); },
    fail: (msg, guide) => { clear(body); body.append(guide ? GuideCard(guide) : h("div", { class: "errline" }, icon("alert"), msg)); } };
}

// Inline approval card: exact command in an LTR block, approve / reject; risky asks for the executor code as its own step.
function approvalCard(id) {
  const card = h("div", { class: "apcard" }, Skeleton(2));
  (async () => {
    const items = await jget("/api/approvals", []);
    const a = items.find((x) => x.id === id);
    clear(card);
    if (!a) { card.append(h("small", { class: "faint" }, tt("chat.26"))); return; }
    const status = h("div");
    const paint = (a) => {
      clear(status);
      if (a.status === "pending") status.append(h("div", { class: "row" },
        Button({ label: a.risk === "risky" ? tt("approvals.24") : tt("chat.27"), icon: "shield", variant: "primary", size: "sm", onclick: async () => {
          let body = {}; if (a.risk === "risky") { const asr = await hostAssertion("executor", { kind: "approve", id: a.id }); if (asr) body = { executor_proof: { passkey: asr } }; else { const c = await totpDialog(tt("approvals.26"), tt("chat.28"), "executor"); if (!c) return; body = { executor_totp: c }; } }
          const r = await send("POST", `/api/approvals/${a.id}/approve`, body);
          if (r.ok) { toast(tt("approvals.28")); paint({ ...a, status: "executed" }); } else toast(await errOf(r), "bad");
        } }),
        Button({ label: tt("approvals.23"), variant: "ghost", size: "sm", onclick: async () => { await send("POST", `/api/approvals/${a.id}/deny`); paint({ ...a, status: "denied" }); } })));
      else status.append(Badge({ executed: tt("approvals.2"), denied: tt("approvals.3"), failed: tt("act.11"), expired: tt("approvals.4") }[a.status] || a.status, a.status === "executed" ? "ok" : "bad"));
    };
    card.append(h("div", { class: "row" }, icon("shield"), h("b", {}, tt("chat.29")), Badge(a.risk === "risky" ? tt("approvals.19") : tt("approvals.20"), a.risk === "risky" ? "bad" : "warn")), h("pre", { class: "ltr cmd" }, a.preview), a.reason ? h("small", { class: "muted" }, a.reason) : null, status);
    paint(a);
  })();
  return card;
}

async function speak(text) {
  stopAudio();
  const r = await send("POST", "/api/voice/speak", { text });
  if (!r.ok) { if ("speechSynthesis" in window) { const u = new SpeechSynthesisUtterance(text); u.lang = lang === "fa" ? "fa-IR" : "en-US"; speechSynthesis.speak(u); } else toast(tt("chat.30"), "warn"); return; }
  const ok = await playBlob(await r.blob());                       // one shared, gesture-unlocked <audio> element (iOS)
  if (!ok) toast(tt("chat.31"), "warn");
}
// iOS Safari records audio/mp4 (AAC); Chromium/Firefox record webm or ogg. Prefer what the platform supports; the server decodes all of them.
const pickMime = () => ["audio/mp4", "audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus"].find((m) => window.MediaRecorder && MediaRecorder.isTypeSupported && MediaRecorder.isTypeSupported(m)) || "";

function buildComposer(onSend) {
  const ta = h("textarea", { class: "textarea", rows: 1, placeholder: tt("chat.32"), "aria-label": tt("chat.33") });
  const grow = () => { ta.style.height = "auto"; ta.style.height = Math.min(160, ta.scrollHeight) + "px"; };
  ta.addEventListener("input", grow);
  ta.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); go(); } });
  const sendBtn = Button({ icon: "send", variant: "primary", title: tt("chat.34"), onclick: () => go() });
  const state = { busy: false };
  const info = h("div", { class: "recinfo hide", role: "status" });
  let rec = null, chunks = [], timer = null, t0 = 0;
  const mic = store.cfg.modules.voice && navigator.mediaDevices && window.MediaRecorder ? h("button", { class: "micbtn", type: "button", "aria-label": tt("chat.35"), title: tt("chat.35") }, icon("mic")) : null;
  async function start(e) {
    e.preventDefault(); if (rec) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      const mt = pickMime(); rec = mt ? new MediaRecorder(stream, { mimeType: mt }) : new MediaRecorder(stream); chunks = []; t0 = Date.now();
      rec.ondataavailable = (ev) => chunks.push(ev.data);
      rec.onstop = async () => {
        stream.getTracks().forEach((t) => t.stop()); clearInterval(timer); mic.classList.remove("rec");
        const blob = new Blob(chunks, { type: rec.mimeType || "audio/webm" }); rec = null;
        if (Date.now() - t0 < 600) { info.classList.add("hide"); return; }
        info.classList.remove("hide"); info.replaceChildren(h("span", { class: "typing" }, h("i"), h("i"), h("i")), tt("chat.36"));
        const r = await fetch("/api/voice/transcribe", { method: "POST", credentials: "same-origin", headers: { "Content-Type": blob.type, "X-CSRF": net.csrf }, body: blob });
        if (r.ok) { const t = (await r.json()).text; ta.value = (ta.value ? ta.value + " " : "") + t; grow(); ta.focus(); info.replaceChildren(icon("check"), tt("chat.37")); setTimeout(() => info.classList.add("hide"), 4000); }
        else info.replaceChildren(icon("alert"), await errOf(r));
      };
      rec.start(); mic.classList.add("rec"); info.classList.remove("hide");
      timer = setInterval(() => info.replaceChildren(h("span", { class: "recdot" }), tt("chat.38"), h("b", { class: "num" }, fa(Math.round((Date.now() - t0) / 1000)) + tt("chat.39"))), 250);
    } catch { info.classList.remove("hide"); info.replaceChildren(icon("alert"), tt("chat.40")); }
  }
  const stop = () => rec && rec.state === "recording" && rec.stop();
  if (mic) { mic.addEventListener("pointerdown", start); mic.addEventListener("pointerup", stop); mic.addEventListener("pointerleave", stop); mic.addEventListener("contextmenu", (e) => e.preventDefault()); }
  function go() { const t = ta.value; if (!t.trim() || state.busy) return; ta.value = ""; grow(); onSend(t); }
  const el = h("div", { class: "composer" }, info, h("div", { class: "row" }, mic, h("div", { class: "grow" }, ta), sendBtn));
  return { el, get busy() { return state.busy; }, setBusy(b) { state.busy = b; sendBtn.disabled = b; if (!b) ta.focus(); } };
}
