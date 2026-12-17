---
description: Scan the repo against Martin's design principles + Clean Code, judge the hotspots, and open the dashboard with areas of improvement
argument-hint: "[src package, e.g. app]"
allowed-tools: Bash(python3:*), Bash(git:*), Bash(open:*), Read, Grep, Glob, Write
---

Use the `uncle-bob` skill (score mode). Scripts: `${CLAUDE_PLUGIN_ROOT}/skills/uncle-bob/scripts/`
(if that path does not exist, find it: `find ~/.claude -path '*uncle-bob/scripts/report.py' | head -1`).

1. Source package: `$ARGUMENTS` if given; else the repo's main package (the top-level dir named in
   `pyproject.toml`, or `src/`, or `app/`). Python only — say so and stop for other languages.
2. Measure without recording history yet:
   `python3 -I <scripts>/report.py . --src <pkg> --no-history`
   then read `.uncle-bob/latest.json`.
3. Judge, as the lazy senior tech lead, through the code graph (`<scripts>/graph.py . <query>`,
   see the skill's graph section), never by reading whole files: `context <area>` for the worst
   2 areas, `outline` of the biggest class's file and of one clean module, `show` on 2–3 of the
   longest functions. Adjust a rule's
   score by at most ±2 only with a concrete reason (e.g. "zone-of-pain packages are stable constants:
   +2"). Write `.uncle-bob/judged.json`:
   `{"summary": "<3 sentences: verdict, biggest risk, first fix>", "adjust": {"<exact rule name>": {"score": n, "reason": "..."}}}`
4. Final run, recorded in history, added to the portfolio hub (~/.uncle-bob/index.html) and opened:
   `python3 -I <scripts>/report.py . --src <pkg> --judged .uncle-bob/judged.json --open`
5. Reply with: both totals, the top 3 areas with their `/uncle-bob:improve <area>` command, and one
   "leave it" line, the graph's token line (whole source ≈ N tok vs outline ≈ M), and both dashboard paths (project + portfolio). Don't paste the whole report.
   End with one **Next in the war room** line: `/greybeard` to learn why these areas hurt (it also covers libraries, speed and habits across files); add `/token-hunter` only if this session read many large files.
