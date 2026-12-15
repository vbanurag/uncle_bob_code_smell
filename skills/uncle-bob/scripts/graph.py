"""AST code graph: query symbols, callers and outlines instead of reading whole files. Stdlib only.

usage: python3 graph.py <repo> build [--src app]
       python3 graph.py <repo> stats
       python3 graph.py <repo> outline <file.py | package.module>   signatures only, no bodies
       python3 graph.py <repo> show <symbol>                        one symbol's source, numbered
       python3 graph.py <repo> callers <symbol> | callees <symbol>
       python3 graph.py <repo> find <text>
       python3 graph.py <repo> deps <package>                       package imports in / out, with sites
       python3 graph.py <repo> context <area-id>                    evidence pack for /uncle-bob:improve
       python3 graph.py --selftest

A symbol is an id (pkg.module:Class.method), Class.method, a bare name, or file.py:line.
Every query ends with a token line (≈ chars/4) and is logged to <repo>/.uncle-bob/tokens.jsonl,
so the dashboard can show what reading whole files would have cost.
"""

import ast
import datetime as dt
import hashlib
import importlib.util
import json
import re
import sys
from collections import defaultdict
from pathlib import Path

_spec = importlib.util.spec_from_file_location("ub_metrics", Path(__file__).with_name("metrics.py"))
metrics = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(metrics)

VERSION = 1
DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)


def tok(text: str) -> int:
    return max(1, round(len(text) / 4))  # shortcut: chars/4 estimate, no tokenizer; fine for ratios


def module_name(path: Path, pkg_root: Path) -> str:
    rel = path.relative_to(pkg_root).with_suffix("")
    parts = list(rel.parts[:-1]) if rel.name == "__init__" else list(rel.parts)
    return ".".join(parts) or "<root>"


def signature(node) -> str:
    if isinstance(node, ast.ClassDef):
        bases = ", ".join(ast.unparse(b) for b in node.bases)
        return f"class {node.name}({bases})" if bases else f"class {node.name}"
    ret = f" -> {ast.unparse(node.returns)}" if node.returns else ""
    sig = f"{'async ' if isinstance(node, ast.AsyncFunctionDef) else ''}def {node.name}({ast.unparse(node.args)}){ret}"
    return sig if len(sig) <= 120 else sig[:117] + "..."


def _imports(tree, mod: str, is_pkg: bool) -> dict:
    """Local name -> qualified dotted target, relative imports resolved."""
    out = {}
    pkg_parts = mod.split(".") if is_pkg else mod.split(".")[:-1]
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                out[a.asname or a.name.split(".")[0]] = a.name if a.asname else a.name.split(".")[0]
        elif isinstance(n, ast.ImportFrom):
            base = n.module or ""
            if n.level:
                anchor = pkg_parts[: len(pkg_parts) - (n.level - 1)] if n.level > 1 else pkg_parts
                base = ".".join([*anchor, base] if base else anchor)
            for a in n.names:
                out[a.asname or a.name] = f"{base}.{a.name}"
    return out


