// Small helpers for building and updating the page. Updates touch only what changed, so focus and scroll stay put.
export const $ = (id) => document.getElementById(id);

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (value === undefined || value === null || value === false) continue;
    if (name === "class") node.className = value;
    else if (name === "text") node.textContent = value;
    else if (name.startsWith("on")) node.addEventListener(name.slice(2), value);
    else node.setAttribute(name, value === true ? "" : value);
  }
  node.append(...children.filter(Boolean));
  return node;
}

export function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  svg.append(document.createElementNS("http://www.w3.org/2000/svg", "use"));
  setIcon(svg, name);
  return svg;
}
export const setIcon = (svg, name) => attr(svg.firstChild, "href", `#i-${name}`);

export const text = (node, value) => { if (node.textContent !== value) node.textContent = value; };
export const show = (node, visible) => { if (node.hidden === !!visible) node.hidden = !visible; };
export function attr(node, name, value) {
  if (value === null || value === undefined) node.removeAttribute(name);
  else if (node.getAttribute(name) !== String(value)) node.setAttribute(name, value);
}

/** Make `parent` hold exactly `nodes`, moving only the ones out of place. */
export function reconcile(parent, nodes) {
  const wanted = new Set(nodes);
  for (const child of [...parent.children]) if (!wanted.has(child)) child.remove();
  nodes.forEach((node, i) => { if (parent.children[i] !== node) parent.insertBefore(node, parent.children[i] || null); });
}

/** A progress bar drawn as a strip of cells. */
export function meter(className = "") {
  const good = el("span", { class: "good" }), bad = el("span", { class: "bad" });
  const node = el("div", { class: `meter ${className}`, role: "progressbar", "aria-valuemin": 0, "aria-valuemax": 100 }, good, bad);
  return {
    node,
    set(section, label) {
      const total = Math.max(1, section.total), share = (n) => `${Math.min(100, (100 * n) / total)}%`;
      good.style.width = share(section.parsed + section.missing);
      bad.style.width = share(section.problems);
      attr(node, "aria-valuenow", Math.floor((100 * section.parsed) / total));
      attr(node, "aria-label", label);
      attr(node, "data-status", section.status);
    },
  };
}
