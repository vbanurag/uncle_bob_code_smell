"""Martin package metrics + Clean Code measurements for a Python repo. Stdlib only.

usage: python3 metrics.py <repo_root> [--src app] [--json]
       python3 metrics.py --selftest
"""

import ast
import json
import sys
import warnings
from collections import defaultdict
from pathlib import Path

warnings.filterwarnings("ignore", category=SyntaxWarning)  # scanned code's own bad escapes
SKIP_DIRS = {".venv", "venv", "node_modules", ".git", "__pycache__", "build", "dist", "migrations"}
MAX_FN_LINES, MAX_PARAMS, MAX_NEST, MAX_METHODS, MAX_CLASS_LINES, MAX_FILE = 20, 3, 3, 20, 300, 500
NEST_NODES = (ast.If, ast.For, ast.AsyncFor, ast.While, ast.With, ast.AsyncWith, ast.Try, ast.Match)


def py_files(root: Path):
    """Tracked files only when in a git repo (skips venvs, vendored and untracked dirs)."""
    import subprocess
    r = subprocess.run(["git", "ls-files", "-z", "--", "*.py"], cwd=root, capture_output=True, text=True)
    if r.returncode == 0:
        yield from (root / f for f in r.stdout.split("\0") if f and not SKIP_DIRS.intersection(Path(f).parts))
        return
    for p in root.rglob("*.py"):
        if not SKIP_DIRS.intersection(p.parts):
            yield p


def is_test(p: Path) -> bool:
    return "tests" in p.parts or p.name.startswith("test_")


