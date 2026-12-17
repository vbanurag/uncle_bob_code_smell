---
description: Fix one area of improvement from the last scan (smallest diffs, tests green), then rescan and show the score delta
argument-hint: "[area: cycles|big-files|long-functions|big-classes|zone-of-pain|sdp|params|flags|type-switches|errors|comments|tests] [path to limit scope]"
allowed-tools: Bash, Read, Edit, Write, Grep, Glob
---

Use the `uncle-bob` skill (fix mode). Arguments: `$ARGUMENTS`.
Scripts: `${CLAUDE_PLUGIN_ROOT}/skills/uncle-bob/scripts/` (if missing:
`find ~/.claude -path '*uncle-bob/scripts/graph.py' | head -1`).

1. Load `.uncle-bob/latest.json` (none, or its `meta.sha` ≠ HEAD → run `/uncle-bob:scan`'s steps 1–2 first).
2. Pick the area: the one named; else the area with the best payoff/cost (low score AND small, local
   fixes — usually `cycles` breakers or `errors` before `big-files`). If a path was given, only
   touch evidence under it.
3. Plan from the graph, not from whole files: `python3 -I <scripts>/graph.py . context <area>`
   (signatures, line ranges, caller counts), then `show <symbol>` only for what you will change and
   `callers <symbol>` before touching a signature. Use the Read tool only with offset/limit on lines you edit.
   Plan before editing. For each evidence item apply the lazy-lead filter from the skill
   (names a rot symptom, change is expected there, fix smaller than the pain). Show the plan as
   `[tag] location — fix (size) | leave it: why`. Per area, the standard fix:
   - **cycles**: invert the listed edge — move the shared type/enum down to the lower package
     (`constants`/`models`), or depend on a Protocol the lower package owns (DIP). Never "fix" with a
     function-level import.
   - **big-files / big-classes**: split along reasons to change (CCP); keep the public import path
     working via re-export from the old module.
   - **long-functions**: extract named steps at one abstraction level (stepdown rule); no new classes.
   - **zone-of-pain**: usually *leave it* for constants/config/models; act only where the package
     changes often (`git log --since=3.months --name-only`).
   - **sdp**: same as cycles — move the depended-on piece down or invert with an interface.
   - **params**: group co-travelling args into an existing model/dataclass; don't invent one per call.
   - **flags**: split into two named functions, or an enum when callers pass computed values.
   - **type-switches**: dict registry or polymorphism — only if the switch grew in recent commits.
   - **errors**: log + re-raise, or handle narrowly; never silently pass.
   - **comments**: delete commented-out code. **tests**: add F.I.R.S.T. tests for the touched code.
   More than ~8 files or any public API change → show the plan and ask before editing.
4. Apply. Grep and update every caller and test. Respect the repo's CLAUDE.md / conventions.
5. Verify: run the project's tests and linter (Makefile / pyproject / CI config tells you how).
   Red → fix or revert that item; never leave it red.
6. Rescan (`report.py . --src <pkg> --judged .uncle-bob/judged.json`, recorded in history) and reply
   with: per item fixed / skipped (why), the area score before → after, both totals before → after,
   and the next `/uncle-bob:improve <area>` worth running, plus the graph savings line from your queries. Don't commit unless asked.
   End with one **Next in the war room** line: `/greybeard` to roast the branch one last time before the PR.
