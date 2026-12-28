// The side panel for one section: progress, what it holds, problem pages and every action.
import { details, onUpdate, store } from "./api.js";
import { deleteRaw, pause, retry, retryMissing, runNext, runNow, start } from "./actions.js";
import { $, attr, el, icon, meter, setIcon, show, text } from "./dom.js";
import { bytes, clock, count, dayName, pageName, plural } from "./format.js";
import { begun, busy, canPause, canStart, left, percent, startWord, STATUS } from "./model.js";

const PROBLEMS = {
  download: ["Couldn't be downloaded", "The site was slow or dropped the connection five times. Trying again usually works."],
  unreadable: ["Couldn't be read", "These are saved on your PC. Trying again reads the saved copy, without downloading."],
  missing: ["Not on the site", "The site links to these pages but doesn't have them, so there is nothing to collect."],
};
let key = null, loaded = null, loadedAt = 0;
let parts = null;
const section = () => store.state.sections.find((s) => s.key === key);

export function openDrawer(k) {
  key = k; loaded = null; loadedAt = 0;
  draw();
  if (!$("drawer").open) $("drawer").showModal();
  $("drawer").scrollTop = 0;
  (parts.actions.querySelector("button:not([hidden])") || parts.close).focus();
  load();
}

async function load() {
  const asked = key;
  loadedAt = Date.now();
  try { const d = await details(asked); if (asked === key) { loaded = d; draw(); } }
  catch { if (asked === key && !loaded) { loaded = "failed"; draw(); } }
}

export function setUpDrawer() {
  const box = $("drawer"), act = (label, fn, cls = "") => el("button", { type: "button", class: cls, text: label, onclick: () => fn(section()) });
  parts = {
    mark: icon("idle"), status: el("span"), title: el("h2", { id: "drawer-title" }), note: el("p", { class: "now-line warn" }), bar: meter("large"), pages: el("p", { class: "summary" }),
    close: el("button", { type: "button", class: "quiet square", "aria-label": "Close", title: "Close", onclick: () => box.close() }, icon("close")),
    go: act("Start", (s) => start([s]), "primary"), now: act("Run now", runNow), next: act("Run next", runNext), stop: act("Pause", (s) => pause([s])),
    holds: el("dl", { class: "holds" }), problems: el("div", { class: "problems" }), saved: el("p"), wipe: act("Delete saved pages", askDelete, "danger"),
  };
  parts.actions = el("div", { class: "actions" }, parts.go, parts.stop, parts.now, parts.next);
  parts.storage = el("section", {}, el("h3", { text: "Saved pages" }), parts.saved, parts.wipe);
  parts.problemTitle = el("h3");
  parts.problemBox = el("section", {}, parts.problemTitle, parts.problems);
  box.append(el("div", { class: "drawer-body" },
    el("header", {}, el("p", { class: "now-state" }, parts.mark, parts.status), parts.close), parts.title, parts.note, parts.bar.node, parts.pages, parts.actions,
    el("section", {}, el("h3", { text: "What's in your database" }), parts.holds), parts.problemBox, parts.storage));
  box.addEventListener("click", (e) => { if (e.target === box) box.close(); });
  box.addEventListener("close", () => { if (!box.open) key = null; });      // it can arrive after the next one has opened
  onUpdate(({ state }) => {
    if (!state || !box.open || !key) return;
    if (Date.now() - loadedAt > 9000) load();
    draw();
  });
}

function draw() {
  const s = section(), p = parts, status = STATUS[s.status], running = store.state.sections.some(busy);
  attr($("drawer"), "data-status", s.status);
  setIcon(p.mark, status.icon); text(p.status, status.label); text(p.title, s.title);
  const note = s.status === "paused" && s.note !== "Paused when the app closed" ? s.note : "";
  text(p.note, note || ""); show(p.note, note);
  show(p.bar.node, begun(s)); p.bar.set(s, `${s.title} progress`);
  text(p.pages, !begun(s) ? "Not started. Its size shows once the first page is read."
    : s.status === "done" ? `All ${plural(s.parsed, "page")} read` : `${count(s.parsed)} of ${plural(s.total, "page")} read (${percent(s)}%), ${count(left(s))} left`);

  text(p.go, `${startWord(s)}${running ? " in turn" : ""}`); show(p.go, canStart(s));
  show(p.now, (canStart(s) && running) || s.status === "queued");
  show(p.next, s.status === "queued" && s.queue_position > 1);
  text(p.stop, s.status === "queued" ? "Remove from queue" : "Pause"); show(p.stop, canPause(s));
  show(p.actions, p.actions.querySelector("button:not([hidden])"));

  drawHolds(s); drawProblems(s);
  text(p.saved, s.raw_bytes ? `${bytes(s.raw_bytes)} of page copies. They let me re-read pages after a fix, without downloading again.`.replace("me ", "the crawler ") : "No page copies are saved.");
  show(p.wipe, s.status === "done" && s.raw_bytes > 0);
}

