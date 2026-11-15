// Viewport handling, deliberately minimal (the previous version fought iOS: it called window.scrollTo(0,0) on every visualViewport event while a field was focused,
// toggled layout classes on scroll events and hid the tab bar, so the page jumped while typing).
// Rules now: the document scrolls naturally; the top bar is sticky; the bottom bar is sticky (it just sits behind the keyboard); NO scroll manipulation here;
// the only thing that follows the keyboard is the chat page height via --vvh, and only on visualViewport *resize* (never on scroll), throttled to one frame.
export const editable = (el) => !!el && (el.tagName === "TEXTAREA" || el.tagName === "SELECT" || (el.tagName === "INPUT" && !["checkbox", "radio", "button", "range", "file", "submit"].includes(el.type)) || el.isContentEditable);
export const isEditing = () => editable(document.activeElement);
export function initViewport() {
  const vv = window.visualViewport, root = document.documentElement;
  let raf = 0;
  const apply = () => {
    raf = 0;
    const h = vv ? vv.height : window.innerHeight;
    root.style.setProperty("--vvh", Math.round(h) + "px");
    document.body.classList.toggle("kb-open", !!vv && isEditing() && window.innerHeight - vv.height > 100);   // used by the chat page only (CSS)
  };
  const schedule = () => { if (raf) return; raf = 1; requestAnimationFrame(() => raf && apply()); setTimeout(() => raf && apply(), 40); };
  if (vv) vv.addEventListener("resize", schedule);          // not "scroll": that fires continuously while the user pans/scrolls with the keyboard open
  document.addEventListener("focusin", schedule); document.addEventListener("focusout", () => setTimeout(schedule, 80));
  window.addEventListener("orientationchange", () => setTimeout(schedule, 250));
  apply();
}
