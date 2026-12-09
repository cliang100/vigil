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
