# Vigil style guide

The status page is read by two kinds of people: customers checking whether it's them or you, and
engineers in the middle of an incident. Both want the answer in the first screen, in words, with
the numbers one glance away. The look follows the dense, quiet status pages in
[references/](references/README.md) (incident.io, Vercel, GitHub) rather than marketing pages.

## Color

Every color is a CSS custom property set with `light-dark()`, so one declaration covers both
themes. `color-scheme` on `<html>` follows `prefers-color-scheme` unless the theme toggle has set
`data-theme`.

| Token | Light | Dark | Use |
| --- | --- | --- | --- |
| `--bg` | `#f6f7f9` | `#0d1117` | Page |
| `--surface` | `#ffffff` | `#151b23` | Panels, tooltips' text color in reverse |
| `--line` | `#dce1e7` | `#2a323d` | Panel borders, row hairlines, gridlines |
| `--text` | `#14181f` | `#e6e9ee` | Body text, numbers |
| `--dim` | `#58616d` | `#9aa4b1` | Labels, metadata, axis text |
| `--link` | `#175cd3` | `#6ea8ff` | Links, focus ring |

`--dim` is at least 5.5:1 on both `--bg` and `--surface` in both themes, so small text stays AA.

### Status

Status is always shown as icon **and** text. Color is the third cue, never the only one.

| State | Token | Light | Dark | Icon | Meaning |
| --- | --- | --- | --- | --- | --- |
| Operational | `--ok` | `#1a7f37` | `#3fb950` | check in circle | Last check passed, no open incident |
| Degraded | `--warn` | `#b25a00` | `#d29922` | exclamation in circle | Failing, but not yet `fail_after` times in a row |
| Outage | `--bad` | `#cf222e` | `#f85149` | cross in circle | Open incident |
| Maintenance | `--paused` | `#2b6cd4` | `#58a6ff` | pause in circle | Monitor paused |
| No data | `--none` | `#c3c9d1` | `#373f4a` | dashed circle | No check yet, or none in that window |

Light status colors are at least 4.5:1 on white and dark ones at least 4.5:1 on `--surface`, so
they also work as text and easily clear the 3:1 needed for icons and bar segments. No data is
deliberately low-contrast: it marks an absence, and the tooltip says so in words.

Tints (banner strip, open-incident panel) are `color-mix(in srgb, <status> 12%, var(--surface))`,
never a solid slab of status color with white text.

## Type

Self-hosted IBM Plex, served from `vigil/static/fonts/` (OFL). The page makes no third-party
requests.

- **IBM Plex Sans** 400, 500, 600 for text.
- **IBM Plex Mono** 400, 500 for numbers that get compared or scanned: uptime, latency, times,
  targets. Always `font-variant-numeric: tabular-nums` so columns of numbers line up.

| Step | Size / line height | Weight | Use |
| --- | --- | --- | --- |
| `--fs-title` | 22 / 28 | 600 | Page title |
| `--fs-lead` | 17 / 24 | 600 | Banner headline |
| `--fs-h2` | 15 / 20 | 600 | Section titles |
| `--fs-body` | 15 / 22 | 400, 500 for names | Body, monitor names |
| `--fs-small` | 13 / 18 | 400 | Metadata, labels, tooltip |
| `--fs-micro` | 12 / 16 | 400 mono | Chart axes, bar time labels |

## Space, size, shape

- Spacing steps of 4: `4 8 12 16 24 32 48`. Rows inside a panel get 16 px vertical padding, panels
  are 24 px apart, sections 48 px.
- Content column: `max-width: 920px`, centered, 16 px side padding below 600 px. From 1800 px it
  grows to 1040 px with 16 px body text, and no further; status pages are read, not filled.
- Radius: 6 px for panels and buttons, 2 px for bar segments, nothing rounder.
- Borders, not shadows. One 1 px `--line` border per panel; rows inside it are split by hairlines.
- History bar: 34 px tall on desktop, 28 px on phones, 2 px gap between segments.

## Motion

Only state changes move: a bar segment or icon color fading over 150 ms when live updates change
it. Nothing animates on load. `prefers-reduced-motion: reduce` turns all transitions off.

## Banned

The page must not look like a generated landing page. None of these:

- Purple or blue-to-purple gradients, glows, glassmorphism, blurred blobs.
- A grid of identical rounded cards with soft drop shadows, one per monitor.
- Emoji as icons, or icon fonts. Icons are inline SVG strokes.
- Fade-up or slide-in on every section as it scrolls into view.
- Inter or Roboto as the default face because nothing was chosen.
- Solid green hero banners with white text, giant centered "All systems go" headlines.
- Status shown by color alone, gray-on-gray text below AA, `#000` on `#fff`.
- Decorative illustrations, "Powered by" badges, marketing copy.
