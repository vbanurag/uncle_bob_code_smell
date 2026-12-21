"""Scan a repo, keep score history, write the dashboard + improvement areas. Stdlib only.

usage: python3 report.py <repo> [--src app] [--judged judged.json] [--open] [--no-history] [--commit-date]
       (--commit-date: record the scan under HEAD's commit date, to backfill history from old tags)
       python3 report.py --hub [--open]      rebuild + open the all-projects dashboard
       python3 report.py --relink <repo>     rebuild report.html + hub from the last scan (links a new /uncle-bob:map)
       python3 report.py --band <repo>       one-line JSON for the prompt band (reads the last scan)
       python3 report.py --record-usage <repo> '<json>'   append one run's real token usage (the band calls this)
       python3 report.py --selftest
writes <repo>/.uncle-bob/{latest.json, history.jsonl, report.html} and the portfolio
hub ~/.uncle-bob/{projects.json, index.html} (override with UB_HOME).

judged.json (optional, written by Claude after reading the code):
  {"summary": "...", "adjust": {"<rule name>": {"score": 7.0, "reason": "..."}}}
"""

import datetime as dt
import json
import os
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))  # siblings; -I leaves the script dir off sys.path
import graph  # noqa: E402
import metrics  # noqa: E402

# area id -> (rule key in scores, tag, title, rot symptom it causes)
AREAS = {
    "cycles": ("ADP acyclic packages", "ADP", "Break package import cycles",
               "Rigidity + immobility: no package can be reused, tested or released without the whole cycle."),
    "big-files": ("CC-V1 small files (<=500 lines)", "CC-V1", "Split oversized modules",
                  "Viscosity: every change in a 3k-line file conflicts, and nobody reads it top to bottom."),
    "long-functions": ("CC-F1 small functions (<=20 lines)", "CC-F1", "Shrink long functions",
                       "Fragility: a long function mixes abstraction levels, so a local edit breaks a distant branch."),
    "big-classes": ("CC-SRP small classes", "CC-SRP", "Split god classes by reason to change",
                    "Rigidity: many reasons to change one class means every feature touches it."),
    "zone-of-pain": ("SAP/DIP main-sequence (1-mean D)", "SAP", "Stable packages that are too concrete",
                     "Rigidity: many dependents + no abstractions = every change ripples outward."),
    "sdp": ("SDP stable direction", "SDP", "Dependencies pointing toward instability",
            "Fragility: stable code breaks whenever the volatile code it depends on changes."),
    "params": ("CC-F3 few params (<=3)", "CC-F3", "Too many arguments",
               "Viscosity: long argument lists get passed through layers and are easy to get wrong."),
    "flags": ("CC-F4 no flag args", "CC-F4", "Flag (boolean) arguments",
              "A flag means the function does two things; callers read as `f(x, True)`."),
    "type-switches": ("OCP no type switches", "OCP", "Type switches (isinstance ladders)",
                      "Rigidity: every new type means editing the same function."),
    "errors": ("CC-E1 no swallowed errors", "CC-E1", "Swallowed exceptions",
               "Fragility: failures vanish and surface later as wrong data."),
    "comments": ("CC-C1 no commented-out code", "CC-C1", "Commented-out code",
                 "Noise: nobody dares delete it; git already remembers."),
    "tests": ("CC-T1 test ratio (1:1 = 10)", "CC-T1", "Test coverage by volume",
              "Environment viscosity: without tests every refactor is a gamble."),
}


def evidence(area: str, r: dict) -> list:
    w = r["worst"]
    worst_list = {"lines": "longest", "params": "most_params"}
    fn = lambda key, lim: [f"{f['name']} — {f[key]}" for f in w[worst_list[key]] if f[key] > lim]  # noqa: E731
    return {
        "cycles": [f"{e['from']} → {e['to']} @ {e['at']} (ΔI +{e['dI']})" for e in r["cycle_breakers"]]
        or [" → ".join(c) for c in r["cycles"]],
        "big-files": [f"{f} — {n} lines" for f, n in w["big_files"]],
        "long-functions": fn("lines", metrics.MAX_FN_LINES),
        "big-classes": [f"{c['name']} — {c['lines']} lines, {c['methods']} methods" for c in w["biggest_classes"]
                        if c["lines"] > metrics.MAX_CLASS_LINES or c["methods"] > metrics.MAX_METHODS],
        "zone-of-pain": [f"{p['package']} — Ca {p['Ca']}, I {p['I']}, A {p['A']}, D {p['D']}" for p in r["packages"]
                         if p["D"] >= 0.7 and p["Ca"] >= 5],
        "sdp": [f"{s} (stable) → {t} (less stable)" for s, t in r["sdp_violations"][:12]],
        "params": fn("params", metrics.MAX_PARAMS),
        "flags": [f"{f['name']} — {f['flags']} flag(s)" for f in w["flag_args"]],
        "type-switches": w["type_switches"],
        "errors": r["swallowed_at"],
        "comments": [f"{r['commented_code_lines']} commented-out code lines"],
        "tests": [f"test LOC {r['test_loc']} vs source LOC {r['loc']}"],
    }[area]


