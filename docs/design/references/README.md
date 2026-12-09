# References

Captured 2026-12-09 at 1440 px, first screen only. What to take from each, and what to leave.

- `githubstatus.png` (githubstatus.com): take the 90-segment bar with uptime between the "90 days ago" and "Today" labels, and the status icon at the right of each row. Skip the illustrated hero and the two-column grid, which halves the bar width.
- `atlassian-statuspage.png` (Jira, a stock Atlassian Statuspage): take the plain bordered list of components with the state as text on the right. Skip the solid green banner slab and the brand header bar; low-contrast green text for "Operational" fails AA.
- `incident-io.png` (status.incident.io): take the banner as a tinted header strip over a bordered box with a sentence under it, rows separated by hairlines inside one container, uptime top right of each row. Skip the calendar widget; it repeats the bars.
- `linear.png` (Linear, hosted on incident.io, dark): the dark version of the same layout. Take the dark surface steps (page, panel, border) and the greens and ambers that hold up on near-black. Skip pure white primary buttons.
- `betterstack.png` (status.betterstack.com): take "Operational" as icon plus text in a quiet pill, and "Last updated ... UTC" under the headline. Skip the large centred hero headline and grey filled sub-rows; they waste the first screen.
- `vercel.png` (vercel-status.com): take the row rhythm (name, state on the right, bar, time labels) with hairline separators and no cards. Skip coloring "up" blue: it breaks the green/amber/red reading everyone expects.
- `grafana-service.png` (play.grafana.org, a service dashboard): for the monitor detail view, take thin series lines, faint gridlines with axis labels in a small mono face, p50/p95 drawn as separate lines and a threshold line in red. Skip the panel grid chrome, sidebar and filled areas under every series.