def depth(node, d=0) -> int:
    kids = [depth(c, d + isinstance(c, NEST_NODES)) for c in ast.iter_child_nodes(node)
            if not isinstance(c, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    return max(kids, default=d)


def is_abstract(cls: ast.ClassDef) -> bool:
    bases = {ast.unparse(b).split(".")[-1] for b in cls.bases}
    if bases & {"ABC", "Protocol"} or any("ABCMeta" in ast.unparse(k.value) for k in cls.keywords):
        return True
    return any("abstractmethod" in ast.unparse(d) for f in cls.body
               if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) for d in f.decorator_list)


def flag_params(fn) -> int:
    a = fn.args
    params = a.posonlyargs + a.args + a.kwonlyargs
    defaults = dict(zip([p.arg for p in (a.posonlyargs + a.args)][::-1], a.defaults[::-1]))
    defaults.update({p.arg: d for p, d in zip(a.kwonlyargs, a.kw_defaults) if d is not None})
    n = 0
    for p in params:
        ann = ast.unparse(p.annotation) if p.annotation else ""
        dflt = defaults.get(p.arg)
        if ann == "bool" or (isinstance(dflt, ast.Constant) and isinstance(dflt.value, bool)):
            n += 1
    return n


def swallowed(h: ast.ExceptHandler) -> bool:
    broad = h.type is None or ast.unparse(h.type) in {"Exception", "BaseException"}
    return broad and len(h.body) == 1 and isinstance(h.body[0], (ast.Pass, ast.Continue))


def type_switch(fn) -> bool:
    return sum(isinstance(n, ast.Call) and getattr(n.func, "id", "") == "isinstance"
               for n in ast.walk(fn)) >= 3


def commented_code(src: str) -> int:
    hits = 0
    for line in src.splitlines():
        s = line.strip()
        if s.startswith("#") and not s.startswith(("#!", "# noqa", "# type:", "# shortcut")):
            body = s.lstrip("# ")
            try:
                tree = ast.parse(body)
                if tree.body and not isinstance(tree.body[0], ast.Expr) or body.endswith((")", ":")):
                    hits += 1
            except SyntaxError:
                pass
    return hits


def package_of(path: Path, root: Path) -> str:
    rel = path.relative_to(root).parent
    return ".".join(rel.parts) or "<root>"


def resolve(mod: str, pkgs: set) -> str | None:
    parts = mod.split(".")
    for i in range(len(parts), 0, -1):
        if ".".join(parts[:i]) in pkgs:
            return ".".join(parts[:i])
    return None


def scc(graph: dict) -> list:
    """Tarjan: return cycles (components with >1 node)."""
    idx, low, stack, on, out, i = {}, {}, [], set(), [], [0]

    def visit(v):
        idx[v] = low[v] = i[0]
        i[0] += 1
        stack.append(v)
        on.add(v)
        for w in graph.get(v, ()):
            if w not in idx:
                visit(w)
                low[v] = min(low[v], low[w])
            elif w in on:
                low[v] = min(low[v], idx[w])
        if low[v] == idx[v]:
            comp = []
            while True:
                w = stack.pop()
                on.discard(w)
                comp.append(w)
                if w == v:
                    break
            if len(comp) > 1:
                out.append(sorted(comp))

    sys.setrecursionlimit(10000)
    for v in list(graph):
        if v not in idx:
            visit(v)
    return out


def analyze(root: Path, src: str | None = None) -> dict:
    root = root.resolve()
    base = root / src if src else root
    srcs = [p for p in py_files(base) if not is_test(p)]
    tests = [p for p in py_files(root) if is_test(p)]  # tests usually live outside --src
    pkg_root = base.parent if src else root  # src/flask -> "flask", so absolute imports resolve
    pkgs = {package_of(p, pkg_root) for p in srcs}

    fns, classes, edges = [], [], defaultdict(set)
    lazy_imports, swallow, cc_lines, loc, big_files, big_loc = 0, 0, 0, 0, [], 0
    sites, swallow_at = {}, []  # first import site per package edge; swallowed-except locations
    pkg_classes = defaultdict(lambda: [0, 0])  # [abstract, total]

    for p in srcs:
        text = p.read_text(errors="ignore")
        loc += sum(1 for line in text.splitlines() if line.strip())
        if text.count("\n") > MAX_FILE:
            big_files.append((str(p.relative_to(root)), text.count("\n")))
            big_loc += sum(1 for line in text.splitlines() if line.strip())
        cc_lines += commented_code(text)
        try:
            tree = ast.parse(text)
        except SyntaxError:
            continue
        me = package_of(p, pkg_root)
        for node in ast.walk(tree):
            if isinstance(node, (ast.Import, ast.ImportFrom)):
                if isinstance(node, ast.ImportFrom) and node.level:
                    anchor = p.relative_to(pkg_root).parent.parts
                    anchor = anchor[: len(anchor) - (node.level - 1)] if node.level > 1 else anchor
                    names = [".".join([*anchor, node.module] if node.module else anchor)]
                elif isinstance(node, ast.ImportFrom):
                    names = [node.module or ""]
                else:
                    names = [a.name for a in node.names]
                for n in names:
                    tgt = resolve(n, pkgs)
                    # parent -> own subpackage (facade re-exports) is one component, not coupling
                    if tgt and tgt != me and not tgt.startswith(me + "."):
                        edges[me].add(tgt)
                        sites.setdefault((me, tgt), f"{p.relative_to(root)}:{node.lineno}")
            elif isinstance(node, ast.ExceptHandler) and swallowed(node):
                swallow += 1
                swallow_at.append(f"{p.relative_to(root)}:{node.lineno}")
            elif isinstance(node, ast.ClassDef):
                methods = [f for f in node.body if isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef))]
                classes.append({"name": f"{p.relative_to(root)}:{node.name}", "methods": len(methods),
                                "lines": node.end_lineno - node.lineno + 1})
                pkg_classes[me][0] += is_abstract(node)
                pkg_classes[me][1] += 1
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                a = node.args
                params = [x.arg for x in a.posonlyargs + a.args + a.kwonlyargs if x.arg not in ("self", "cls")]
                body_start = node.body[0].lineno
                if isinstance(node.body[0], ast.Expr) and isinstance(getattr(node.body[0], "value", None), ast.Constant):
                    body_start = node.body[1].lineno if len(node.body) > 1 else node.end_lineno
                fns.append({"name": f"{p.relative_to(root)}:{node.lineno}:{node.name}",
                            "lines": node.end_lineno - body_start + 1, "params": len(params),
                            "nest": depth(node), "flags": flag_params(node), "type_switch": type_switch(node)})
                lazy_imports += sum(isinstance(n, (ast.Import, ast.ImportFrom)) and resolve(
                    getattr(n, "module", None) or "", pkgs) is not None for n in ast.walk(node))

    ca = defaultdict(set)
    for src_pkg, tgts in edges.items():
        for t in tgts:
            ca[t].add(src_pkg)
    packages = []
    for pk in sorted(pkgs):
        ce_n, ca_n = len(edges.get(pk, ())), len(ca.get(pk, ()))
        inst = ce_n / (ca_n + ce_n) if ca_n + ce_n else 0.0
        ab, tot = pkg_classes[pk]
        absr = ab / tot if tot else 0.0
        packages.append({"package": pk, "Ca": ca_n, "Ce": ce_n, "I": round(inst, 2), "A": round(absr, 2),
                         "D": round(abs(absr + inst - 1), 2), "classes": tot})
    inst_of = {p["package"]: p["I"] for p in packages}
    all_edges = [(s, t) for s, ts in edges.items() for t in ts]
    sdp_bad = [(s, t) for s, t in all_edges if inst_of[t] > inst_of[s]]
    cycles = scc({k: sorted(v) for k, v in edges.items()})
    in_cyc = {pk for c in cycles for pk in c}
    # Edges inside a cycle that also point toward instability: the first ones to invert.
    cycle_breakers = sorted(({"from": s, "to": t, "at": sites[(s, t)], "dI": round(inst_of[t] - inst_of[s], 2)}
                             for s, t in sdp_bad if s in in_cyc and t in in_cyc), key=lambda e: -e["dI"])

    n = max(len(fns), 1)
    pct = lambda cond: sum(1 for f in fns if cond(f)) / n  # noqa: E731
    cls_ok = sum(c["methods"] <= MAX_METHODS and c["lines"] <= MAX_CLASS_LINES for c in classes) / max(len(classes), 1)
    test_loc = sum(sum(1 for line in t.read_text(errors="ignore").splitlines() if line.strip()) for t in tests)
    kloc = max(loc / 1000, 0.001)
    weighted = [p for p in packages if p["classes"] and p["Ca"] + p["Ce"]]
    mean_d = sum(p["D"] for p in weighted) / len(weighted) if weighted else 0.0
    in_cycle = sum(len(c) for c in cycles)

    clamp = lambda x: round(max(0.0, min(10.0, x)), 1)  # noqa: E731
    cc = {
        "CC-F1 small functions (<=20 lines)": clamp(10 * pct(lambda f: f["lines"] <= MAX_FN_LINES)),
        "CC-F3 few params (<=3)": clamp(10 * pct(lambda f: f["params"] <= MAX_PARAMS)),
        "CC-F2 shallow nesting (<=3)": clamp(10 * pct(lambda f: f["nest"] <= MAX_NEST)),
        "CC-F4 no flag args": clamp(10 * pct(lambda f: f["flags"] == 0)),
        "CC-E1 no swallowed errors": clamp(10 - 2 * swallow / kloc),
        "CC-C1 no commented-out code": clamp(10 - cc_lines / kloc),
        "CC-SRP small classes": clamp(10 * cls_ok),
        "CC-V1 small files (<=500 lines)": clamp(10 * (1 - big_loc / max(loc, 1))),  # share of code in files <= 500 lines
        "CC-T1 test ratio (1:1 = 10)": clamp(10 * test_loc / max(loc, 1)),
    }
    dp = {
        "OCP no type switches": clamp(10 - 50 * pct(lambda f: f["type_switch"])),
        "ADP acyclic packages": clamp(10 - 10 * in_cycle / max(len(pkgs), 1)),
        "ADP lazy-import workarounds": clamp(10 - 2 * lazy_imports / kloc),
        "SDP stable direction": clamp(10 * (1 - len(sdp_bad) / max(len(all_edges), 1))),
        "SAP/DIP main-sequence (1-mean D)": clamp(10 * (1 - mean_d)),
    }
    top = lambda key, k=10: sorted(fns, key=lambda f: -f[key])[:k]  # noqa: E731
    return {
        "loc": loc, "test_loc": test_loc, "files": len(srcs), "functions": len(fns), "classes": len(classes),
        "scores": {"clean_code": cc, "design_principles": dp,
                   "clean_code_total": round(sum(cc.values()) / len(cc), 1),
                   "design_principles_total": round(sum(dp.values()) / len(dp), 1)},
        "packages": sorted(packages, key=lambda p: -p["D"]),
        "fn_hist": [{"bin": lbl, "count": sum(lo <= f["lines"] <= hi for f in fns)} for lbl, lo, hi in
                    (("1-5", 0, 5), ("6-10", 6, 10), ("11-20", 11, 20), ("21-40", 21, 40),
                     ("41-80", 41, 80), ("81-160", 81, 160), ("160+", 161, 10**9))],
        "edges": sorted([s, t] for s, t in all_edges),
        "cycles": cycles, "cycle_breakers": cycle_breakers[:15], "sdp_violations": sdp_bad[:30],
        "swallowed_errors": swallow, "swallowed_at": swallow_at[:20],
        "commented_code_lines": cc_lines, "lazy_internal_imports": lazy_imports,
        "worst": {"longest": top("lines"), "most_params": top("params"), "deepest": top("nest"),
                  "type_switches": [f["name"] for f in fns if f["type_switch"]][:20],
                  "flag_args": [f for f in top("flags", 15) if f["flags"]],
                  "big_files": sorted(big_files, key=lambda f: -f[1]), "biggest_classes": sorted(classes, key=lambda c: -c["lines"])[:10]},
    }


