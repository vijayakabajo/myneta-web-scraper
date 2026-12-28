import { onUpdate, refresh } from "./api.js";
import { setUpActivity } from "./activity.js";
import { $, el, reconcile, show, text } from "./dom.js";
import { setUpDrawer } from "./drawer.js";
import { count } from "./format.js";
import { setUpLibrary } from "./library.js";
import { setUpNow } from "./now.js";
import { setUpQueue } from "./queue.js";

const EVERY = 2500;                    // milliseconds between updates

function setUpFrame() {
  const make = (label) => { const value = el("dd"); return { value, node: el("div", {}, el("dt", { text: label }), value) }; };
  const people = make("Candidates saved"), pages = make("Pages read"), disk = make("Disk free");
  reconcile($("vitals"), [people.node, pages.node, disk.node]);
  onUpdate(({ state, connected }) => {
    const low = state && state.disk_free_gb !== null && state.disk_free_gb < state.disk_needed_gb;
    text($("banner"), connected === false ? "Can't reach the crawler. Double-click start.bat to open it. This page reconnects by itself."
      : low ? `Only ${state.disk_free_gb} GB of disk space is left, and the crawl needs ${state.disk_needed_gb} GB. Free up some space, then resume.` : "");
    show($("banner"), $("banner").textContent);
    if (!state) return;
    const sum = (field) => count(state.sections.reduce((n, s) => n + s[field], 0));
    text(people.value, sum("candidates")); text(pages.value, sum("parsed"));
    text(disk.value, state.disk_free_gb === null ? "Unknown" : `${state.disk_free_gb} GB`);
    disk.node.classList.toggle("bad", low);
  });
}

setUpFrame(); setUpDrawer(); setUpNow(); setUpQueue(); setUpLibrary(); setUpActivity();
await refresh();
setInterval(refresh, EVERY);
document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(); });
