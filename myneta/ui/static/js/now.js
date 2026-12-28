// The top panel: what is running, how fast, when it ends. When nothing runs, it offers the most useful next step.
import { onUpdate, store } from "./api.js";
import { pause, pauseAll, resumeAll, retry, start } from "./actions.js";
import { $, attr, el, icon, meter, reconcile, setIcon, show, text } from "./dom.js";
import { openDrawer } from "./drawer.js";
import { count, duration, finishTime, plural, readPageLine } from "./format.js";
import { begun, busy, canStart, heldIn, left, openEnded, percent, queueOf, startWord, STATUS } from "./model.js";

const BARS = 60;
const current = () => store.state.sections.find(busy);
const figure = (label) => { const value = el("dd"), note = el("dd", { class: "note" }); return { node: el("div", {}, el("dt", { text: label }), value, note), value, note }; };

export function setUpNow() {
  // ---- while something runs ----
  const stateIcon = icon("running"), stateText = el("span"), title = el("h2"), line = el("p", { class: "now-line" }), bar = meter("large");
  const done = figure("Read so far"), speed = figure("Speed"), time = figure("Time left"), trouble = figure("Problems");
  const stopText = el("span"), stop = el("button", { type: "button", class: "primary large", onclick: pauseAll }, icon("paused"), stopText);
  const only = el("button", { type: "button", class: "large", text: "Pause only this", onclick: () => pause([current()]) });
  const more = el("button", { type: "button", class: "large", text: "Details", onclick: () => openDrawer(current().key) });
  const bars = el("div", { class: "bars", "aria-hidden": true }), caption = el("figcaption"), last = el("p", { class: "last-page" });
  const live = el("div", { class: "now-live" },
    el("div", { class: "now-main" }, el("p", { class: "now-state" }, stateIcon, stateText), title, line),
    el("figure", { class: "scope" }, bars, caption, last),
    bar.node, el("dl", { class: "figures" }, done.node, speed.node, time.node, trouble.node), el("div", { class: "actions" }, stop, only, more));
  bars.append(...Array.from({ length: BARS }, () => el("i")));

  // ---- while nothing runs ----
  const idleTitle = el("h2"), idleLine = el("p", { class: "now-line" }), offers = el("div", { class: "offers" });
  const idle = el("div", { class: "now-idle" }, el("p", { class: "now-state" }, icon("paused"), el("span", { text: "Stopped" })), idleTitle, idleLine, offers);
  let offered = "";
  $("now").append(live, idle);

  // ---- the small copy in the header, once this panel has scrolled away ----
  const miniText = el("span", { class: "mini-text" }), miniBar = meter(), miniStop = el("button", { type: "button", onclick: pauseAll }, icon("paused"), "Pause");
  $("mini").append(miniText, miniBar.node, miniStop);
  let away = false;
  new IntersectionObserver(([e]) => { away = !e.isIntersecting; if (store.state) drawMini(); }, { rootMargin: "-64px 0px 0px" }).observe($("now"));

  function drawMini() {
    const s = current();
    show($("mini"), away && s);
    if (!s) return;
    text(miniText, `${s.title} ${percent(s)}%`);
    miniBar.set(s, `${s.title} progress`);
    show(miniStop, s.status === "running");
  }

  function drawScope(state) {
    const pages = state.pages.map(readPageLine).slice(-BARS), good = pages.filter((p) => p.ok).map((p) => p.seconds).sort((a, b) => a - b);
    [...bars.children].forEach((bar, i) => {
      const p = pages[i - (BARS - pages.length)];
      // Log scale: half a second is a short bar, thirty seconds a full one.
      bar.style.height = p ? `${p.ok ? Math.max(8, Math.min(100, 100 * (Math.log10(Math.max(0.3, p.seconds)) + 0.55) / 2.05)) : 100}%` : "2px";
      attr(bar, "class", p && !p.ok ? "bad" : p ? "on" : null);
    });
    const failed = pages.length - good.length, newest = pages.at(-1);
    text(caption, good.length ? `Last ${pages.length} pages: usually ${good[Math.floor(good.length / 2)].toFixed(1)} seconds each, ${failed ? `${failed} tried again` : "none failed"}` : "Waiting for the first page");
    text(last, newest ? `${newest.ok ? "Read" : "Retrying"} ${newest.name}` : "");
  }

  function drawLive(state, s) {
    const status = STATUS[s.status], waiting = queueOf(state), minutes = state.pages_per_minute ? left(s) / state.pages_per_minute : null;
    attr($("now"), "data-status", s.status);
    setIcon(stateIcon, status.icon);
    text(stateText, s.status === "pausing" ? state.switching && waiting.length ? `Switching to ${waiting[0].title}` : "Pausing" : "Crawling");
    text(title, s.title);
    const quiet = state.seconds_since_page > 60 && s.status === "running";
    const parts = s.status === "pausing" ? "Finishing the page it's on. This can take up to a minute."
      : quiet ? `No page for ${duration(state.seconds_since_page / 60)}. The site is slow or not answering; the crawler keeps trying.`
      : s.site_candidates ? `${count(s.candidates)} of ${count(s.site_candidates)} candidates saved`
      : s.candidates ? `${plural(s.candidates, "candidate")} saved` : "";
    text(line, parts); show(line, parts); line.classList.toggle("warn", quiet);
    bar.set(s, `${s.title} progress`);
    text(done.value, `${percent(s)}%`);
    text(done.note, `${count(s.parsed)} of ${count(s.total)} pages${openEnded(s) ? " found so far" : ""}`);
    text(speed.value, state.pages_per_minute ? count(Math.max(1, Math.round(state.pages_per_minute))) : "Measuring");
    text(speed.note, state.pages_per_minute ? "pages a minute" : "after a few pages");
    text(time.value, minutes === null ? "Measuring" : openEnded(s) ? duration(minutes).replace(" ", "+ ").replace("under+", "Under") : duration(minutes));
    text(time.note, minutes === null ? "" : openEnded(s) ? "more pages may turn up" : `done ${finishTime(minutes)}`);
    text(trouble.value, s.problems ? count(s.problems) : "None");
    text(trouble.note, s.problems ? "retry when it's done" : s.missing ? `${count(s.missing)} not on the site` : "");
    trouble.node.classList.toggle("bad", s.problems > 0);
    text(stopText, waiting.length ? "Pause everything" : "Pause");
    stop.disabled = s.status !== "running" && !state.switching;
    show(only, waiting.length); only.disabled = s.status !== "running";
    drawScope(state);
  }

  function drawIdle(state) {
    const discovery = state.sections.find((s) => s.key === "discovery");
    const why = state.sections.find((s) => s.status === "paused" && s.note && s.note !== "Paused when the app closed");
    const open = state.sections.filter(canStart).sort((a, b) => b.parsed - a.parsed || (b.year || 0) - (a.year || 0));
    const firstRun = discovery && canStart(discovery) && !begun(discovery), picks = firstRun ? [discovery] : open.slice(0, 3);
    const held = firstRun ? [] : heldIn(state);
    if (held.length > 1) picks.splice(0, picks.length, ...open.filter((s) => !s.held).slice(0, 2));
    const broken = state.sections.filter((s) => s.problems > 0);
    attr($("now"), "data-status", why ? "trouble" : "stopped");
    text(idleTitle, firstRun ? "Start by finding all elections" : why ? "The crawl stopped" : picks.length || held.length ? "Nothing is running" : broken.length ? "Finished, with some problem pages" : "Everything is collected");
    text(idleLine, firstRun ? "This reads the site's election list and fills in the sections below. It takes a few minutes."
      : why ? `${why.note}.` : picks.length || held.length ? "Your progress is saved. Carry on with one of these, or pick any section below."
      : broken.length ? "You can try those pages again." : "Every section below is done.");
    const retrying = !picks.length && !held.length, list = retrying ? broken.slice(0, 3) : picks;
    const signature = [...held, "|", ...list].map((s) => `${s.key}${s.parsed}${s.problems}`).join();
    if (signature === offered) return;
    offered = signature;
    const everything = held.length > 1 && el("button", { type: "button", class: "offer first", onclick: resumeAll }, icon("running"),
      el("span", {}, el("b", { text: `Resume all ${held.length}` }), el("small", { text: `${held[0].title}, then ${held.length === 2 ? held[1].title : `${held.length - 1} more`}` })));
    reconcile(offers, [everything, ...list.map((s, i) => el("button", { type: "button", class: `offer${i || everything ? "" : " first"}`, onclick: () => retrying ? retry(s) : start([s]) },
      icon("running"), el("span", {}, el("b", { text: !retrying ? `${startWord(s)} ${s.title}` : `Retry ${s.title}` }),
        el("small", { text: retrying ? plural(s.problems, "problem page") : begun(s) ? `${percent(s)}% done, ${plural(left(s), "page")} left` : "Not started" }))))].filter(Boolean));
  }

  onUpdate(({ state, connected }) => {
    $("now").classList.toggle("offline", connected === false);
    if (!state) return;
    const s = current();
    show(live, s); show(idle, !s);
    if (s) drawLive(state, s); else drawIdle(state);
    drawMini();
    document.title = connected === false ? "Not connected · MyNeta" : s ? `${percent(s)}% ${s.title} · MyNeta` : "Stopped · MyNeta";
    const colour = connected === false ? "%23ff7a6b" : s ? "%2345f0a0" : "%23ffbf47";
    attr($("favicon"), "href", `data:image/svg+xml,<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 16 16'><rect width='16' height='16' rx='3' fill='%23070b0e'/><path d='${s ? "M5 3.5v9l7-4.5z" : "M4.5 4h2.5v8H4.5zM9 4h2.5v8H9z"}' fill='${colour}'/></svg>`);
  });
}
