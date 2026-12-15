---
description: Reopen the last uncle-bob dashboard and list the areas of improvement, without rescanning
allowed-tools: Bash(open:*), Bash(xdg-open:*), Read
---

If `.uncle-bob/report.html` does not exist, say "no scan yet — run /uncle-bob:scan" and stop.
Otherwise open it (`open .uncle-bob/report.html`), read `.uncle-bob/latest.json`, and reply with the
scan date + commit, both totals, and each area as `score [tag] title — /uncle-bob:improve <id>`.
If the commit differs from `git rev-parse --short HEAD`, add: "stale — code changed since; rescan".