class Graph:
    def __init__(self, data: dict):
        self.data = data
        self.nodes = {n["id"]: n for n in data["nodes"]}
        self.calls_out, self.calls_in = defaultdict(list), defaultdict(list)
        for a, b, line in data["edges"]["calls"]:
            self.calls_out[a].append((b, line))
            self.calls_in[b].append((a, line))

    # ---------- build ----------
    @staticmethod
    def build(root: Path, src: str | None) -> "Graph":
        root = root.resolve()
        base = root / src if src else root
        pkg_root = base.parent if src else root
        files = [p for p in metrics.py_files(base) if not metrics.is_test(p)]
        nodes, raw_calls, imports_e, inherits, file_info = [], [], [], [], {}
        mod_imports, mod_of_file = {}, {}
        for p in files:
            text = p.read_text(errors="ignore")
            rel = str(p.relative_to(root))
            try:
                tree = ast.parse(text)
            except SyntaxError:
                continue
            lines = text.splitlines()
            mod = module_name(p, pkg_root)
            mod_of_file[rel] = mod
            st = p.stat()
            file_info[rel] = {"module": mod, "lines": len(lines), "tokens": tok(text), "size": st.st_size, "mtime": st.st_mtime_ns}
            imap = _imports(tree, mod, p.name == "__init__.py")
            mod_imports[mod] = imap
            nodes.append({"id": f"{mod}", "kind": "module", "file": rel, "line": 1, "end": len(lines),
                          "loc": len(lines), "sig": f"module {mod}", "tokens": tok(text), "params": 0})
            for n in ast.walk(tree):
                if isinstance(n, (ast.Import, ast.ImportFrom)):
                    for tgt in (imap.get(a.asname or (a.name.split(".")[0] if isinstance(n, ast.Import) else a.name), "")
                                for a in n.names):
                        imports_e.append([mod, tgt, n.lineno])

            def visit(body, prefix, cls=None):
                for n in body:
                    if isinstance(n, (ast.ClassDef, *DEFS)):
                        qual = f"{prefix}.{n.name}" if prefix else n.name
                        nid = f"{mod}:{qual}"
                        seg = "\n".join(lines[n.lineno - 1: n.end_lineno])
                        a = n.args if isinstance(n, DEFS) else None
                        params = 0 if a is None else len([x for x in a.posonlyargs + a.args + a.kwonlyargs if x.arg not in ("self", "cls")])
                        doc = (ast.get_docstring(n) or "").strip().split("\n")[0][:100]
                        nodes.append({"id": nid, "kind": "class" if isinstance(n, ast.ClassDef) else ("method" if cls else "function"),
                                      "file": rel, "line": n.lineno, "end": n.end_lineno, "loc": n.end_lineno - n.lineno + 1,
                                      "sig": signature(n), "tokens": tok(seg), "params": params, "doc": doc})
                        if isinstance(n, ast.ClassDef):
                            inherits.extend([nid, ast.unparse(b)] for b in n.bases)
                            visit(n.body, qual, cls=qual)
                        else:
                            for c in ast.walk(n):
                                if isinstance(c, ast.Call):
                                    raw_calls.append((nid, mod, cls, ast.unparse(c.func), c.lineno))
            visit(tree.body, "")

        ids = {n["id"] for n in nodes}
        by_mod_name = {(i.split(":")[0], i.split(":")[1]) for i in ids if ":" in i}

        def resolve(mod: str, cls: str | None, expr: str) -> str | None:
            imap = mod_imports.get(mod, {})
            head, _, rest = expr.partition(".")
            if head in ("self", "cls") and cls and rest and "." not in rest:
                cand = f"{mod}:{cls}.{rest}"
                return cand if cand in ids else None
            if (mod, expr) in by_mod_name:
                return f"{mod}:{expr}"
            if head in imap:
                full = imap[head] + (f".{rest}" if rest else "")
                parts = full.split(".")
                for i in range(len(parts) - 1, 0, -1):  # longest module prefix that we parsed
                    m, q = ".".join(parts[:i]), ".".join(parts[i:])
                    if f"{m}:{q}" in ids:
                        return f"{m}:{q}"
            return None

        calls = sorted({(src_id, t, line) for src_id, mod, cls, expr, line in raw_calls
                        if (t := resolve(mod, cls, expr)) and t != src_id})
        mods = {n["id"] for n in nodes if n["kind"] == "module"}

        def mod_target(t: str) -> str | None:
            parts = t.split(".")
            for i in range(len(parts), 0, -1):
                if ".".join(parts[:i]) in mods:
                    return ".".join(parts[:i])
            return None

        imports_e = sorted({(a, m, line) for a, t, line in imports_e if (m := mod_target(t)) and m != a})
        sig_hash = hashlib.sha1(json.dumps(sorted((f, i["lines"], i["tokens"]) for f, i in file_info.items())).encode()).hexdigest()[:12]
        data = {"version": VERSION, "root": str(root), "src": src, "built": dt.datetime.now().strftime("%Y-%m-%d %H:%M"),
                "signature": sig_hash, "files": file_info, "nodes": nodes,
                "edges": {"calls": [list(c) for c in calls], "imports": [list(i) for i in imports_e], "inherits": inherits}}
        out = root / ".uncle-bob"
        out.mkdir(exist_ok=True)
        (out / ".gitignore").write_text("*\n")
        (out / "graph.json").write_text(json.dumps(data, separators=(",", ":")))
        return Graph(data)

    @staticmethod
    def load(root: Path) -> "Graph":
        """The saved graph, rebuilt when any source file's size or mtime changed (stat only, no parse)."""
        root = root.resolve()
        f = root / ".uncle-bob" / "graph.json"
        latest = root / ".uncle-bob" / "latest.json"
        src = json.loads(latest.read_text())["meta"].get("src") if latest.exists() else None
        src = None if src in (None, ".") else src
        if f.exists():
            data = json.loads(f.read_text())
            src = data.get("src", src)
            listed = {str(q.relative_to(root)) for q in metrics.py_files(root / src if src else root) if not metrics.is_test(q)}
            fresh = listed == set(data["files"]) and all((root / p).exists() and ((st := (root / p).stat()).st_size, st.st_mtime_ns) == (i.get("size"), i.get("mtime"))
                        for p, i in data["files"].items())
            if data.get("version") == VERSION and fresh:
                return Graph(data)
        return Graph.build(root, src)

    # ---------- lookup ----------
    def lookup(self, sym: str) -> list:
        if sym in self.nodes:
            return [self.nodes[sym]]
        path, _, line = sym.rpartition(":")
        if path.endswith(".py") and line.isdigit():  # file.py:line -> innermost symbol spanning it
            path = path.removeprefix("./")
            hits = [n for n in self.nodes.values() if (n["file"] == path or n["file"].endswith("/" + path))
                    and n["line"] <= int(line) <= n["end"]]
            return sorted(hits, key=lambda n: n["loc"])[:1]
        return [n for n in self.nodes.values() if n["kind"] != "module" and
                (n["id"].split(":", 1)[-1] == sym or n["id"].endswith("." + sym) or n["id"].endswith(":" + sym))]

    def file_tokens(self, files) -> int:
        return sum(self.data["files"].get(f, {}).get("tokens", 0) for f in set(files))

    def stats(self) -> dict:
        kinds = defaultdict(int)
        for n in self.nodes.values():
            kinds[n["kind"]] += 1
        repo = sum(i["tokens"] for i in self.data["files"].values())
        outline = sum(tok(n["sig"]) + 6 for n in self.nodes.values() if n["kind"] != "module")
        return {"symbols": len(self.nodes), **kinds, "calls": len(self.data["edges"]["calls"]),
                "imports": len(self.data["edges"]["imports"]), "files": len(self.data["files"]),
                "repo_tokens": repo, "outline_tokens": outline, "built": self.data["built"]}


