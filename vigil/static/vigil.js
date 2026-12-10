"use strict";

// Sun/moon toggle: follows the system until clicked, then remembers the choice.
function setupThemeToggle() {
  const button = document.querySelector(".theme");
  if (!button) return;
  const root = document.documentElement;
  const system = matchMedia("(prefers-color-scheme: dark)");
  const current = () => root.dataset.theme || (system.matches ? "dark" : "light");
  const show = () => {
    const theme = current();
    button.dataset.mode = theme;
    button.setAttribute("aria-label", theme === "dark" ? "Switch to light mode" : "Switch to dark mode");
  };
  button.addEventListener("click", () => {
    const next = current() === "dark" ? "light" : "dark";
    root.dataset.theme = next;
    try { localStorage.setItem("vigil-theme", next); } catch {}
    show();
  });
  system.addEventListener("change", show);
  show();
  button.hidden = false;
}

// One tab stop per bar; arrow keys move between its segments.
function setupBarKeys() {
  document.addEventListener("keydown", (event) => {
    const seg = event.target.closest?.(".seg");
    if (!seg) return;
    const segs = [...seg.parentElement.children].filter((s) => s.offsetParent !== null);
    const i = segs.indexOf(seg);
    const to = { ArrowLeft: i - 1, ArrowRight: i + 1, Home: 0, End: segs.length - 1 }[event.key];
    if (to === undefined || !segs[to]) return;
    event.preventDefault();
    seg.tabIndex = -1;
    segs[to].tabIndex = 0;
    segs[to].focus();
  });
}

// Same wording as vigil.notify.duration on the server.
function duration(ms) {
  const minutes = Math.floor(ms / 60000);
  if (minutes < 1) return "under a minute";
  const hours = Math.floor(minutes / 60);
  return hours ? `${hours}h ${minutes % 60}m` : `${minutes}m`;
}

function tickDurations() {
  for (const el of document.querySelectorAll("[data-since]")) {
    setText(el, duration(Date.now() - Date.parse(el.dataset.since)));
  }
}

// Live updates for the status page. The page is complete without this; it only keeps the
// server-rendered rows current, in place.

const POLL_MS = 30000;
const LABELS = {
  operational: "Operational",
  degraded: "Degraded",
  outage: "Down",
  maintenance: "Paused",
  unknown: "No data",
};
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

const pad = (n) => String(n).padStart(2, "0");
const hm = (d) => `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}`;
const day = (d) => `${MONTHS[d.getUTCMonth()]} ${pad(d.getUTCDate())}`;
const pct = (v) => (v === null ? "–" : v === 100 ? "100%" : `${v.toFixed(2)}%`);
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;

// Mirrors vigil.stats.overview.
function overview(monitors) {
  const named = (state) => monitors.filter((m) => m.state === state).map((m) => m.name);
  const down = named("outage");
  const failing = named("degraded");
  const paused = named("maintenance");
  const checked = monitors.length - paused.length - named("unknown").length;
  const parts = [];
  if (down.length) parts.push(`${down.length} of ${monitors.length} monitors down: ${down.join(", ")}.`);
  if (failing.length) parts.push(`Failing checks: ${failing.join(", ")}.`);
  if (paused.length) parts.push(`Paused: ${paused.join(", ")}.`);
  if (down.length) {
    return { state: "outage", headline: down.length === checked ? "Major outage" : "Partial outage", detail: parts.join(" ") };
  }
  if (failing.length) return { state: "degraded", headline: "Degraded service", detail: parts.join(" ") };
  if (!checked) return { state: "unknown", headline: "Waiting for the first checks", detail: parts.join(" ") };
  parts.unshift(`${checked} of ${monitors.length} monitors passing their checks.`);
  return { state: "operational", headline: "All systems operational", detail: parts.join(" ") };
}

// Writes only on change, so an unchanged poll touches nothing and the live region stays quiet.
function setText(el, text) {
  if (el.textContent !== text) el.textContent = text;
}

function setState(el, state) {
  el.dataset.state = state;
  const use = el.querySelector(":scope > svg use, :scope > .banner-head svg use");
  if (use) use.setAttribute("href", `#i-${state}`);
}

function setBadge(badge, state) {
  setState(badge, state);
  setText(badge.querySelector(".badge-text"), LABELS[state]);
}

