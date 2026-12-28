// Every section: pick an area, search or filter, then start and pause. State elections are one row per state.
import { onUpdate, redraw, store } from "./api.js";
import { pause, start } from "./actions.js";
import { $, attr, el, icon, meter, reconcile, setIcon, show, text } from "./dom.js";
import { openDrawer } from "./drawer.js";
import { count, plural } from "./format.js";
import { areas, begun, busy, canPause, canStart, FILTERS, matches, percent, startWord, STATUS } from "./model.js";

const ROWS_SHOWN = 10;                 // a longer list scrolls inside its own box
const REMEMBER = "myneta-area";

export function setUpLibrary() {
  let area = localStorage.getItem(REMEMBER), filter = "all", words = [];
  const nav = el("nav", { "aria-label": "Kinds of section" }), list = el("div", { class: "rows" }), empty = el("div", { class: "empty" });
  const emptyText = el("p"), emptyFix = el("button", { type: "button", onclick: reset });
  empty.append(emptyText, emptyFix);
  const search = el("input", { type: "search", id: "search", placeholder: "Find a state, year or name", "aria-label": "Find a section", autocomplete: "off", spellcheck: "false", "aria-keyshortcuts": "/" });
  const chips = el("div", { class: "filters", role: "group", "aria-label": "Show only" });
  const heading = el("h2"), summary = el("p", { class: "summary" });
  const startAll = el("button", { type: "button", onclick: () => start(shown().filter(canStart)) }), pauseAll = el("button", { type: "button", class: "quiet", onclick: () => pause(shown().filter(canPause)) });
  $("library").append(nav, el("div", { class: "browse" },
    el("div", { class: "find" }, el("label", { class: "prompt", for: "search", "aria-hidden": true, text: ">" }), search, el("kbd", { text: "/", title: "Press / to search" })),
    chips, el("header", {}, el("div", {}, heading, summary), el("div", { class: "actions" }, startAll, pauseAll)), list, empty));

  const tabs = new Map(), buttons = new Map(), rows = new Map();
  for (const f of FILTERS) {
    const n = el("span", { class: "count" }), b = el("button", { type: "button", class: "chip-filter", onclick: () => { filter = f.id; redraw(); } }, f.name, " ", n);
    buttons.set(f.id, { b, n }); chips.append(b);
  }

  // ---- finding ----
  const inArea = (a) => store.state.sections.filter((s) => a.groups.includes(s.group_name));
  const scope = () => words.length ? store.state.sections.filter((s) => matches(s, words)) : inArea(areas(store.state.groups).find((a) => a.id === area));
  const shown = () => scope().filter(FILTERS.find((f) => f.id === filter).test);
  function reset() { filter = "all"; search.value = ""; words = []; redraw(); search.focus(); }
  search.addEventListener("input", () => { words = search.value.toLowerCase().split(/\s+/).filter(Boolean); list.scrollTop = 0; redraw(); });
  search.addEventListener("keydown", (e) => { if (e.key === "Escape" && search.value) { e.preventDefault(); search.value = ""; words = []; redraw(); } });
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && !e.ctrlKey && !e.metaKey && !e.altKey && !document.querySelector("dialog[open]") && !e.target.closest("input, textarea")) { e.preventDefault(); search.focus(); search.select(); }
  });

  // ---- rows ----
  function sectionRow(s) {
    const key = `s:${s.key}`;
    if (!rows.has(key)) {
      const now = () => store.state.sections.find((x) => x.key === s.key);
      const mark = icon("idle"), name = el("button", { type: "button", class: "link", onclick: () => openDrawer(s.key) }), sub = el("small"), bar = meter(), pages = el("small"), status = el("span", { class: "status" });
      const go = el("button", { type: "button", onclick: () => start([now()]) }), stop = el("button", { type: "button", class: "quiet", text: "Pause", onclick: () => pause([now()]) });
      const look = el("button", { type: "button", class: "quiet", text: "Details", onclick: () => openDrawer(s.key) });
      const track = el("div", { class: "track" }, bar.node, pages);
      rows.set(key, { node: el("div", { class: "row" }, mark, el("div", { class: "what" }, name, sub), track, status, el("div", { class: "actions" }, go, stop, look)), mark, name, sub, bar, pages, status, go, stop, look, track });
    }
    const r = rows.get(key), status = STATUS[s.status];
    attr(r.node, "data-status", s.status);
    setIcon(r.mark, status.icon);
    text(r.name, s.title);
    const facts = [words.length && !s.title.includes(s.group_name) ? s.group_name : "", s.site_candidates ? `${count(s.candidates)} of ${count(s.site_candidates)} candidates` : s.candidates ? plural(s.candidates, "candidate") : "",
      s.problems ? plural(s.problems, "problem page") : ""].filter(Boolean).join(" · ");
    text(r.sub, facts); show(r.sub, facts); r.sub.classList.toggle("bad", s.problems > 0);
    show(r.bar.node, begun(s)); r.bar.set(s, `${s.title} progress`);
    text(r.pages, begun(s) ? s.status === "done" ? plural(s.parsed, "page") : `${percent(s)}% of ${plural(s.total, "page")}` : "");
    text(r.status, status.label);
    text(r.go, startWord(s)); attr(r.go, "aria-label", `${startWord(s)} ${s.title}`);
    attr(r.stop, "aria-label", `Pause ${s.title}`); attr(r.look, "aria-label", `Details of ${s.title}`);
    text(r.stop, s.status === "queued" ? "Remove" : "Pause");
    show(r.go, canStart(s)); show(r.stop, canPause(s)); show(r.look, !canStart(s) && !canPause(s));
    return r.node;
  }

  function yearButton(row, s) {
    if (!row.years.has(s.key)) {
      const mark = icon("idle"), label = el("span"), bar = el("i");
      row.years.set(s.key, { node: el("button", { type: "button", class: "year", onclick: () => openDrawer(s.key) }, mark, label, bar), mark, label, bar });
    }
    const y = row.years.get(s.key), status = STATUS[s.status], extra = /\(([^)]+)\)$/.exec(s.title);
    attr(y.node, "data-status", s.status);
    setIcon(y.mark, s.problems ? "alert" : status.icon);
    text(y.label, `${s.year || s.title}${extra ? ` ${extra[1]}` : ""}`);
    y.bar.style.width = `${begun(s) && s.status !== "done" ? Math.max(4, percent(s)) : 0}%`;
    const about = `${s.title}: ${status.label.toLowerCase()}${begun(s) && s.status !== "done" ? `, ${percent(s)}%` : ""}${s.candidates ? `, ${plural(s.candidates, "candidate")}` : ""}${s.problems ? `, ${plural(s.problems, "problem page")}` : ""}`;
    attr(y.node, "aria-label", about); attr(y.node, "title", about);
    return y.node;
  }

  function stateRow(name, members) {
    const key = `g:${name}`;
    if (!rows.has(key)) {
      const label = el("b", { text: name }), sub = el("small"), box = el("div", { class: "years" }), go = el("button", { type: "button" }), stop = el("button", { type: "button", class: "quiet" });
      const r = { label, sub, box, go, stop, years: new Map(), members: [], node: el("div", { class: "row state" }, el("div", { class: "what" }, label, sub), box, el("div", { class: "actions" }, go, stop)) };
      go.addEventListener("click", () => start(r.members.filter(canStart)));
      stop.addEventListener("click", () => pause(r.members.filter(canPause)));
      rows.set(key, r);
    }
    const r = rows.get(key), startable = members.filter(canStart), pausable = members.filter(canPause), done = members.filter((s) => s.status === "done").length;
    r.members = members;
    text(r.sub, `${done} of ${members.length} done`); show(r.sub, done);
    reconcile(r.box, members.map((s) => yearButton(r, s)));
    text(r.go, startable.length === 1 ? `Start ${startable[0].year}` : startable.length === members.length ? "Start all" : `Start other ${startable.length}`);
    attr(r.go, "aria-label", startable.length === 1 ? `Start ${startable[0].title}` : `Start ${startable.length} elections in ${name}`);
    text(r.stop, pausable.some(busy) ? "Pause" : "Remove"); attr(r.stop, "aria-label", `${pausable.some(busy) ? "Pause" : "Remove"} ${name}`);
    show(r.go, startable.length); show(r.stop, !startable.length && pausable.length);
    return r.node;
  }

  function fit() {
    // Measured, because some rows are taller.
    const all = [...list.children], top = (r) => r.getBoundingClientRect().top;
    list.style.maxHeight = all.length > ROWS_SHOWN ? `${top(all[ROWS_SHOWN]) - top(all[0])}px` : "";
  }
  window.addEventListener("resize", fit);

  onUpdate(({ state }) => {
    if (!state) return;
    const every = areas(state.groups);
    if (!every.some((a) => a.id === area)) {
      const live = state.sections.find(busy);
      area = (live && every.find((a) => a.groups.includes(live.group_name)) || every[0]).id;
    }
    reconcile(nav, every.map((a) => {
      if (!tabs.has(a.id)) {
        const n = el("span", { class: "count" });
        tabs.set(a.id, { n, b: el("button", { type: "button", onclick: () => { area = a.id; localStorage.setItem(REMEMBER, area); filter = "all"; search.value = ""; words = []; list.scrollTop = 0; redraw(); } }, el("span", { text: a.name }), n) });
      }
      const { b, n } = tabs.get(a.id), inside = inArea(a), done = inside.filter((s) => s.status === "done").length;
      text(n, `${done}/${inside.length}`); attr(n, "aria-label", `${done} of ${inside.length} done`);
      attr(b, "aria-current", !words.length && a.id === area ? "true" : null);
      b.classList.toggle("live", inside.some(busy));
      return b;
    }));

    const pool = scope(), visible = shown();
    for (const f of FILTERS) {
      const { b, n } = buttons.get(f.id), found = pool.filter(f.test).length;
      text(n, count(found)); attr(b, "aria-pressed", f.id === filter); b.disabled = !found && f.id !== filter && f.id !== "all";
    }
    const done = visible.filter((s) => s.status === "done").length, startable = visible.filter(canStart).length, pausable = visible.filter(canPause).length;
    text(heading, words.length ? "Search results" : every.find((a) => a.id === area).name);
    text(summary, `${plural(visible.length, "section")}${done ? `, ${count(done)} done` : ""}`);
    text(startAll, `Start all ${count(startable)}`); show(startAll, startable > 1);
    text(pauseAll, `Pause all ${count(pausable)}`); show(pauseAll, pausable > 1);

    const states = new Map(), flat = [];
    for (const s of visible) if (s.group_name === "State assemblies" && s.state) states.set(s.state, [...(states.get(s.state) || []), s]); else flat.push(s);
    reconcile(list, [...flat.map(sectionRow), ...[...states].map(([name, members]) => stateRow(name, members))]);
    show(list, visible.length); show(empty, !visible.length);
    text(emptyText, words.length ? `Nothing matches “${search.value.trim()}”.` : `No sections here are ${FILTERS.find((f) => f.id === filter).name.toLowerCase()}.`);
    text(emptyFix, words.length ? "Clear search" : "Show all");
    fit();
  });
}
