# Progress: status page redesign

Working log for [PLAN.md](PLAN.md). Newest decisions at the bottom of each step.

## Setup

- Baseline before any change: `venv/bin/pytest` 21 passed (1 DeprecationWarning from FastAPI's
  OpenTelemetry import, not ours); `ruff check .` and `ruff format --check .` clean.
- Branch: the cloud session that ran this plan could only push to
  `claude/eloquent-goldberg-yma83y`, not `overnight/vigil-ui`, so the work and the draft PR are
  on that branch. Rename it on GitHub if you want the planned name.
- Playwright: installed into `venv/` only (`venv/bin/pip install playwright`), not added to any
  requirements file. The session already had a Chromium, so screenshots were taken with
  `--browser /opt/pw-browsers/chromium`; on your machine run `venv/bin/playwright install chromium`
  once and leave `--browser` out.

### How to run what exists

```bash
venv/bin/python scripts/seed_demo.py demo.db --serve      # demo data on http://localhost:8000
venv/bin/python scripts/screenshots.py docs/design/after http://localhost:8000/
```

`seed_demo.py` rebuilds the file from scratch each run. The data is relative to when it ran
(open incident started 23 minutes earlier), so re-seed right before a demo. `--serve` starts the
app without the scheduler, so the made-up hosts are never checked. Without `--serve`, point the
normal app at the file with `DATABASE_URL=sqlite+aiosqlite:///demo.db`; the monitors are stored
as API monitors, so they survive whatever config file is loaded, but the scheduler will then
really check them and they will fail.

## Steps

### 1. Baseline: done

`docs/design/before/` holds the old page at 390, 1440 and 2560 px, light and dark, on the seeded
data. Incidents in the seed come from running the generated results through
`vigil.incidents.Tracker`, so they open and resolve exactly where the real engine would.

### 2. References: done

Seven screenshots in `docs/design/references/` with notes in its README: GitHub, a stock
Atlassian Statuspage (Jira's; status.atlassian.com itself is a hub of product cards, not a
status page), incident.io, Linear (incident.io-hosted, dark), Better Stack, Vercel, and a Grafana
service dashboard on play.grafana.org for the detail view.

Question for the owner: these are screenshots of other companies' pages. They are fine as design
notes on a branch, but you may want to drop the PNGs (keep the README) before the repo is public.

### 3. Style guide: done

`docs/design/style-guide.md`: six color tokens per theme plus five status colors, all set once
with `light-dark()`; contrast ratios were computed, not eyeballed (every text color is at least
4.5:1 on both page and panel backgrounds in both themes). IBM Plex Sans and Mono (OFL, latin
subset, five woff2 files, 100 KB total) are under `vigil/static/fonts/`, served by a new
`/static` mount. Plex was picked over a system stack because the numbers need a tabular mono that
looks the same on every OS, and over Inter because the plan bans it as a default.

### 4. Status page rebuild: done

- History bar: 90 segments of 16 minutes (the last 24 hours), not 90 days. Check results are
  pruned after 30 days by default and the seed has a week, so a daily bar would be two-thirds
  empty. `stats.history()` builds it from the rows `summarize` already fetched plus one query for
  incidents overlapping the window. Segments sit on a fixed 16-minute grid, so they don't shift
  on every reload.
- Segment colors follow the incident engine, not raw check ratios: an incident overlapping the
  window is an outage, failed checks without an incident are degraded, all passing is
  operational. A monitor checked less often than every 16 minutes (the hourly TLS check) would
  otherwise show mostly "no data", so a check carries over empty segments for 1.5 intervals.
- `/api/status` gained two fields, `state` and `history`; nothing was removed or renamed, so the
  old 48-slot `bar` and `latencies` are still there for existing consumers.
- Monitor states: operational, degraded (last check failed, no incident yet), outage (open
  incident), maintenance (paused), unknown (never checked). Shown as icon plus word everywhere.
- Banner headline and sentence come from `stats.overview()`.
- Hover or keyboard focus on a segment shows window, uptime, check count and incidents. Each bar
  is one tab stop; arrow keys, Home and End move along it (roving tabindex in `vigil.js`).
- On phones the bar shows the last 30 segments (8 hours) so each is wide enough to tap.
- Theme: `light-dark()` tokens follow the OS; the header button cycles auto, light, dark and
  saves the choice in `localStorage`. An inline script in `<head>` applies it before paint.

### 5. Monitor detail: done

`/monitors/{name}` (the route takes a path, so names containing `/` work): state, target and
check settings in words, a callout with the error while down or failing, uptime 24h/7d/30d,
p50/p95 over 24 hours, the response-time chart, this monitor's history bar, recent failures and
its incidents. Every monitor name on the status page links to it. Unknown names get a 404 page.

- The chart is inline SVG rendered on the server from the same `checks` rows the
  `/api/monitors/{name}/checks` endpoint serves, rather than fetched by script: it then works
  with JavaScript off and needs no second copy of the drawing code. `vigil/chart.py` reduces
  the day to 288 five-minute averages of passing checks (one point per check is noise at 900 px),
  splits the line where there's no data, shades incidents, marks failed checks along the bottom
  and draws p50/p95. All geometry is in percent, so the SVG stretches with
  `preserveAspectRatio="none"` and `vector-effect: non-scaling-stroke`, while axis labels are HTML
  and don't stretch.
