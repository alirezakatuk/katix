import { t } from "/js/i18n.js";
export const NAV = [
  { id: "today", label: t("jdate.25"), icon: "today", group: t("jdate.25") },
  { id: "chat", label: t("main.1"), icon: "chat", group: t("jdate.25") },
  { id: "tasks", label: t("main.2"), icon: "tasks", group: t("nav.1"), module: "tasks" },
  { id: "notes", label: t("main.3"), icon: "notes", group: t("nav.1"), module: "notes" },
  { id: "goals", label: t("main.4"), icon: "goals", group: t("nav.1"), module: "goals" },
  { id: "health", label: t("main.5"), icon: "health", group: t("nav.1"), module: "health" },
  { id: "monitor", label: t("main.6"), icon: "monitor", group: t("nav.2"), module: "monitoring" },
  { id: "servers", label: t("main.7"), icon: "servers", group: t("nav.2"), module: "servers" },
  { id: "approvals", label: t("main.8"), icon: "approvals", group: t("nav.2"), module: "servers" },
  { id: "manager", label: t("main.12"), icon: "spark", group: t("nav.2"), module: "manager" },
  { id: "news", label: t("main.9"), icon: "news", group: t("main.10"), module: "news" },
  { id: "content", label: t("main.10"), icon: "content", group: t("main.10"), module: "content" },
  { id: "reports", label: t("main.11"), icon: "reports", group: t("nav.3"), module: "reports" },
  { id: "automations", label: t("labels.51"), icon: "automations", group: t("nav.3"), module: "automations" },
  { id: "sections", label: t("main.14"), icon: "menu", group: "" },
  { id: "settings", label: t("main.15"), icon: "settings", group: "" },
];
export const TABS = ["today", "tasks", "chat", "health"];   // "chat" is rendered as the centre action
