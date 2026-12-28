import { $, el } from "./dom.js";

export function toast(message, undo, tone = "") {
  const box = el("div", { class: `toast ${tone}` }, el("span", { text: message }));
  let timer;
  const close = () => { clearTimeout(timer); box.remove(); };
  const wait = () => { clearTimeout(timer); timer = setTimeout(close, undo ? 9000 : 5000); };
  if (undo) box.append(el("button", { type: "button", text: "Undo", onclick: () => { close(); undo(); } }));
  box.addEventListener("pointerenter", () => clearTimeout(timer));
  box.addEventListener("pointerleave", wait);
  box.addEventListener("focusin", () => clearTimeout(timer));
  box.addEventListener("focusout", wait);
  $("toasts").replaceChildren(box);       // only the newest, so Undo always means the last thing done
  wait();
}
