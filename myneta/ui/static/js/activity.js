// What happened: section events that survive a restart, and the live page stream.
import { onUpdate, redraw } from "./api.js";
import { $, attr, el, reconcile, show, text } from "./dom.js";
import { clock, dayName, readEvent, readPageLine } from "./format.js";

export function setUpActivity() {
  let view = "events", drawn = "";
  const pick = (id, name) => el("button", { type: "button", text: name, onclick: () => { view = id; redraw(); } });
  const tabs = { events: pick("events", "History"), pages: pick("pages", "Live pages") };
  const list = el("ol", { tabindex: "0", "aria-label": "Newest first" }), empty = el("p", { class: "empty" });
  $("activity").append(el("header", {}, el("h2", { id: "activity-title", text: "Activity" }), el("div", { class: "switch", role: "group", "aria-label": "Show" }, tabs.events, tabs.pages)), list, empty);

  const at = (line) => new Date(`${line.date}T${line.time}`);
  function eventItems(state) {
    const titles = new Map(state.sections.map((s) => [s.key, s.title])), items = [];
    let day = "";
    for (const [i, line] of [...state.events.entries()].reverse()) {
      const e = readEvent(line, (k) => titles.get(k) || k), key = /^Queued ([\w-]+)$/.exec(line.text)?.[1];
      if (!e || (key && state.events.slice(i + 1, i + 3).some((x) => x.text === `Started ${key}`))) continue;      // it started right away
      if (dayName(at(line)) !== day) items.push(el("li", { class: "day", text: day = dayName(at(line)) }));
      items.push(el("li", { class: e.tone }, el("time", { text: clock(at(line)) }), el("div", {}, el("b", { text: e.title }), e.note && el("small", { text: e.note }))));
    }
    return items;
  }
  const pageItems = (state) => [...state.pages].reverse().map((line) => {
    const p = readPageLine(line);
    return el("li", { class: p.ok ? "" : "bad" }, el("time", { text: line.time }), el("div", {}, p.url ? el("a", { href: p.url, target: "_blank", rel: "noreferrer", text: p.name }) : el("b", { text: p.name }),
      el("small", { text: p.ok ? `${p.seconds.toFixed(1)} seconds` : `${p.why}. ${p.again ? "It will try again." : ""}`.trim() })));
  });

  onUpdate(({ state }) => {
    if (!state) return;
    for (const [id, b] of Object.entries(tabs)) attr(b, "aria-pressed", id === view);
    const source = state[view], newest = source.at(-1), signature = `${view}${source.length}${newest ? newest.date + newest.time + newest.text : ""}`;
    if (signature === drawn) return;
    drawn = signature;
    const items = view === "events" ? eventItems(state) : pageItems(state), top = list.scrollTop;
    reconcile(list, items);
    list.scrollTop = top;
    show(list, items.length); show(empty, !items.length);
    text(empty, view === "events" ? "Nothing has happened yet." : "Pages appear here as they are read.");
  });
}