def improvement_areas(r: dict, adj: dict | None = None) -> list:
    flat = {**r["scores"]["clean_code"], **r["scores"]["design_principles"]}
    flat.update({k: v["score"] for k, v in (adj or {}).items() if k in flat})
    out = []
    for aid, (rule, tag, title, why) in AREAS.items():
        ev = evidence(aid, r)
        if flat[rule] < 9.5 and ev:
            out.append({"id": aid, "tag": tag, "title": title, "score": flat[rule], "why": why,
                        "evidence": ev[:12], "command": f"/uncle-bob:improve {aid}"})
    return sorted(out, key=lambda a: a["score"])


def git_sha(root: Path) -> str:
    r = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=root, capture_output=True, text=True)
    return r.stdout.strip() or "-"


def total(scores: dict, adj: dict) -> float:
    vals = [adj[k]["score"] if k in adj else v for k, v in scores.items()]
    return round(sum(vals) / len(vals), 1)


def hub_home() -> Path:
    return Path(os.environ.get("UB_HOME") or Path.home() / ".uncle-bob")  # empty counts as unset


def register(root: Path) -> dict:
    """Add the repo to the portfolio; its colour slot is fixed at first scan (colour follows the project)."""
    reg_file = hub_home() / "projects.json"
    reg = json.loads(reg_file.read_text()) if reg_file.exists() else {}
    if str(root) not in reg:
        reg[str(root)] = {"name": root.name, "slot": len(reg) % 8}
    reg_file.parent.mkdir(parents=True, exist_ok=True)
    reg_file.write_text(json.dumps(reg, indent=1))
    return reg


def tokens(root: Path) -> dict:
    """Token economy: graph size vs whole-file reads, query savings, and Claude's real usage on uncle-bob runs."""
    out = root / ".uncle-bob"
    latest = json.loads((out / "latest.json").read_text()) if (out / "latest.json").exists() else {}
    runs = graph.read_jsonl(out / "usage.jsonl")
    total_run = lambda r: r["input"] + r["output"] + r["cache_read"] + r["cache_write"]  # noqa: E731
    return {"graph": latest.get("graph"), "ledger": graph.ledger(root), "runs": runs[-20:],
            "runs_total": sum(total_run(r) for r in runs), "runs_count": len(runs),
            "runs_output": sum(r["output"] for r in runs)}


def record_usage(root: Path, usage: dict) -> None:
    """Called by the prompt band after an uncle-bob turn: real tokens from the API, per run."""
    keep = {k: int(usage.get(k, 0)) for k in ("input", "output", "cache_read", "cache_write", "steps")}
    row = {"when": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "cmd": str(usage.get("cmd", ""))[:60],
           "model": str(usage.get("model", ""))[:60], **keep}
    out = root.resolve() / ".uncle-bob"
    out.mkdir(exist_ok=True)
    with (out / "usage.jsonl").open("a") as f:
        f.write(json.dumps(row) + "\n")


def bundle(root: Path, entry: dict) -> dict | None:
    """The slice of one project's scan the dashboard needs, or None if it was never scanned / moved."""
    out = root / ".uncle-bob"
    if not (out / "latest.json").exists():
        return None
    r = json.loads((out / "latest.json").read_text())
    history = graph.read_jsonl(out / "history.jsonl")
    adj = r.get("judged", {}).get("adjust", {})
    w = r["worst"]
    return {
        "key": str(root), "name": entry["name"], "slot": entry["slot"], "path": str(root), "meta": r["meta"],
        "totals": {"dp": total(r["scores"]["design_principles"], adj), "cc": total(r["scores"]["clean_code"], adj)},
        "scores": r["scores"], "judged": r.get("judged", {}), "areas": r["areas"], "packages": r["packages"],
        "worst": {"longest": w["longest"], "biggest_classes": w["biggest_classes"]},
        "fn_hist": r.get("fn_hist", []), "cycles": r["cycles"], "cycle_breakers": r.get("cycle_breakers", []),
        "history": history, "loc": r["loc"], "test_loc": r["test_loc"], "functions": r["functions"], "classes": r["classes"],
        "pkg_edges": r.get("edges", []), "tokens": tokens(root), "map": arch_map(root),
    }


