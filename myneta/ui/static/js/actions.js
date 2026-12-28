// Everything a person can do to a section, with a short confirmation and an undo where that makes sense.
import { send, store } from "./api.js";
import { count, plural } from "./format.js";
import { busy } from "./model.js";
import { toast } from "./toast.js";

const names = (list) => list.length === 1 ? list[0].title : plural(list.length, "section");
const keysOf = (list) => list.map((s) => s.key);

async function run(action, list, message, undo) {
  if (!list.length) return;
  try {
    const changed = await send(action, keysOf(list));
    toast(changed ? message(changed) : `Nothing to change for ${names(list)}`, changed ? undo : undefined);
  } catch {
    toast("That didn't work. Check that the crawler window is still open.", undefined, "bad");
  }
}

export const start = (list) => {
  const wait = store.state.sections.some(busy) || list.length > 1;
  return run("resume", list, () => wait ? `Added to the queue: ${names(list)}` : `Started ${names(list)}`, () => run("pause", list, () => `Removed ${names(list)}`));
};
export const pause = (list) => run("pause", list, () => list.some(busy) ? `Pausing ${names(list)} after the current page` : `Removed from the queue: ${names(list)}`,
  () => unpause(list));
async function unpause(list) {
  // A section still finishing its page only needs "resume"; one that has stopped goes back to the front.
  const active = list.find((s) => busy(store.state.sections.find((x) => x.key === s.key)));
  if (active || !list.some(busy)) return run("resume", list, () => `Put back: ${names(list)}`);
  return run("run_now", list, () => `Continuing ${names(list)}`);
}
async function whole(action, message, undo) {
  try { const n = await send(action); toast(message(n), n ? undo : undefined); } catch { toast("That didn't work. Check that the crawler window is still open.", undefined, "bad"); }
}
export const pauseAll = () => whole("pause_all", (n) => n > 1 ? `Pausing everything. ${plural(n - 1, "waiting section")} will be remembered.` : "Pausing after the current page", resumeAll);
export const resumeAll = () => whole("resume_all", (n) => `Resumed ${plural(n, "section")}`);
export const runNow = (s) => run("run_now", [s], () => store.state.switching ? `Switching to ${s.title} after the current page` : `Started ${s.title}`);
export const runNext = (s) => run("run_next", [s], () => `${s.title} runs next`);
export const retry = (s) => run("retry", [s], (n) => `Trying ${plural(n, "page")} again in ${s.title}`);
export const retryMissing = (s) => run("retry_missing", [s], (n) => `Checking ${plural(n, "missing page")} again`);
export const deleteRaw = (s) => run("delete_raw", [s], (n) => `Deleted ${count(n)} saved pages. Your data is still there.`);
