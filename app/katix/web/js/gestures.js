import { isEditing } from "/js/viewport.js";
// Touch gestures (all disabled while the user is typing: they must never compete with the keyboard/scroll-into-view): swipe on list rows (with undo handled by the caller) and pull-to-refresh. CSSOM only (strict CSP).
export const haptic = (ms = 10) => { try { navigator.vibrate && navigator.vibrate(ms); } catch { /* unsupported */ } };

// opts: { start: {label, cls, fn}, end: {label, cls, fn} }  — "start" = swipe toward the start edge (right in RTL)
export function swipeRow(row, opts) {
  let x0 = 0, y0 = 0, dx = 0, active = false, locked = false;
  const inner = row;
  const bgS = document.createElement("div"), bgE = document.createElement("div");
  [[bgS, opts.start, "s"], [bgE, opts.end, "e"]].forEach(([b, o, k]) => { if (!o) return; b.className = `swipe-bg ${k} ${o.cls || ""}`; b.textContent = o.label; });
  const wrap = document.createElement("div"); wrap.className = "swipe";
  wrap.append(opts.start ? bgS : "", opts.end ? bgE : "", inner);
  const dir = () => (getComputedStyle(document.documentElement).direction === "rtl" ? -1 : 1);
  inner.addEventListener("pointerdown", (e) => { if (e.pointerType === "mouse" || isEditing() || e.target.closest("button,a,input,textarea,select")) return; x0 = e.clientX; y0 = e.clientY; dx = 0; active = true; locked = false; });
  inner.addEventListener("pointermove", (e) => {
    if (!active) return;
    const mx = e.clientX - x0, my = e.clientY - y0;
    if (!locked) { if (Math.abs(my) > 12 && Math.abs(my) > Math.abs(mx)) { active = false; return; } if (Math.abs(mx) > 12) { locked = true; inner.setPointerCapture(e.pointerId); } else return; }
    dx = mx; inner.style.transition = "none"; inner.style.transform = `translateX(${Math.max(-140, Math.min(140, dx))}px)`;
    bgS.style.opacity = (dx * dir() > 0 ? 0 : 1) * Math.min(1, Math.abs(dx) / 80); bgE.style.opacity = (dx * dir() > 0 ? 1 : 0) * Math.min(1, Math.abs(dx) / 80);
    // RTL: swiping right (dx>0) moves toward the START edge
  });
  const end = () => {
    if (!active) return; active = false;
    inner.style.transition = "transform var(--t) var(--ease)"; inner.style.transform = "";
    bgS.style.opacity = bgE.style.opacity = 0;
    if (Math.abs(dx) > 80) { const towardStart = dx * dir() > 0 ? false : true; const o = towardStart ? opts.start : opts.end; if (o) { haptic(14); o.fn(); } }
  };
  inner.addEventListener("pointerup", end); inner.addEventListener("pointercancel", end);
  return wrap;
}

export function pullToRefresh(container, onRefresh) {
  let y0 = 0, pulling = false, dist = 0;
  const ind = document.createElement("div"); ind.className = "ptr"; ind.textContent = "↓";
  container.prepend(ind);
  container.addEventListener("touchstart", (e) => { if (!isEditing() && window.scrollY <= 0 && e.touches.length === 1) { y0 = e.touches[0].clientY; pulling = true; dist = 0; } }, { passive: true });
  container.addEventListener("touchmove", (e) => { if (!pulling) return; if (isEditing()) { pulling = false; ind.style.height = "0px"; return; } dist = e.touches[0].clientY - y0; if (dist > 0 && window.scrollY <= 0) { ind.style.height = Math.min(64, dist / 2) + "px"; ind.style.opacity = Math.min(1, dist / 120); ind.textContent = dist > 110 ? "↻" : "↓"; } else { pulling = false; } }, { passive: true });
  container.addEventListener("touchend", async () => { if (!pulling) return; pulling = false; const go = dist > 110; ind.style.height = go ? "40px" : "0px"; if (go) { haptic(12); ind.textContent = "…"; try { await onRefresh(); } finally { ind.style.height = "0px"; ind.style.opacity = 0; } } else ind.style.opacity = 0; });
}