def arch_map(root: Path) -> dict | None:
    """The archify diagram /uncle-bob:map wrote, if any: absolute path (the hub lives elsewhere) + age."""
    f = root / ".uncle-bob" / "map" / "architecture.html"
    if not f.exists():
        return None
    return {"href": f.as_uri(), "when": dt.datetime.fromtimestamp(f.stat().st_mtime).strftime("%Y-%m-%d %H:%M")}


def relink(root: Path) -> tuple:
    """Rewrite the project dashboard and the hub from the last scan, without rescanning."""
    root = root.resolve()
    reg = register(root)
    report = write_dashboard(root / ".uncle-bob" / "report.html", [bundle(root, reg[str(root)])], str(root))
    return report, build_hub()


def write_dashboard(path: Path, projects: list, focus: str | None = None) -> Path:
    data = {"projects": projects, "focus": focus, "generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M")}
    # \u003c keeps "</script>" in repo paths/names from closing the data block; still valid JSON.
    blob = json.dumps(data).replace("<", "\\u003c")
    template = Path(__file__).with_name("dashboard.html").read_text()
    path.write_text(template.replace("__UB_DATA__", blob))
    return path


def build_hub() -> Path:
    reg_file = hub_home() / "projects.json"
    reg = json.loads(reg_file.read_text()) if reg_file.exists() else {}
    projects = [b for k, v in reg.items() if (b := bundle(Path(k), v))]
    projects.sort(key=lambda b: b["name"])
    hub_home().mkdir(parents=True, exist_ok=True)
    return write_dashboard(hub_home() / "index.html", projects)


def commit_date(root: Path) -> str | None:
    r = subprocess.run(["git", "log", "-1", "--format=%cd", "--date=format:%Y-%m-%d %H:%M"], cwd=root, capture_output=True, text=True)
    return r.stdout.strip() or None


def run(root: Path, src: str | None, judged_path: str | None, history_on: bool, at_commit: bool = False) -> tuple:
    root = root.resolve()
    r = metrics.analyze(root, src)
    r["graph"] = graph.Graph.build(root, src).stats()  # fresh code graph with every scan
    out = root / ".uncle-bob"
    out.mkdir(exist_ok=True)
    (out / ".gitignore").write_text("*\n")  # scan output never lands in the repo
    judged = json.loads(Path(judged_path).read_text()) if judged_path else {}
    adj = judged.get("adjust", {})
    meta = {"repo": root.name, "sha": git_sha(root), "src": src or ".",
            "when": (at_commit and commit_date(root)) or dt.datetime.now().strftime("%Y-%m-%d %H:%M")}
    entry = {"when": meta["when"], "sha": meta["sha"],
             "cc": total(r["scores"]["clean_code"], adj), "dp": total(r["scores"]["design_principles"], adj)}
    if history_on:
        with (out / "history.jsonl").open("a") as f:
            f.write(json.dumps(entry) + "\n")
    areas = improvement_areas(r, adj)
    (out / "latest.json").write_text(json.dumps({**r, "areas": areas, "meta": meta, "judged": judged}, indent=1))
    return out, entry, areas, relink(root)[1]


def band(root: Path) -> dict:
    """Compact figures for the prompt band: reads the last scan only, never rescans."""
    root = root.resolve()
    tracked = subprocess.run(["git", "ls-files", "*.py"], cwd=root, capture_output=True, text=True).stdout
    base = {"project": root.name, "python": bool(tracked.strip()), "scanned": False,
            "hub": str(hub_home() / "index.html")}
    b = bundle(root, {"name": root.name, "slot": 0})
    if b is None:
        return base
    hist, prev = b["history"][-12:], (b["history"][-2] if len(b["history"]) > 1 else None)
    dp, cc = b["totals"]["dp"], b["totals"]["cc"]
    head = git_sha(root)
    return {**base, "scanned": True, "dp": dp, "cc": cc,
            "dp_delta": round(dp - prev["dp"], 1) if prev else None,
            "cc_delta": round(cc - prev["cc"], 1) if prev else None,
            "areas": [{k: a[k] for k in ("id", "tag", "title", "score")} for a in b["areas"][:3]],
            "n_areas": len(b["areas"]), "when": b["meta"]["when"], "sha": b["meta"]["sha"],
            "stale": head not in ("-", b["meta"]["sha"]), "report": str(root / ".uncle-bob" / "report.html"),
            "trend_dp": [h["dp"] for h in hist], "trend_cc": [h["cc"] for h in hist],
            "tokens": band_tokens(b["tokens"])}


