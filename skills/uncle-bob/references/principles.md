# The rulebook

Two sources. Cite them by tag (e.g. `[DIP]`, `[CC-F1]`) in every finding.

- **DPDP**: Robert C. Martin, *Design Principles and Design Patterns* (2000).
- **CC**: Robert C. Martin, *Clean Code* (2008).

## DPDP 1. Symptoms of rotting design (the why behind every finding)

| Tag | Symptom | Looks like |
|---|---|---|
| `[ROT-rigid]` | Rigidity | One change forces a cascade of edits in other modules. |
| `[ROT-fragile]` | Fragility | A change breaks code in places with no visible link to it. |
| `[ROT-immobile]` | Immobility | Useful code can't be reused elsewhere without dragging its dependencies along. |
| `[ROT-viscous]` | Viscosity | The hack is easier than the design-preserving change (design viscosity), or the build/test loop is so slow people skip it (environment viscosity). |

Martin: the root cause of all four is **bad dependency management**. A finding
that can't name which symptom it causes or prevents is taste, not a finding.

## DPDP 2. Class design principles

| Tag | Principle | Statement | Smells |
|---|---|---|---|
| `[OCP]` | Open-Closed | A module should be open for extension but closed for modification. | `if/elif` or `match` on a type/kind/vertical/source string that grows each feature; `isinstance` ladders; new feature = edit a central function instead of adding a class/entry. Fix: polymorphism (dynamic) or a registry/table (data-driven) — the *abstract server* shape. |
| `[LSP]` | Liskov Substitution | Subclasses should be substitutable for their base classes. | Override that raises `NotImplementedError`/no-ops a base behaviour ("degenerate derived"); override that narrows inputs or widens outputs; callers that `isinstance`-check a subtype before using it. Design by contract: preconditions no stronger, postconditions no weaker. |
| `[DIP]` | Dependency Inversion | Depend upon abstractions. Do not depend upon concretions. | High-level policy imports a concrete client/SDK/DB directly; `Foo()` constructed deep inside business logic; no seam to swap in a test double. Volatile concretions are the danger — depending on stable concretions (stdlib, `str`) is fine. |
| `[ISP]` | Interface Segregation | Many client-specific interfaces are better than one general-purpose interface. | Fat base class/protocol whose clients each use a slice; one `Service` class every module imports for one method; a client recompiles/retests for changes it never uses. |

SRP is not in DPDP (it appears in Martin's later work and CC ch.10) — cite it
as `[CC-SRP]`.

## DPDP 3. Package principles

Cohesion (what goes in a package):

| Tag | Principle | Statement |
|---|---|---|
| `[REP]` | Release Reuse Equivalency | The granule of reuse is the granule of release. |
| `[CCP]` | Common Closure | Classes that change together belong together. |
| `[CRP]` | Common Reuse | Classes that aren't reused together should not be grouped together. |

Coupling (between packages):

| Tag | Principle | Statement |
|---|---|---|
| `[ADP]` | Acyclic Dependencies | The dependencies between packages must not form cycles. Break a cycle with a new package or by inverting one edge with an interface (DIP). Python tell: imports done inside functions "to avoid circular import". |
| `[SDP]` | Stable Dependencies | Depend in the direction of stability. A package should only depend on packages more stable (lower I) than itself. |
| `[SAP]` | Stable Abstractions | Stable packages should be abstract packages. Stability without abstraction = rigid; abstraction without dependents = useless. |

## DPDP 4. Metrics (computed by `scripts/metrics.py`)

- `Ca` afferent coupling: packages outside P that depend on P.
- `Ce` efferent coupling: packages outside P that P depends on.
- `I = Ce / (Ca + Ce)` instability; 0 = maximally stable, 1 = maximally unstable.
- `A = abstract classes / total classes`; abstract = ABC, Protocol, or has `@abstractmethod`.
- `D = |A + I - 1|` distance from the main sequence. 0 is ideal.
  - Low A, low I → **zone of pain** (concrete and everyone depends on it: rigid).
  - High A, high I → **zone of uselessness** (abstract and nobody uses it).
  - Utility packages of pure functions/constants (e.g. `utils`, `config`) legitimately sit in the zone of pain if they rarely change — say so, don't flag blindly.

## DPDP 5. Patterns and the principle each serves

| Pattern | Serves | Use when |
|---|---|---|
| Abstract Server | OCP, DIP | Client depends on an interface, server implements it. |
| Adapter | DIP, OCP | Third-party/legacy class can't implement your interface — wrap it. |
| Observer | DIP, OCP | Subject must notify without knowing concrete listeners. |
| Bridge | OCP | Two axes of variation would explode a hierarchy. |
| Abstract Factory | DIP | Creation of concretions must stay out of policy code — the one place allowed to name concrete classes. |

Martin's own caveat: apply a principle where change is *expected*. A pattern
added for a change that never comes is needless complexity — the lazy lead
rejects it.

## CC. Clean Code checklist

| Tag | Rule | Measurable threshold (scorer) |
|---|---|---|
| `[CC-N1]` | Intention-revealing, pronounceable, searchable names; no encodings, no `data/info/mgr/tmp/obj`; classes = nouns, functions = verbs. | Judged by reading. |
| `[CC-F1]` | Functions are small. | ≤ 20 lines body. |
| `[CC-F2]` | Do one thing; one level of abstraction per function (stepdown rule). | Judged; nesting depth ≤ 3 is the proxy. |
| `[CC-F3]` | Few arguments: 0–2 ideal, 3 needs a reason, more needs a parameter object. | ≤ 3 params (excl. self/cls). |
| `[CC-F4]` | No flag arguments — a boolean param means the function does two things. | No `bool`-typed/defaulted params. |
| `[CC-F5]` | No side effects hidden behind a query name; command-query separation. | Judged. |
| `[CC-F6]` | DRY — duplication is the root of evil in software. | Judged. |
| `[CC-C1]` | Comments don't make up for bad code; explain *why*, never *what*; delete commented-out code. | Commented-out code blocks counted. |
| `[CC-E1]` | Use exceptions, not error codes; don't return/pass `None` as an error signal; never swallow errors. | `except: pass` / `except Exception: pass\|continue` counted. |
| `[CC-E2]` | Write try/except first; keep the try body small. | Judged. |
| `[CC-B1]` | Boundaries: wrap third-party APIs behind your own interface (= Adapter / DIP). | Judged. |
| `[CC-T1]` | Tests are F.I.R.S.T.: fast, independent, repeatable, self-validating, timely; one concept per test. | Test/source LOC ratio reported. |
| `[CC-V1]` | Vertical formatting: files ~200 lines, rarely over 500; newspaper order (high-level first). | Share of code living in files ≤ 500 lines. |
| `[CC-SRP]` | Classes are small; one reason to change. | ≤ 20 methods and ≤ 300 lines. |
| `[CC-G1]` | Law of Demeter — talk to friends, not strangers (`a.b().c().d()` train wrecks). | Judged. |
| `[CC-G2]` | Boy-scout rule: leave the code cleaner than you found it — but only the code you touched. | Judged. |
| `[CC-G3]` | Magic numbers/strings → named constants. | Judged. |
