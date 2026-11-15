import { t } from "/js/i18n.js";
import { h, Card, Button, Empty, Skeleton, Badge, toast, totpDialog, Tabs, Dot } from "/js/ui.js";
import { icon } from "/js/icons.js";
import { hostAssertion } from "/js/strong.js";
import { jget, send, errOf } from "/js/api.js";
import { ago, fa } from "/js/fmt.js";

const ST = { pending: [t("approvals.1"), "warn"], executed: [t("approvals.2"), "ok"], failed: [t("act.11"), "bad"], denied: [t("approvals.3"), ""], expired: [t("approvals.4"), ""], refused: [t("approvals.5"), "bad"], approved: [t("approvals.6"), "ok"] };

export async function render(ctx) {
  const root = h("div");
  let tab = "inbox";
  const load = async () => {
    const [items, audit] = await Promise.all([jget("/api/approvals", []), jget("/api/servers/audit", null)]);
    const pending = items.filter((a) => a.status === "pending"), hist = items.filter((a) => a.status !== "pending");
    const body = h("div");
    root.replaceChildren(h("div", { class: "page-h" }, h("div", {}, h("h2", {}, t("main.8")), h("div", { class: "sub" }, t("approvals.7"))), h("div", { class: "grow" }), Badge(t("approvals.8", { p0: fa(pending.length) }), pending.length ? "warn" : "")),
      Tabs([["inbox", t("approvals.9")], ["history", t("approvals.10")], ["audit", t("approvals.11")]], tab, (v) => { tab = v; draw(); }), h("div", { style: { height: "var(--s4)" } }), body);
    function draw() {
      body.replaceChildren();
      if (tab === "inbox") {
        if (!pending.length) body.append(h("div", { class: "card" }, Empty({ icon: "shield", title: t("approvals.12"), text: t("approvals.13") })));
        body.append(h("div", { class: "grid" }, pending.map(card)));
      } else if (tab === "history") body.append(Card({}, hist.length ? h("div", { class: "list" }, hist.map((a) => h("div", { class: "li" }, h("span", { class: "badge " + (ST[a.status]?.[1] || "") }, ST[a.status]?.[0] || a.status), h("pre", { class: "ltr cmd grow", style: { margin: 0 } }, a.preview), h("small", { class: "faint" }, ago(a.created_at))))) : Empty({ icon: "history", title: t("approvals.14") })));
      else body.append(Card({ title: t("approvals.15"), icon: "lock", desc: audit ? (audit.chain_ok ? t("approvals.16") : t("approvals.17")) : t("faceid.8") }, audit ? h("div", { class: "list" }, audit.entries.slice().reverse().slice(0, 40).map((e) => h("div", { class: "li" }, h("b", { style: { minWidth: "110px" } }, e.event), h("span", { class: "muted grow ltr trunc" }, JSON.stringify(e.detail)), h("small", { class: "faint num" }, new Date(e.ts * 1000).toLocaleTimeString("fa-IR"))))) : Empty({ icon: "alert", title: t("approvals.18") })));
    }
    draw();
  };
  function card(a) {
    const risky = a.risk === "risky";
    return h("section", { class: "card apcard2" }, h("header", {}, h("h3", {}, icon("shield"), a.action), h("div", { class: "grow" }), Badge(risky ? t("approvals.19") : t("approvals.20"), risky ? "bad" : "warn")),
      h("div", { class: "col", style: { gap: "6px" } }, h("div", { class: "chart-title" }, t("approvals.21")), h("pre", { class: "ltr cmd" }, a.preview)),
      a.reason ? h("div", { class: "muted" }, a.reason) : null, h("small", { class: "faint" }, t("approvals.22", { p0: a.requested_by === "brain" ? "Katix" : a.requested_by === "automation" ? t("labels.51") : t("labels.47"), p1: ago(a.created_at) })),
      h("div", { class: "row", style: { justifyContent: "flex-end" } }, Button({ label: t("approvals.23"), variant: "ghost", onclick: async () => { await send("POST", `/api/approvals/${a.id}/deny`); toast(t("approvals.3")); load(); } }),
        Button({ label: risky ? t("approvals.24") : t("approvals.25"), icon: "check", variant: "primary", onclick: async () => {
          let body = {}; if (risky) { const asr = await hostAssertion("executor", { kind: "approve", id: a.id }); if (asr) body = { executor_proof: { passkey: asr } }; else { const c = await totpDialog(t("approvals.26"), t("approvals.27"), "executor"); if (!c) return; body = { executor_totp: c }; } }
          const r = await send("POST", `/api/approvals/${a.id}/approve`, body); if (r.ok) { toast(t("approvals.28")); load(); } else toast(await errOf(r), "bad"); } })));
  }
  root.append(Skeleton(4, true));
  await load();
  ctx.every(10000, load);
  return root;
}
