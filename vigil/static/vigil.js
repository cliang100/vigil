"use strict";

const THEMES = ["auto", "light", "dark"];

function setupThemeToggle() {
  const button = document.querySelector(".theme");
  if (!button) return;
  const root = document.documentElement;
  const show = () => { button.textContent = `Theme: ${root.dataset.theme || "auto"}`; };
  button.addEventListener("click", () => {
    const next = THEMES[(THEMES.indexOf(root.dataset.theme || "auto") + 1) % THEMES.length];
    if (next === "auto") delete root.dataset.theme;
    else root.dataset.theme = next;
    try {
      if (next === "auto") localStorage.removeItem("vigil-theme");
      else localStorage.setItem("vigil-theme", next);
    } catch {}
    show();
  });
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
    el.textContent = duration(Date.now() - Date.parse(el.dataset.since));
  }
}

setupThemeToggle();
setupBarKeys();
setInterval(tickDurations, 15000);
