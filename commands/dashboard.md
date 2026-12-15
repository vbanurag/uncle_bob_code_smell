---
description: Open the all-projects code-health portfolio (every repo ever scanned) — scores, trends, rule heatmap, drill-down per project
allowed-tools: Bash(python3:*), Bash(open:*), Bash(xdg-open:*), Read
---

Scripts: `${CLAUDE_PLUGIN_ROOT}/skills/uncle-bob/scripts/` (if missing:
`find ~/.claude -path '*uncle-bob/scripts/report.py' | head -1`).

1. `python3 -I <scripts>/report.py --hub --open` — rebuilds `~/.uncle-bob/index.html` from every
   registered repo's last scan and opens it.
2. Read `~/.uncle-bob/projects.json` and each project's `.uncle-bob/latest.json`; reply with one line
   per project: `name — Martin design X · Clean Code Y · worst area (/uncle-bob:improve <id>)`,
   lowest first. Flag projects whose scan commit ≠ their current `git rev-parse --short HEAD` as stale.
3. No projects → "nothing scanned yet — run /uncle-bob:scan inside a repo".
