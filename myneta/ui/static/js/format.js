// Turns numbers, times, addresses and log lines into plain words.
export const count = (n) => n.toLocaleString("en-IN");
export const plural = (n, one, many = `${one}s`) => `${count(n)} ${n === 1 ? one : many}`;
export const bytes = (b) => b >= 1e9 ? `${(b / 1e9).toFixed(1)} GB` : b >= 1e6 ? `${Math.round(b / 1e6)} MB` : `${Math.ceil(b / 1e3)} KB`;

export function duration(minutes) {
  if (minutes < 1) return "under 1 min";
  if (minutes < 90) return `${Math.round(minutes)} min`;
  if (minutes < 48 * 60) { const h = minutes / 60; return `${h < 10 ? Math.round(h * 2) / 2 : Math.round(h)} hours`; }
  return `${Math.round(minutes / 1440)} days`;
}

const clockOf = (date) => date.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit" });
const dayKey = (date) => `${date.getFullYear()}-${date.getMonth()}-${date.getDate()}`;

export function dayName(date) {
  const away = new Date();
  if (dayKey(date) === dayKey(away)) return "Today";
  away.setDate(away.getDate() - 1);
  if (dayKey(date) === dayKey(away)) return "Yesterday";
  away.setDate(away.getDate() + 2);
  if (dayKey(date) === dayKey(away)) return "Tomorrow";
  return date.toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}
export const clock = clockOf;
export function finishTime(minutes) {
  const end = new Date(Date.now() + minutes * 60000), day = dayName(end);
  return day === "Today" ? `about ${clockOf(end)}` : `${day}, ${clockOf(end)}`;
}

/** "candidate.php?candidate_id=6795" -> "Candidate 6795" */
export function pageName(address) {
  let url;
  try { url = new URL(address); } catch { return address; }
  const q = url.searchParams, id = q.get("candidate_id"), page = q.get("page") ? `, page ${q.get("page")}` : "";
  if (url.pathname.endsWith("/expense.php")) return `Expenses of candidate ${id}`;
  if (id) return `Candidate ${id}`;
  if (q.get("constituency_id")) return `Constituency ${q.get("constituency_id")}`;
  if (url.pathname.startsWith("/party")) {
    const what = { donation: "donations", summary: "accounts", itr: "tax returns" }[q.get("action")] || q.get("action") || "page";
    return q.get("id") ? `Party ${q.get("id")} ${what}${q.get("year") ? ` ${q.get("year")}` : ""}${page}` : `Party list${page}`;
  }
  if (url.pathname.includes("/electoral_bonds")) {
    if (q.get("party")) return `Bonds given to ${q.get("party")}`;
    return `${url.pathname.includes("donor") ? "Bond donors" : "Bond parties"}${page}`;
  }
  if (q.get("state")) return "State page";
  return url.pathname.replaceAll("/", " ").trim() || "Home page";
}

function whyFailed(error) {
  if (/Page Not Found|\b404\b|\b410\b/.test(error)) return "The site doesn't have this page";
  if (/\b40[13]\b/.test(error)) return "The site refused access";
  if (/Timeout|timed out|took over/.test(error)) return "The site was too slow";
  if (/RemoteProtocolError|disconnected|ConnectError|ReadError/.test(error)) return "The site dropped the connection";
  if (/hidden data/.test(error)) return "The hidden part didn't open";
  if (/parse/.test(error)) return "The page couldn't be read";
  return "Something went wrong";
}

/** One line of the page log -> { ok, name, url, seconds, why } */
export function readPageLine(line) {
  const good = /^\w+ (https?:\S+) ([\d.]+)s$/.exec(line.text);
  if (good) return { ok: true, url: good[1], name: pageName(good[1]), seconds: Number(good[2]) };
  const url = (/https?:\S+/.exec(line.text) || [""])[0], again = /^download failed/.test(line.text) && !/giving up/.test(line.text);
  return { ok: false, url, name: pageName(url), again, why: whyFailed(line.text.split(" | ").slice(1).join(" ") || line.text) };
}

/** One line of the app log -> { tone, title, note }, or null when it is only of technical interest */
export function readEvent(line, titleOf) {
  const t = line.text;
  let m = /^(Finished|Paused|Error|Site trouble|Limit) (\S+): (\d+) pages read, (\d+) problems, (\d+) seconds(?: \(([^]*)\))?$/.exec(t);
  if (m) {
    const [, how, key, pages, , seconds, why] = m, trouble = how === "Error" || how === "Site trouble";
    const work = Number(pages) ? `${plural(Number(pages), "page")} in ${duration(Number(seconds) / 60)}` : "";
    return { tone: trouble ? "bad" : how === "Finished" ? "good" : "", title: `${trouble ? "Stopped" : how === "Limit" ? "Paused" : how} ${titleOf(key)}`,
      note: [work, why].filter(Boolean).join(". ") };
  }
  if ((m = /^Started (\S+)$/.exec(t))) return { tone: "", title: `Started ${titleOf(m[1])}` };
  if ((m = /^(Queued|Moved to the front:|Deleted \d+ raw pages from|Retrying \d+ problem pages in|Checking \d+ missing pages again in) (.+)$/.exec(t))) {
    const names = m[2].replace(/[\w-]+(?=,|$| and \d)/g, (k) => titleOf(k));
    return { tone: "", title: m[1] === "Queued" ? `Added to the queue: ${names}` : `${m[1]} ${names}` };
  }
  if ((m = /^(\d+) sections were left/.exec(t))) return { tone: "", title: "The crawler was reopened", note: `${plural(Number(m[1]), "section")} that had been running or waiting ${m[1] === "1" ? "is" : "are"} paused.` };
  if (t.startsWith("UI at ")) return { tone: "", title: "Crawler opened" };
  if (t.startsWith("Closing:")) return { tone: "", title: "Crawler closed" };
  if (line.level === "ERROR") return { tone: "bad", title: t };
  return null;
}
