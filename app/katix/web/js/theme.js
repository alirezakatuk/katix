// Appearance settings -> design tokens, live.
export const ACCENTS = ["#6ea8ff", "#5eead4", "#a78bfa", "#f2b84b", "#fb7185", "#4ade80"];
function ink(hex) {
  const n = parseInt(hex.slice(1), 16), [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4; });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b > 0.32 ? "#06101f" : "#ffffff";
}
export function applyTheme(ui) {
  const r = document.documentElement;
  if (!ui) return;
  if (ui.theme === "auto") r.removeAttribute("data-theme"); else r.setAttribute("data-theme", ui.theme);
  if (/^#[0-9a-f]{6}$/i.test(ui.accent)) { r.style.setProperty("--accent", ui.accent); r.style.setProperty("--accent-ink", ink(ui.accent)); }
  r.setAttribute("data-size", ui.font_size); r.setAttribute("data-density", ui.density);
  const meta = document.querySelector('meta[name=theme-color]');
  if (meta) meta.setAttribute("content", getComputedStyle(r).getPropertyValue("--bg").trim() || "#0b0f17");
}