# ---------- queries: each returns (text, files a reader would otherwise open) ----------

def q_outline(g: Graph, target: str):
    files = [f for f, i in g.data["files"].items() if f.endswith(target) or i["module"] == target]
    out = []
    for f in sorted(files):
        info = g.data["files"][f]
        out.append(f"{f}  ({info['lines']} lines ≈ {info['tokens']:,} tok)")
        for n in sorted((n for n in g.nodes.values() if n["file"] == f and n["kind"] != "module"), key=lambda n: n["line"]):
            depth = n["id"].split(":", 1)[1].count(".")
            callers = len(g.calls_in.get(n["id"], []))
            extra = f"  ← {callers} caller{'s' if callers != 1 else ''}" if callers else ""
            out.append(f"{'  ' * (depth + 1)}{n['sig']}  L{n['line']}-{n['end']} ({n['loc']} lines){extra}")
    return ("\n".join(out) or f"no file or module matches {target}"), files


def q_show(g: Graph, sym: str):
    hits = g.lookup(sym)
    if len(hits) != 1:
        return _ambiguous(sym, hits), []
    n = hits[0]
    lines = (Path(g.data["root"]) / n["file"]).read_text(errors="ignore").splitlines()[n["line"] - 1: n["end"]]
    body = "\n".join(f"{n['line'] + i:>5}  {line}" for i, line in enumerate(lines))
    return f"{n['id']}  {n['file']}:{n['line']}-{n['end']}\n{body}", [n["file"]]


def _edges(g: Graph, sym: str, direction: str):
    hits = g.lookup(sym)
    if len(hits) != 1:
        return _ambiguous(sym, hits), []
    n = hits[0]
    pairs = (g.calls_in if direction == "callers" else g.calls_out).get(n["id"], [])
    rows, files = [], [n["file"]]
    for other, line in sorted(pairs):
        o = g.nodes[other]
        site = f"{g.nodes[other]['file'] if direction == 'callers' else n['file']}:{line}"
        rows.append(f"  {o['id']}  ({o['sig'][:70]})  @ {site}")
        files.append(o["file"])
    head = f"{n['id']}: {len(rows)} {direction}" + ("" if rows else " (none resolved; dynamic calls are not traced)")
    return "\n".join([head, *rows]), files


def q_find(g: Graph, text: str):
    hits = [n for n in g.nodes.values() if text.lower() in n["id"].lower()][:40]
    return "\n".join(f"{n['kind']:<8} {n['id']}  {n['file']}:{n['line']}  ({n['loc']} lines ≈ {n['tokens']} tok)" for n in hits) or "no match", []


