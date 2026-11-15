// Tiny IndexedDB helper shared by the page and the service worker (same database name). Stores: kv, outbox, share, cache.
export const DB = "katix";
export function open() {
  return new Promise((res, rej) => {
    const r = indexedDB.open(DB, 2);
    r.onupgradeneeded = () => { const d = r.result; for (const s of ["kv", "share", "cache"]) if (!d.objectStoreNames.contains(s)) d.createObjectStore(s); if (!d.objectStoreNames.contains("outbox")) d.createObjectStore("outbox", { keyPath: "id" }); };
    r.onsuccess = () => res(r.result); r.onerror = () => rej(r.error);
  });
}
const tx = async (store, mode, fn) => { const d = await open(); return new Promise((res, rej) => { const t = d.transaction(store, mode), s = t.objectStore(store), r = fn(s); t.oncomplete = () => res(r && r.result); t.onerror = () => rej(t.error); }); };
export const get = (store, key) => tx(store, "readonly", (s) => s.get(key));
export const put = (store, key, val) => tx(store, "readwrite", (s) => (key === null ? s.put(val) : s.put(val, key)));
export const del = (store, key) => tx(store, "readwrite", (s) => s.delete(key));
export const all = (store) => tx(store, "readonly", (s) => s.getAll());
export const clearStore = (store) => tx(store, "readwrite", (s) => s.clear());
export async function wipeAll() { for (const s of ["kv", "share", "cache", "outbox"]) { try { await clearStore(s); } catch { /* ignore */ } } }
