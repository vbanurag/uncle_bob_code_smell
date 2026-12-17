---
description: Criticize a change (uncommitted diff, branch, commit or files) against Martin's principles + Clean Code — verdict, findings, leave-it list
argument-hint: "[target: commit | branch | path] [--fix]"
allowed-tools: Bash(git:*), Bash(python3:*), Read, Grep, Glob, Edit
---

Use the `uncle-bob` skill in **review** mode on `$ARGUMENTS` (nothing → uncommitted changes, else the
last commit). Look at code through the graph (`${CLAUDE_PLUGIN_ROOT}/skills/uncle-bob/scripts/graph.py . callers|outline|show|deps`),
not by reading whole files. Output exactly the skill's review format: verdict line, ≤10 findings worst first, each
with tags + location + why it hurts + smallest fix, then "Leave it". If `--fix` was passed, then apply
the findings (skill fix mode), run tests + linter, and report fixed / skipped per finding.
End with one **Next in the war room** line: `/greybeard` (or `/greybeard pr <n>`) for a harsher, teaching roast of the same change, or `/uncle-bob:improve <area>` if the findings point at one area.
