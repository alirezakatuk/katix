// iOS only allows audio.play() inside a user gesture. We unlock ONE shared <audio> element on the first touch/click and reuse it for every reply.
let player = null, unlocked = false;
const SILENT = "data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAESsAABErAAABAAgAZGF0YQAAAAA=";
function ensure() { if (!player) { player = new Audio(); player.preload = "auto"; player.setAttribute("playsinline", ""); } return player; }
export function unlockAudio() {
  if (unlocked) return;
  const p = ensure();
  p.src = SILENT;
  p.play().then(() => { unlocked = true; p.pause(); }).catch(() => {});
}
["pointerdown", "touchend", "click", "keydown"].forEach((ev) => window.addEventListener(ev, unlockAudio, { once: false, passive: true }));
export function stopAudio() { if (player) { player.pause(); } }
export async function playBlob(blob) {
  const p = ensure(); p.pause();
  const url = URL.createObjectURL(blob);
  p.src = url; p.onended = () => URL.revokeObjectURL(url);
  try { await p.play(); return true; } catch { return false; }   // false = blocked: the UI shows a play button
}
export const audioUnlocked = () => unlocked;