- Recent failures fold repeats of the same error into one line ("HTTP 503, 23 checks,
  07:06-07:28") with `stats.failure_runs()`.
- p50/p95 come from `statistics.quantiles`; no numpy.

### 6. Incidents: done

- Open incidents are pinned between the banner and the monitors, one tinted panel each, with
  the monitor, cause, start time and a duration that `vigil.js` advances every 15 seconds
  (`data-since`, same wording as `notify.duration`).
- History lists the last 7 days, newest first, quiet days included as "No incidents" (the
  Statuspage convention: an empty day is information too). Each incident shows Resolved or
  Ongoing as icon and text, the monitor (linked), cause, time range and duration. Ongoing ones
  also appear under their day so today never reads "No incidents" during an outage.
- With no incidents in the whole window the list collapses to one empty-state line.
- 7 days, not 14: 14 rows of mostly "No incidents" pushed everything else off the page. The
  per-monitor page lists that monitor's last 50 incidents for anyone who needs to go further back.

### 7. Live updates: done

- `vigil.js` polls `/api/status` and `/api/incidents?open=true` every 30 s and rewrites the
  existing elements: row state and badge, the 90 segments and their tooltips, uptimes, the error
  line, the banner, the page title and the pinned open incidents. Rows are never rebuilt, so
  nothing jumps; the only height change allowed is the error line appearing or going away.
- The header shows "Updated 12 s ago", ticking every second. A failed poll leaves the last good
  data up and the age keeps growing, which is the honest signal that it's stale.
- Polling stops while the tab is hidden and runs once immediately when it comes back.
- Without JavaScript the page is the same server-rendered HTML, and a `<noscript>` meta refresh
  reloads it every 60 s. The theme button is hidden without script, since it can't work.
- Open incidents are rebuilt from a `<template>` the server renders with the same macro as the
  real rows, so the markup exists once.
- Not live: the incident history list and monitors added or removed after load. Both show up on
  the next page load. Rebuilding the history client-side would mean a second copy of its markup
  for something that changes a few times a week.
- The banner logic exists twice, `stats.overview()` and `overview()` in `vigil.js`. Adding a
  field to `/api/status` would have meant changing its top-level shape from a list to an object,
  which the plan rules out.
- `tests/test_browser.py` drives the real page in Chromium: in-place refresh, keyboard focus on
  segments, the theme toggle surviving a reload, and the page with JavaScript off. It skips when
  Playwright isn't installed, so CI (which doesn't install it) is unaffected. Locally:
  `venv/bin/pip install playwright && venv/bin/playwright install chromium`.

### 8. Accessibility and polish: done, with one gap

- Contrast was computed for every text color on every background it sits on, in both themes,
  including the tinted banner, callout and open-incident backgrounds: body text is at least 11:1,
  dim text at least 5.1:1, links at least 4.9:1, state-colored text (badges, error lines) at least
  4.8:1. Status segments and icons are at least 4.8:1 against the panel (3:1 needed). The one
  exception is the "no data" gray (1.6:1), which marks an absence and is always explained in
  words in the tooltip.
- Focus: a 2 px link-colored `:focus-visible` ring everywhere; bar segments get a ring offset by
  the panel color so it shows against any status color. Tab order is theme button, monitor links,
  one stop per bar.
- The banner headline is a polite live region, and the script only writes text that actually
  changed, so screen readers hear "Partial outage" when it happens and nothing on quiet polls.
- `prefers-reduced-motion` turns off the only transitions (segment color changes).
- Titles say the state: "Partial outage · Acme status", "Checkout API: Down · Acme status".
  SVG favicon in `vigil/static/favicon.svg`.
- 390 px: no sideways scrolling on the status page or detail pages (checked in
  `tests/test_browser.py`); long targets truncate with an ellipsis, errors wrap.
- Gap: I tried to run axe-core over both pages, but downloading it was blocked in this session,
  so there's no automated WCAG audit beyond the checks above. Worth running the axe browser
  extension once on your machine.

### 9. Screenshot loop: done (three rounds)

Final set in `docs/design/after/`: status page and two detail pages at 390, 1440 and 2560 px,
light and dark. `docs/status-page.png` is now the 1440 px light status page.

- Round 1: (1) 540 saturated green segments drowned out the few amber and red ones; operational
  segments are now muted (72% mix with the panel, still 3:1 against it) the way GitHub's are, so
  problems are what the eye lands on. (2) "Updated 0 s ago" in a monospace face looked broken;
  it's now sans and says "just now" under 5 s. (3) Chart x-axis labels collided at 390 px;
  every other one is hidden on phones.
- Round 2: (1) the detail page's incident table put a "Down" badge in the "Lasted" column; it
  now reads "Ongoing, 21m so far" like the status page, with a live duration. (2) At 2560 px the
  920 px column looked lost; from 1800 px it grows to 1040 px with 16 px text (style guide
  updated).
- Round 3: compared against the references and the style guide, nothing left that I'd rank
  above taste. Known and left: the ongoing incident appears in the banner sentence, the pinned
  panel, its row and the history list. That's the Statuspage convention, and each copy answers
  a different question (what's wrong, since when, which monitor, what happened today).

### 10. Wrap up: done

README: new screenshot, the status page and monitor page described as they are now, the demo
seed script, the browser tests and screenshot script, the updated `/api/status` description and
file tree. The PR description has before/after screenshots.

## Questions for the owner

1. Branch name: the work is on `claude/eloquent-goldberg-yma83y` because this session couldn't
   push `overnight/vigil-ui`.
2. Reference screenshots of other companies' status pages are committed under
   `docs/design/references/`. Drop the PNGs before making the repo public if that bothers you.
3. The history bar is 24 hours, not 90 days, because checks are pruned after 30 days. If you want
   a 90-day bar like GitHub's, the clean way is a small daily rollup table (checks, failures,
   incident minutes per monitor per day) written by the pruning job, so the long view outlives
   the raw checks.
4. axe-core couldn't be downloaded in this session; run an accessibility audit once locally.
5. The browser tests don't run in CI. Adding Playwright to the CI job would cost about a minute
   per run; say if you want it.