function setSegment(el, seg) {
  el.dataset.state = seg.state || "none";
  const start = new Date(seg.start);
  const lines = el.querySelectorAll(".tip > *");
  setText(lines[0], `${day(start)}, ${hm(start)}–${hm(new Date(seg.end))}`);
  if (seg.checks) {
    const failed = seg.failed ? `, ${seg.failed} failed` : "";
    setText(lines[1], `${pct(seg.uptime)} uptime · ${plural(seg.checks, "check")}${failed}`);
  } else {
    setText(lines[1], seg.state ? "No check in this window; the previous one still applies" : "No checks");
  }
  setText(lines[2], seg.incidents ? plural(seg.incidents, "incident") : "No incidents");
}

function updateMonitor(row, m) {
  row.dataset.state = m.state;
  setBadge(row.querySelector(".badge"), m.state);
  row.querySelectorAll(".seg").forEach((el, i) => m.history[i] && setSegment(el, m.history[i]));
  for (const dd of row.querySelectorAll("[data-uptime]")) setText(dd, pct(m.uptime[dd.dataset.uptime]));
  const error = row.querySelector(".monitor-error");
  setText(error, m.last_error || "");
  error.hidden = !m.last_error;
}

function updateBanner(monitors) {
  const banner = document.querySelector(".banner");
  const o = overview(monitors);
  setState(banner, o.state);
  setText(banner.querySelector("h1"), o.headline);
  setText(banner.querySelector(".banner-detail"), o.detail);
  document.title = `${o.headline} · ${document.title.split(" · ").pop()}`;
}

function updateOpenIncidents(incidents) {
  const section = document.querySelector(".ongoing");
  const list = section.querySelector(".open-incidents");
  const template = section.querySelector("template");
  const items = incidents.map((i) => {
    const item = template.content.firstElementChild.cloneNode(true);
    const link = item.querySelector('[data-field="monitor"]');
    setText(link, i.monitor);
    link.href = `/monitors/${encodeURIComponent(i.monitor)}`;
    setText(item.querySelector('[data-field="cause"]'), i.cause);
    const started = item.querySelector('[data-field="started"]');
    started.dateTime = i.opened_at;
    setText(started, hm(new Date(i.opened_at)));
    item.querySelector("[data-since]").dataset.since = i.opened_at;
    return item;
  });
  list.replaceChildren(...items);
  setText(section.querySelector("h2"), incidents.length === 1 ? "Ongoing incident" : "Ongoing incidents");
  section.hidden = !incidents.length;
}

function showAge() {
  const el = document.querySelector("[data-updated]");
  if (!el) return;
  const seconds = Math.max(0, Math.round((Date.now() - Date.parse(el.dateTime)) / 1000));
  setText(el, seconds < 5 ? "just now" : seconds < 60 ? `${seconds} s ago` : `${Math.floor(seconds / 60)} min ago`);
}

async function refresh() {
  const [status, open] = await Promise.all(
    ["/api/status", "/api/incidents?open=true"].map(async (url) => {
      const res = await fetch(url, { headers: { Accept: "application/json" } });
      if (!res.ok) throw new Error(`${url}: HTTP ${res.status}`);
      return res.json();
    }),
  );
  const rows = new Map([...document.querySelectorAll(".monitor[data-name]")].map((r) => [r.dataset.name, r]));
  for (const m of status) {
    const row = rows.get(m.name);
    if (row) updateMonitor(row, m);
  }
  updateBanner(status);
  updateOpenIncidents(open);
  tickDurations();
  document.querySelector("[data-updated]").dateTime = new Date().toISOString();
  showAge();
}

function setupLiveUpdates() {
  if (!document.querySelector(".banner")) return;
  let timer = null;
  const schedule = () => {
    clearTimeout(timer);
    timer = document.hidden ? null : setTimeout(poll, POLL_MS);
  };
  const poll = async () => {
    try {
      await refresh();
    } catch (err) {
      // Leave the last good data up; the growing "updated ... ago" shows it's going stale.
      console.warn("status refresh failed", err);
    }
    schedule();
  };
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) schedule();
    else if (timer === null) poll();
  });
  schedule();
  showAge();
  setInterval(showAge, 1000);
}

setupThemeToggle();
setupBarKeys();
setInterval(tickDurations, 15000);
setupLiveUpdates();