def band_tokens(t: dict) -> dict:
    g, led = t["graph"] or {}, t["ledger"]
    last = t["runs"][-1] if t["runs"] else None
    return {"repo": g.get("repo_tokens", 0), "outline": g.get("outline_tokens", 0), "symbols": g.get("symbols", 0),
            "calls": g.get("calls", 0), "saved": led["saved"], "queries": led["queries"],
            "runs": t["runs_count"], "runs_total": t["runs_total"],
            "last": None if last is None else {"cmd": last["cmd"], "output": last["output"],
                                               "total": last["input"] + last["output"] + last["cache_read"] + last["cache_write"]}}


def open_file(path: Path):
    subprocess.run(["open" if sys.platform == "darwin" else "xdg-open", str(path)])


def selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        os.environ["UB_HOME"] = str(Path(d) / "hub")
        for name in ("alpha", "beta"):
            root = Path(d) / name
            (root / "a").mkdir(parents=True)
            (root / "b").mkdir()
            (root / "a" / "x.py").write_text("from b.y import Y\ndef f(flag: bool = False):\n    try:\n        pass\n    except Exception:\n        pass\n")
            (root / "b" / "y.py").write_text("from a.x import f\nclass Y:\n    pass\n# </script><script>alert(1)\n")
            out, entry, areas, hub = run(root, None, None, True)
        assert {"cycles", "flags", "errors"} <= {a["id"] for a in areas}
        run(root, None, None, True)
        assert len((out / "history.jsonl").read_text().splitlines()) == 2
        html = hub.read_text()
        blob = html.split('type="application/json">', 1)[1].split("</script>", 1)[0]
        data = json.loads(blob)
        assert [p["name"] for p in data["projects"]] == ["alpha", "beta"]
        assert [p["slot"] for p in data["projects"]] == [0, 1]
        assert "<script" not in blob and "http" not in html.replace("http://www.w3.org/2000/svg", "")
        single = json.loads((out / "report.html").read_text().split('type="application/json">', 1)[1].split("</script>", 1)[0])
        assert len(single["projects"]) == 1 and single["focus"] == str(root.resolve())
        bd = band(root)
        assert bd["scanned"] and bd["n_areas"] == len(areas) and bd["areas"][0]["id"] == areas[0]["id"]
        assert bd["dp_delta"] == 0.0 and len(bd["trend_dp"]) == 2
        assert band(Path(d))["scanned"] is False
        record_usage(root, {"cmd": "/uncle-bob:scan", "input": 10, "output": 5, "cache_read": 100, "cache_write": 1, "steps": 2})
        bt = band(root)["tokens"]
        assert bt["runs"] == 1 and bt["runs_total"] == 116 and bt["last"]["cmd"] == "/uncle-bob:scan", bt
        assert bt["symbols"] > 0 and bt["repo"] >= bt["outline"] > 0, bt
        assert (out / "graph.json").exists()
        assert bundle(root, {"name": "beta", "slot": 1})["map"] is None
        (out / "map").mkdir()
        (out / "map" / "architecture.html").write_text("<html></html>")
        report, hub = relink(root)
        assert "map/architecture.html" in report.read_text() and "map/architecture.html" in hub.read_text()
        with (out / "history.jsonl").open("a") as f:
            f.write('\n{"when": "x", "sh\n')  # killed write: band and hub still build
        assert band(root)["scanned"] and build_hub().exists()
    print("selftest ok")


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--selftest" in args:
        selftest()
        sys.exit()
    if "--record-usage" in args:
        i = args.index("--record-usage")
        record_usage(Path(args[i + 1]), json.loads(args[i + 2]))
        sys.exit()
    if "--relink" in args:
        print("\n".join(map(str, relink(Path(args[args.index("--relink") + 1])))))
        sys.exit()
    if "--band" in args:
        print(json.dumps(band(Path(args[args.index("--band") + 1]))))
        sys.exit()
    if "--hub" in args:
        hub = build_hub()
        print(hub)
        if "--open" in args:
            open_file(hub)
        sys.exit()
    opt = lambda k: args[args.index(k) + 1] if k in args else None  # noqa: E731
    out, entry, areas, hub = run(Path(args[0]), opt("--src"), opt("--judged"), "--no-history" not in args, "--commit-date" in args)
    print(f"Martin design {entry['dp']}/10 · Clean Code {entry['cc']}/10")
    print(f"project dashboard {out / 'report.html'}\nportfolio         {hub}")
    for a in areas:
        print(f"  {a['score']:>4}  [{a['tag']}] {a['title']:<45} {a['command']}")
    if "--open" in args:
        open_file(out / "report.html")
