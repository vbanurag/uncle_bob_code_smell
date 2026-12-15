---
description: Query the AST code graph instead of reading files — outline, show, callers, callees, deps, find, context, stats — with the tokens saved
argument-hint: "<outline|show|callers|callees|deps|find|context|stats> <file | symbol | package | area>"
allowed-tools: Bash(python3:*)
---

Run `python3 -I ${CLAUDE_PLUGIN_ROOT}/skills/uncle-bob/scripts/graph.py . $ARGUMENTS`
(if that path is missing: `find ~/.claude -path '*uncle-bob/scripts/graph.py' | head -1`).
No arguments → `stats`. The graph builds itself on first use (no scan needed) and rebuilds when files change.

Show the output as is, including the last `≈ … tok shown · … saved` line. If a symbol is ambiguous,
pick the most likely id from the list and run it once more; don't open files to answer.
