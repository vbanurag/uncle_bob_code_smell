---
description: Draw the repo's architecture with archify, mark the last scan's hotspots on it, and link it from the uncle-bob dashboard
argument-hint: "[src package or focus, e.g. app]"
allowed-tools: Bash(node:*), Bash(python3:*), Bash(git:*), Bash(open:*), Bash(find:*), Read, Grep, Glob, Write
---

Use the `archify` skill (Repository diagrams + Native diagram authoring) to draw, and the `uncle-bob`
skill's code graph to investigate. Scripts: `${CLAUDE_PLUGIN_ROOT}/skills/uncle-bob/scripts/`
(if missing: `find ~/.claude -path '*uncle-bob/scripts/report.py' | head -1`).

1. Preconditions, stop on the first that fails:
   - `.uncle-bob/latest.json` exists, else say "no scan yet — run /uncle-bob:scan" and stop. If its
     `meta.sha` differs from `git rev-parse --short HEAD`, say the hotspots are stale and suggest a rescan.
   - archify CLI: `~/.claude/skills/archify/bin/archify.mjs`, else `find ~/.claude -path '*archify/bin/archify.mjs' | head -1`.
     None → say "archify is not installed (github.com/tt-a1i/archify)" and stop. `node` must run.
2. Hotspots from `latest.json` (no new scan): `areas` (id, title, evidence), `cycles`,
   `cycle_breakers`, `packages` with `D >= 0.7` and `Ca >= 5`, `worst.big_files`.
3. Investigate the architecture with `<scripts>/graph.py . deps|outline|context <pkg>` and archify's
   `draft architecture --repo-root . --scope <src> --brief "<one line: what the system does>"`. Never read
   whole files. Scope = `$ARGUMENTS` or the scan's `meta.src`.
4. Write the full native candidate at `.uncle-bob/map/candidate.json` (archify rules apply: sources on
   each primary element, `meta.repository`, `layout.mode: "auto"`), plus these uncle-bob marks:
   - `meta.output`: `.uncle-bob/map/architecture.html`; `meta.return`: `{"href": "../report.html", "label": "uncle-bob"}`
     (the report embeds the map; archify hides this button inside the frame and shows it full screen).
   - A component that holds a hotspot gets `emphasis: true`, a `⚠` sublabel naming it (`⚠ in import cycle`,
     `⚠ D 0.92, too concrete`, `⚠ analyze() 130 lines`; `tag` is not drawn on architecture diagrams) and
     the evidence in `detail`. Healthy components keep a plain role sublabel.
   - Each import in `cycle_breakers` is a connection labelled `breaks cycle` with `variant: "dashed"` and
     its `at` file:line as a citation.
   - One `rose` card "uncle-bob hotspots": the top 3 areas as `score [tag] title — /uncle-bob:improve <id>`.
   - Mark only what the scan measured; never invent a hotspot for an untested part of the diagram.
5. `node <archify> finalize architecture .uncle-bob/map/candidate.json .uncle-bob/map/architecture.html --repo-root . --quality showcase --json`.
   Non-zero exit is failure: repair per the archify skill and rerun (later runs use `--out-dir .uncle-bob/map/review-<n>`).
6. Show it in the report: `python3 -I <scripts>/report.py --relink .` (embeds the map as the
   "Architecture map" section of the project report, in the portfolio too), then `open .uncle-bob/report.html`.
7. Reply with: the map path, how many hotspots are marked on it and which, the one hotspot the
   picture makes clearest (e.g. which packages the cycle drags together), and the dashboard path.
   Don't paste the JSON.
