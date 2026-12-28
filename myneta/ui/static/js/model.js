// What a section's status means and what can be done with it.
export const STATUS = {
  running: { label: "Crawling", icon: "running" }, pausing: { label: "Pausing", icon: "paused" },
  queued: { label: "Waiting", icon: "queued" }, paused: { label: "Paused", icon: "paused" },
  idle: { label: "Not started", icon: "idle" }, done: { label: "Done", icon: "done" },
};

const MONEY = ["Election expenses", "Party finances", "Electoral bonds"];
const KNOWN_AREAS = [
  { id: "lok-sabha", name: "Lok Sabha", groups: ["Lok Sabha"] },
  { id: "states", name: "State assemblies", groups: ["State assemblies"] },
  { id: "local", name: "Local bodies", groups: ["Local bodies"] },
  { id: "ministers", name: "Rajya Sabha and ministers", groups: ["Rajya Sabha and ministers"] },
  { id: "money", name: "Money and donations", groups: MONEY },
  { id: "setup", name: "Setup", groups: ["Setup"] },
];
export function areas(groups) {
  const known = new Set(KNOWN_AREAS.flatMap((a) => a.groups));
  return [...KNOWN_AREAS, ...groups.filter((g) => !known.has(g)).map((g) => ({ id: g, name: g, groups: [g] }))];
}

export const FILTERS = [
  { id: "all", name: "All", test: () => true },
  { id: "active", name: "Running and waiting", test: (s) => ["running", "pausing", "queued"].includes(s.status) },
  { id: "paused", name: "Paused", test: (s) => s.status === "paused" },
  { id: "idle", name: "Not started", test: (s) => s.status === "idle" },
  { id: "done", name: "Done", test: (s) => s.status === "done" },
  { id: "problems", name: "Problems", test: (s) => s.problems > 0 },
];

export const busy = (s) => s.status === "running" || s.status === "pausing";
export const canStart = (s) => ["idle", "paused"].includes(s.status) && s.pending > 0;
export const canPause = (s) => ["running", "queued"].includes(s.status);
export const begun = (s) => s.parsed > 0;
export const startWord = (s) => begun(s) || s.status === "paused" ? "Resume" : "Start";
export const left = (s) => Math.max(0, s.total - s.parsed - s.problems - s.missing);
/** Party, expense and bond pages lead to more pages, so their totals grow while they run. */
export const openEnded = (s) => ["party", "expenses", "bonds", "discovery"].includes(s.key);

export function percent(s) {
  if (s.status === "done") return 100;
  return Math.min(99, Math.floor((100 * (s.parsed + s.missing)) / Math.max(1, s.total)));
}
export const queueOf = (state) => state.sections.filter((s) => s.status === "queued").sort((a, b) => a.queue_position - b.queue_position);
/** What "Resume all" would start: it was running or waiting when everything stopped. */
export const heldIn = (state) => state.sections.filter((s) => s.held && s.pending > 0).sort((a, b) => a.queue_position - b.queue_position);
export const matches = (s, words) => {
  const text = `${s.title} ${s.state || ""} ${s.group_name} ${s.year || ""} ${s.key}`.toLowerCase();
  return words.every((w) => text.includes(w));
};
