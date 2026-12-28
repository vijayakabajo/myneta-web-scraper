// "Up next": the sections waiting their turn, in order.
import { onUpdate, store } from "./api.js";
import { pause, resumeAll, runNext, runNow } from "./actions.js";
import { $, attr, el, icon, reconcile, show, text } from "./dom.js";
import { openDrawer } from "./drawer.js";
import { plural } from "./format.js";
import { begun, busy, heldIn, left, percent, queueOf } from "./model.js";

export function setUpQueue() {
  const total = el("span", { class: "count" }), list = el("ol"), empty = el("p", { class: "empty" });
  const back = el("button", { type: "button", onclick: resumeAll }), backText = el("p"), backBox = el("div", { class: "empty put-back" }, backText, back);
  const clear = el("button", { type: "button", class: "quiet", text: "Clear all", onclick: () => pause(queueOf(store.state)) });
  $("queue").append(el("header", {}, el("h2", { id: "queue-title", text: "Up next" }), total, clear), list, empty, backBox);
  const rows = new Map();

  function makeRow(key) {
    const section = () => store.state.sections.find((s) => s.key === key);
    const name = el("button", { type: "button", class: "link", onclick: () => openDrawer(key) }), note = el("small");
    const now = el("button", { type: "button", text: "Run now", onclick: () => runNow(section()) });
    const first = el("button", { type: "button", class: "quiet square", title: "Move to the top", onclick: () => runNext(section()) }, icon("top"));
    const remove = el("button", { type: "button", class: "quiet square", onclick: () => pause([section()]) }, icon("close"));
    return { node: el("li", {}, el("div", { class: "what" }, name, note), el("div", { class: "actions" }, now, first, remove)), name, note, now, first, remove };
  }

  onUpdate(({ state }) => {
    if (!state) return;
    const waiting = queueOf(state), running = state.sections.some(busy), held = heldIn(state);
    show(backBox, running && held.length);
    text(backText, `${plural(held.length, "section")} from your last queue ${held.length === 1 ? "is" : "are"} paused.`);
    text(back, held.length === 1 ? "Put it back" : `Put all ${held.length} back`);
    text(total, waiting.length ? String(waiting.length) : "");
    show(clear, waiting.length > 1); show(list, waiting.length); show(empty, !waiting.length && !(running && held.length));
    $("queue").classList.toggle("is-empty", !waiting.length && !(running && held.length));
    text(empty, running ? "Nothing is waiting. Start another section and it lines up here." : "Sections you start line up here and run one after another.");
    reconcile(list, waiting.map((s, i) => {
      if (!rows.has(s.key)) rows.set(s.key, makeRow(s.key));
      const row = rows.get(s.key);
      text(row.name, s.title);
      text(row.note, begun(s) ? `${percent(s)}% done, ${plural(left(s), "page")} left` : "Not started yet");
      show(row.first, i > 0);
      attr(row.now, "aria-label", `Run ${s.title} now`);
      attr(row.first, "aria-label", `Move ${s.title} to the top`);
      attr(row.remove, "aria-label", `Remove ${s.title} from the queue`);
      attr(row.remove, "title", "Remove from the queue");
      return row.node;
    }));
  });
}