let holdsShown = "";
function drawHolds(s) {
  const rows = [];
  if (loaded === "failed") rows.push(["Couldn't load this", "Close and open again"]);
  else if (!loaded) rows.push(["Loading", ""]);
  else {
    if (loaded.candidates) {
      rows.push(["Candidates", s.site_candidates ? `${count(loaded.candidates)} of ${count(s.site_candidates)}` : count(loaded.candidates)],
        ["Winners marked", count(loaded.winners)], ["Constituencies", count(loaded.constituencies)]);
      if (loaded.assets_checked) rows.push(["Asset totals", loaded.assets_differ ? `${count(loaded.assets_differ)} of ${count(loaded.assets_checked)} don't add up` : `All ${count(loaded.assets_checked)} add up`]);
    } else if (!begun(s)) rows.push(["Nothing yet", ""]);
    else rows.push(["Pages read", count(s.parsed)]);
    const when = loaded.finished_at || loaded.last_page_at;
    if (when) { const d = new Date(when); rows.push([loaded.finished_at ? "Finished" : "Last page", `${dayName(d)}, ${clock(d)}`]); }
  }
  const signature = JSON.stringify(rows);
  if (signature === holdsShown) return;
  holdsShown = signature;
  parts.holds.replaceChildren(...rows.map(([k, v]) => el("div", {}, el("dt", { text: k }), el("dd", { text: v }))));
}

let problemsShown = "";
function drawProblems(s) {
  const list = loaded && loaded !== "failed" ? loaded.problems : [], signature = `${s.key}${s.status}${JSON.stringify(list)}`;
  show(parts.problemBox, list.length);
  if (signature === problemsShown) return;
  problemsShown = signature;
  const idle = !canPause(s) && s.status !== "pausing", real = list.filter((p) => p.kind !== "missing");
  text(parts.problemTitle, real.length ? "Problem pages" : "Missing pages");
  parts.problems.replaceChildren(...["download", "unreadable", "missing"].flatMap((kind) => list.filter((p) => p.kind === kind)).map((p) => {
    const [name, why] = PROBLEMS[p.kind];
    return el("details", { class: p.kind === "missing" ? "" : "bad" }, el("summary", {}, el("b", { text: name }), el("span", { class: "count", text: count(p.count) })), el("p", { text: why }),
      el("ul", {}, ...p.urls.map((u) => el("li", {}, el("a", { href: u, target: "_blank", rel: "noreferrer", text: pageName(u) })))),
      p.count > p.urls.length && el("p", { text: `and ${count(p.count - p.urls.length)} more` }),
      p.kind === "missing" && idle && el("button", { type: "button", class: "quiet", text: "Check them again anyway", onclick: () => retryMissing(section()) }));
  }), ...(real.length ? [idle ? el("button", { type: "button", class: "primary", text: `Retry ${plural(real.reduce((n, p) => n + p.count, 0), "page")}`, onclick: () => retry(section()) })
    : el("p", { class: "summary", text: "You can retry these once this section stops." })] : []));
}

function askDelete(s) {
  const box = $("confirm"), no = el("button", { type: "button", text: "Keep them", onclick: () => box.close() });
  box.replaceChildren(el("h2", { id: "confirm-title", text: `Delete ${bytes(s.raw_bytes)} of saved pages?` }),
    el("p", { text: `Your ${s.title} data stays in the database. If a mistake in reading it is found later, the pages would have to be downloaded again.` }),
    el("div", { class: "actions" }, no, el("button", { type: "button", class: "danger", text: "Delete saved pages", onclick: () => { box.close(); deleteRaw(s); } })));
  box.showModal(); no.focus();
}
