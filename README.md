<p align="center"><img src="docs/images/avatar.png" width="128" alt="uncle-bob logo"></p>

<h1 align="center">uncle-bob</h1>

A Claude Code plugin that reviews, criticizes, fixes and scores Python code against
Robert C. Martin's **Design Principles and Design Patterns** (OCP, LSP, DIP, ISP and the
package principles) and the **Clean Code** book. It does this as a *lazy senior tech lead*:
it flags only what will actually hurt, names the principle, and hands you the smallest fix.

It also measures your repo, writes a local dashboard, and tracks scores across every project
you scan.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/portfolio-dark.png">
  <img alt="Portfolio dashboard: scores, trend and rule heatmap for four open-source projects" src="docs/images/portfolio-light.png">
</picture>

<sub>Portfolio of four public projects (requests, flask, httpx, rich), each scanned at several
release tags with <code>--commit-date</code>. Measured scores only, no judged adjustments.</sub>

```
/uncle-bob:scan        → score the repo, open the dashboard
/uncle-bob:improve     → fix the worst area, run your tests, rescan, show the delta
/uncle-bob:review      → criticize the current diff
/uncle-bob:dashboard   → every scanned project in one portfolio
```

## Install

Requires [Claude Code](https://claude.com/claude-code), `git`, and Python 3.10+ (standard library only; nothing to `pip install`).

```bash
claude plugin marketplace add vbanurag/uncle_bob_code_smell
claude plugin install uncle-bob@uncle-bob
```

Restart Claude Code, then run `/uncle-bob:scan` inside a Python repo.

To use only the skill without the plugin's commands, copy `skills/uncle-bob/` to
`~/.claude/skills/uncle-bob/`.

## Commands

| Command | What it does | Edits code? |
|---|---|---|
| `/uncle-bob:scan [src]` | Measures the repo, reads the worst files and adjusts any score by at most ±2 (with a written reason), then writes and opens the dashboard. `src` is the main package, e.g. `app` (guessed if omitted). | No |
| `/uncle-bob:improve [area] [path]` | Fixes one improvement area: shows a plan first, makes the smallest diffs, updates callers and tests, runs your tests and linter, rescans, and reports the score before and after. It asks before touching more than ~8 files or a public API, and never commits. With no area, it picks the best payoff for the cost. | Yes |
| `/uncle-bob:review [target] [--fix]` | Reviews uncommitted changes (or a commit, branch or path): a verdict, up to 10 findings worst first, and a "leave it" list. `--fix` applies the findings. | Only with `--fix` |
| `/uncle-bob:report` | Reopens the last dashboard without rescanning and warns if the code has changed since. | No |
| `/uncle-bob:dashboard` | Rebuilds and opens the portfolio of every project you have scanned. | No |

The skill also triggers on plain requests: "is this SOLID?", "criticize my change",
"suggest a better design for this", "score this repo on clean code".

### Improvement areas

`/uncle-bob:improve <area>` takes one of:

| Area | Rule | Standard fix |
|---|---|---|
| `cycles` | ADP | Invert the listed import: move the shared type down a layer, or depend on a Protocol the lower package owns. Never a function-level import. |
| `big-files` | CC-V1 | Split along what changes together (CCP); re-export from the old module so imports keep working. |
| `long-functions` | CC-F1 | Extract named steps at one level of abstraction (stepdown rule). |
| `big-classes` | CC-SRP | Split by reason to change. |
| `zone-of-pain` | SAP | Usually *leave it* for constants, config and models; act only where the package changes often. |
| `sdp` | SDP | Move the depended-on piece down or invert with an interface. |
| `params` | CC-F3 | Group arguments that travel together into an existing model. |
| `flags` | CC-F4 | Split into two named functions, or use an enum. |
| `type-switches` | OCP | Registry or polymorphism, only if the switch keeps growing. |
| `errors` | CC-E1 | Handle narrowly, or log and re-raise. Never silently pass. |
| `comments` | CC-C1 | Delete commented-out code. |
| `tests` | CC-T1 | Add fast, repeatable tests for the touched code. |

## The lazy-lead filter

Every finding must pass three checks, or it is dropped:

1. **It names a symptom of rotting design**: rigidity, fragility, immobility or viscosity.
2. **Change is expected there.** An abstraction pays off only where things vary. A `match`
   over three stable cases is fine; one that gained a branch in each of the last three
   features is not.
3. **The fix is smaller than the pain.** An Abstract Factory for one concrete class is itself
   needless complexity.

Reviews end with a **Leave it** list of what was deliberately not flagged, so you can see
the filter at work.

## How scoring works

`scripts/metrics.py` parses every git-tracked `.py` file with Python's `ast` module
(virtualenvs, vendored and untracked folders are skipped). A package is a directory.

**Martin: Design Principles & Patterns**

| Rule | Measured as |
|---|---|
| OCP | Share of functions with 3+ `isinstance` checks (type switches) |
| ADP | Packages caught in import cycles (Tarjan SCC); a parent package importing its own subpackage is not counted |
| ADP (workarounds) | Internal imports done inside functions, per 1k LOC |
| SDP | Share of package imports that point toward a *more* unstable package |
| SAP / DIP | `1 − mean D`, where `I = Ce/(Ca+Ce)`, `A` = abstract classes (ABC, Protocol, `@abstractmethod`) / classes, `D = |A + I − 1|` |

**Clean Code**

| Rule | Threshold |
|---|---|
| CC-F1 small functions | body ≤ 20 lines |
| CC-F2 shallow nesting | depth ≤ 3 |
| CC-F3 few params | ≤ 3, excluding `self`/`cls` |
| CC-F4 no flag args | no `bool` parameters |
| CC-E1 no swallowed errors | no `except: pass` / broad `except Exception: pass` |
| CC-C1 no commented-out code | per 1k LOC |
| CC-SRP small classes | ≤ 20 methods and ≤ 300 lines |
| CC-V1 small files | share of code in files ≤ 500 lines |
| CC-T1 tests | test LOC : source LOC, 1:1 = 10 |

Each rule scores 0–10. The two totals are plain averages. Bands: **≥ 8 healthy, 6–8 watch,
< 6 rot.**

The numbers are proxies. During `/uncle-bob:scan`, Claude reads the hotspots and may adjust a
rule by at most ±2 with a reason (for example, "these packages are stable constants, so the
zone of pain is expected"). Both values stay visible: the dashboard draws the judged score as
a bar and marks the measured one with a ring.

The full rulebook, with every principle, smell and tag used in findings, is in
[`skills/uncle-bob/references/principles.md`](skills/uncle-bob/references/principles.md).

## Prompt band

Like Claude Journal, the plugin adds a band above the Claude Code prompt for the repo you are in:

```
{✓} uncle-bob · shop · stale                Open  Portfolio  Rescan  Improve  Details  Minimize
Design 7.6 ! ▲0.3 │ Clean 8.5 ✓ │ 10 areas │ worst [ADP] Break package import cycles 4.4 │ ▆▆▇
```

- Scores carry a status icon (✓ healthy, ! watch, ✕ rot) and the change since the last scan.
- **stale** means the code moved past the commit that was scanned.
- **Improve** runs `/uncle-bob:improve` on the worst area; **Rescan** runs `/uncle-bob:scan`.
- **Details** adds columns for both scores, the last scan and the top three areas.
- The band reads the last scan only (about 50 ms) and refreshes after every turn. It never
  rescans by itself. It stays hidden outside Python repos you have not scanned.
- On the desktop and IDE apps, the trend is drawn as two lines (Martin design, Clean Code).

## Dashboard

A single self-contained HTML file: no CDN, no network calls, light and dark themes, a hover
readout on every chart.

![Project page for flask: score tiles, a bar per rule, score history across releases and a function-length histogram](docs/images/project-light.png)

**Project page**: score tiles with change since the last scan; a bar per rule; score history;
function-length histogram with the 20-line limit; improvement-area cards with a copyable
`/uncle-bob:improve` command; Martin's main-sequence chart (abstractness against instability,
sized by dependents); the imports to invert to break each cycle; longest functions; biggest
classes; a sortable package table (Ca, Ce, I, A, D).

![Improvement-area cards, worst first, each with its fix command](docs/images/areas-dark.png)

![Main-sequence chart, the import cycle to break, longest functions and biggest classes](docs/images/dependencies-dark.png)

**Portfolio page** (top of this README): every scanned project's scores, a trend line per project, and a heatmap of
every rule against every project. Each project keeps the colour it was given at its first scan.

## Where output goes

Everything stays on your machine.

| Path | Contents |
|---|---|
| `<repo>/.uncle-bob/latest.json` | Last scan: metrics, improvement areas, evidence |
| `<repo>/.uncle-bob/judged.json` | Claude's adjustments and summary |
| `<repo>/.uncle-bob/history.jsonl` | One line per recorded scan |
| `<repo>/.uncle-bob/report.html` | Project dashboard |
| `~/.uncle-bob/projects.json` | Registry of scanned repos |
| `~/.uncle-bob/index.html` | Portfolio dashboard |

`<repo>/.uncle-bob/` contains its own `.gitignore`, so it never shows up in `git status`.
Set `UB_HOME` to move the portfolio folder.

## Running the scanner without Claude

```bash
python3 skills/uncle-bob/scripts/report.py /path/to/repo --src app --open   # scan + dashboard
python3 skills/uncle-bob/scripts/report.py --hub --open                      # portfolio only
python3 skills/uncle-bob/scripts/report.py --band /path/to/repo              # the band's JSON
python3 skills/uncle-bob/scripts/report.py /path/to/repo --src app --commit-date  # date the scan by HEAD's commit
python3 skills/uncle-bob/scripts/metrics.py /path/to/repo --src app --json  # raw metrics
python3 skills/uncle-bob/scripts/metrics.py --selftest
python3 skills/uncle-bob/scripts/report.py --selftest
```

To backfill a score history, check out older tags one at a time and scan each with
`--commit-date`. This is how the trend lines in the screenshots were made:

```bash
for t in 1.0 2.0.0 2.3.0 3.0.0 main; do
  git -C flask checkout -q $t
  python3 skills/uncle-bob/scripts/report.py flask --src src/flask --commit-date
done
```

## Limitations

- Python only. Other languages are reported as unsupported.
- Scores are structural proxies. Names, abstraction levels, Liskov substitution and the Law
  of Demeter are judged by reading, not measured.
- Function counts are not weighted by size: one 300-line function weighs the same as one
  6-line function in CC-F1. The histogram and the "longest functions" chart show the spread.
- The trend chart shows the first 8 projects.

## Layout

```
.claude-plugin/          plugin.json, marketplace.json, icon.png
hooks/band/              the prompt band (register.tsx), its types and tests
commands/                scan, improve, review, report, dashboard
skills/uncle-bob/
  SKILL.md               persona, modes, lazy-lead filter, output formats
  references/            principles.md (the rulebook)
  scripts/               metrics.py, report.py, dashboard.html
docs/images/             README screenshots
```

## Sources

- Robert C. Martin, *Design Principles and Design Patterns*, 2000.
- Robert C. Martin, *Clean Code: A Handbook of Agile Software Craftsmanship*, Prentice Hall, 2008.

This project is not affiliated with or endorsed by Robert C. Martin. The rulebook paraphrases
the principles for code review; read the originals.