def q_deps(g: Graph, pkg: str):
    def owner(mod):
        return mod if mod == pkg or mod.startswith(pkg + ".") else None
    out_e = [(a, b, ln) for a, b, ln in g.data["edges"]["imports"] if owner(a) and not owner(b)]
    in_e = [(a, b, ln) for a, b, ln in g.data["edges"]["imports"] if owner(b) and not owner(a)]
    file_of = {i["module"]: f for f, i in g.data["files"].items()}
    rows = [f"{pkg}: imports {len({b for _, b, _ in out_e})} modules outside, imported by {len({a for a, _, _ in in_e})}"]
    rows += [f"  → {b}  @ {file_of.get(a, a)}:{ln}" for a, b, ln in sorted(out_e)[:40]]
    rows += [f"  ← {a}  @ {file_of.get(a, a)}:{ln}" for a, b, ln in sorted(in_e)[:40]]
    return "\n".join(rows), [file_of[a] for a, _, _ in out_e + in_e if a in file_of]


EVIDENCE_LOC = re.compile(r"(?P<path>[\w./-]+\.py)(?::(?P<line>\d+))?(?::(?P<name>[A-Za-z_][\w.]*))?$")


def locate(g: Graph, evidence: str) -> dict | None:
    """Evidence strings name `path`, `path:line[:func]`, `path:Class` or `... @ path:line`."""
    token = evidence.split("@ ", 1)[1].split(" ")[0] if "@ " in evidence else evidence.split(" ")[0]
    m = EVIDENCE_LOC.match(token)
    if not m:
        return None
    path, line, name = m["path"], m["line"], m["name"]
    if line:
        hits = g.lookup(f"{path}:{line}")
    elif name:
        hits = [n for n in g.nodes.values() if n["file"] == path and n["id"].endswith(":" + name)]
    else:
        hits = [n for n in g.nodes.values() if n["file"] == path and n["kind"] == "module"]
    return hits[0] if hits else None


def q_context(g: Graph, area: str):
    """Signatures + caller counts for an area's evidence: enough to plan, no bodies."""
    latest = json.loads((Path(g.data["root"]) / ".uncle-bob" / "latest.json").read_text())
    a = next((x for x in latest["areas"] if x["id"] == area), None)
    if a is None:
        return f"no area {area}; open areas: {', '.join(x['id'] for x in latest['areas'])}", []
    rows, files = [f"[{a['tag']}] {a['title']} — score {a['score']}", f"why: {a['why']}"], []
    for ev in a["evidence"]:
        n = locate(g, ev)
        if n is None:
            rows.append(f"- {ev}")
            continue
        members = sum(1 for m in g.nodes.values() if m["id"].startswith(n["id"] + ".")
                      or (n["kind"] == "module" and m["file"] == n["file"] and m["kind"] != "module"))
        rows.append(f"- {ev}\n    {n['sig']}  {n['file']}:{n['line']}-{n['end']}  callers {len(g.calls_in.get(n['id'], []))}"
                    + (f" · {members} members" if members else ""))
        files.append(n["file"])
    rows.append("next: `show <symbol>` only for what you will change; `callers <symbol>` before changing a signature.")
    return "\n".join(rows), files


def _ambiguous(sym, hits):
    if not hits:
        return f"no symbol {sym}; try `find {sym.split('.')[-1]}`"
    return f"{len(hits)} symbols match {sym}; use an id:\n" + "\n".join(f"  {n['id']}  {n['file']}:{n['line']}" for n in hits[:20])


QUERIES = {"outline": q_outline, "show": q_show, "find": q_find, "deps": q_deps, "context": q_context,
           "callers": lambda g, s: _edges(g, s, "callers"), "callees": lambda g, s: _edges(g, s, "callees")}


def run_query(root: Path, cmd: str, arg: str) -> str:
    g = Graph.load(root)
    text, files = QUERIES[cmd](g, arg)
    shown, full = tok(text), max(g.file_tokens(files), tok(text))
    saved = full - shown
    line = (f"\n── ≈ {shown:,} tok shown · reading {len(set(files))} file(s) whole ≈ {full:,} tok"
            + (f" · saved ≈ {saved:,} ({saved * 100 // full}%)" if saved > 0 else ""))
    if not files:  # nothing found: not a query that saved anything
        return text
    with (root.resolve() / ".uncle-bob" / "tokens.jsonl").open("a") as f:
        f.write(json.dumps({"when": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "cmd": cmd, "arg": arg[:80],
                            "shown": shown, "full": full}) + "\n")
    return text + line


