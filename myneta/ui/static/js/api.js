// Talks to the crawler and shares the newest state with every part of the page.
const listeners = [];
export const store = { state: null, connected: null };

export const onUpdate = (fn) => listeners.push(fn);
export const redraw = () => listeners.forEach((fn) => fn(store));

let running = null;
export function refresh() {
  running ??= (async () => {
    try {
      const r = await fetch("/api/state", { signal: AbortSignal.timeout(20000) });
      if (!r.ok) throw new Error(r.status);
      store.state = await r.json();
      store.connected = true;
    } catch { store.connected = false; }
    running = null;
    redraw();
  })();
  return running;
}

/** Returns how many sections (or pages) changed. Throws when the crawler can't be reached. */
export async function send(action, keys = null) {
  const r = await fetch("/api/action", {
    method: "POST", headers: { "Content-Type": "application/json", "X-MyNeta": "1" }, body: JSON.stringify(keys ? { action, keys } : { action }),
  });
  if (!r.ok) throw new Error(r.status);
  const { changed } = await r.json();
  if (running) await running;            // that answer may have been read before our change
  await refresh();
  return changed;
}

export async function details(key) {
  const r = await fetch(`/api/sections/${encodeURIComponent(key)}`);
  if (!r.ok) throw new Error(r.status);
  return r.json();
}