def selftest():
    import tempfile
    with tempfile.TemporaryDirectory() as d:
        r = Path(d)
        (r / "a").mkdir()
        (r / "b").mkdir()
        (r / "a" / "x.py").write_text("from b.y import Y\nclass X:\n    def f(self, flag: bool = False):\n        try:\n            pass\n        except Exception:\n            pass\n")
        (r / "b" / "y.py").write_text("from abc import ABC\nfrom a.x import X\nclass Y(ABC):\n    pass\n")
        out = analyze(r)
        assert out["cycles"] == [["a", "b"]], out["cycles"]
        assert out["swallowed_errors"] == 1
        pk = {p["package"]: p for p in out["packages"]}
        assert pk["b"]["A"] == 1.0 and pk["a"]["A"] == 0.0
        assert out["worst"]["longest"][0]["params"] == 1
        assert out["scores"]["clean_code"]["CC-F4 no flag args"] == 0.0
    with tempfile.TemporaryDirectory() as d:
        r = Path(d)
        (r / "src" / "pk" / "sub").mkdir(parents=True)
        (r / "src" / "pk" / "a.py").write_text("from pk.sub.b import B\n")
        (r / "src" / "pk" / "sub" / "b.py").write_text("from pk.a import x\nclass B:\n    pass\n")
        out = analyze(r, "src/pk")
        assert {p["package"] for p in out["packages"]} == {"pk", "pk.sub"}, out["packages"]
        assert out["cycles"] == [], out["cycles"]  # parent -> child is not coupling
        assert {p["package"]: p["Ca"] for p in out["packages"]}["pk"] == 1
    print("selftest ok")


if __name__ == "__main__":
    args = sys.argv[1:]
    if "--selftest" in args:
        selftest()
        sys.exit()
    src = args[args.index("--src") + 1] if "--src" in args else None
    result = analyze(Path(args[0]), src)
    if "--json" in args:
        print(json.dumps(result, indent=1))
    else:
        s = result["scores"]
        print(f"LOC {result['loc']}  test LOC {result['test_loc']}  files {result['files']}  "
              f"functions {result['functions']}  classes {result['classes']}")
        for group in ("clean_code", "design_principles"):
            print(f"\n{group}: {s[group + '_total']}/10")
            for k, v in s[group].items():
                print(f"  {v:>4}  {k}")
        print(f"\ncycles: {result['cycles']}")
        print("worst-D packages:", [(p["package"], p["I"], p["A"], p["D"]) for p in result["packages"][:8]])