def read_jsonl(path: Path) -> list:
    """Rows of an append-only log; blank or half-written lines (killed write, two sessions) are skipped."""
    rows = []
    for line in path.read_text().splitlines() if path.exists() else []:
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if isinstance(row, dict):
            rows.append(row)
    return rows


def ledger(root: Path) -> dict:
    rows = read_jsonl(root / ".uncle-bob" / "tokens.jsonl")
    shown, full = sum(r["shown"] for r in rows), sum(r["full"] for r in rows)
    return {"queries": len(rows), "shown": shown, "full": full, "saved": full - shown, "recent": rows[-20:]}


def selftest():
    import os
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        r = Path(d)
        (r / "pk").mkdir()
        (r / "pk" / "__init__.py").write_text("")
        (r / "pk" / "a.py").write_text(
            "from pk.b import helper\nfrom . import b\n\nclass Svc:\n    def run(self, x):\n        return self.step(helper(x))\n"
            "    def step(self, y):\n        return b.other(y)\n" + "\n".join(f"# pad {i}" for i in range(200)) + "\n")
        (r / "pk" / "b.py").write_text("def helper(v):\n    '''Doubles.'''\n    return v * 2\n\ndef other(v):\n    return v\n")
        os.system(f"cd {d} && git init -q && git add -A")
        g = Graph.build(r, None)
        assert g.lookup("Svc.run")[0]["id"] == "pk.a:Svc.run"
        callees = {b for b, _ in g.calls_out["pk.a:Svc.run"]}
        assert callees == {"pk.a:Svc.step", "pk.b:helper"}, callees
        assert {b for b, _ in g.calls_out["pk.a:Svc.step"]} == {"pk.b:other"}
        assert [a for a, _ in g.calls_in["pk.b:helper"]] == ["pk.a:Svc.run"]
        assert ["pk.a", "pk.b", 1] in g.data["edges"]["imports"]
        out = run_query(r, "outline", "pk/a.py")
        assert "def run(self, x)" in out and "# pad" not in out and "saved" in out, out
        assert "return b.other(y)" in run_query(r, "show", "Svc.step")
        assert "pk.a:Svc.run" in run_query(r, "callers", "helper")
        assert "pk.a:Svc.step" in run_query(r, "show", "pk/a.py:8")
        led = ledger(r)
        assert led["queries"] == 4 and led["saved"] > 0, led
        assert Graph.load(r).data["signature"] == g.data["signature"]  # unchanged files: no rebuild
        (r / "pk" / "c.py").write_text("from pk.b import other\ndef go():\n    return other(1)\n")
        os.system(f"cd {d} && git add -A")
        assert "pk.c:go" in Graph.load(r).nodes  # a new tracked file triggers a rebuild
        g = Graph.load(r)
        assert [n["id"] for n in g.lookup("pk/b.py:5")] == ["pk.b:other"]
        assert g.lookup("k/b.py:5") == []  # suffix of another path is not a match
        assert g.lookup("b.py:helper") == []  # no line number: no crash
        before = ledger(r)["queries"]
        run_query(r, "callers", "nope")
        assert ledger(r)["queries"] == before  # a miss is not logged
        with (r / ".uncle-bob" / "tokens.jsonl").open("a") as f:
            f.write('\n{"shown": 1,\n')  # blank + half-written line
        assert ledger(r)["queries"] == before
    print("selftest ok")


if __name__ == "__main__":
    args = sys.argv[1:]
    if not args or args[0].startswith("-") and args[0] != "--selftest":
        print(__doc__)
        sys.exit(0 if args and args[0] in ("-h", "--help") else 2)
    if "--selftest" in args:
        selftest()
        sys.exit()
    root, cmd = Path(args[0]), (args[1] if len(args) > 1 else "stats")
    if cmd == "build":
        src = args[args.index("--src") + 1] if "--src" in args else None
        print(json.dumps(Graph.build(root, src).stats()))
    elif cmd == "stats":
        print(json.dumps({**Graph.load(root).stats(), "ledger": {k: v for k, v in ledger(root.resolve()).items() if k != "recent"}}))
    elif cmd in QUERIES and len(args) > 2:
        print(run_query(root, cmd, " ".join(args[2:])))
    else:
        print(__doc__)
        sys.exit(2)
