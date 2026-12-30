# skill-forge — foundry details

Heavy reference for `skill-forge`. This file holds the **phase internals,
rewrite lane, triple-judge contract, managed-install safety model, and the
changelog** — only load it when the overview
(`foundry-overview.md`) doesn't answer your question.

Load order:

1. `foundry-overview.md` — load on first invocation (~3000 tokens). Covers
   install, CLI flags, Phase 5 output, failure mode catalog.
2. `foundry-details.md` (this file) — load only when troubleshooting
   (~4500 tokens). Covers phases, judges, managed-install safety, and the
   changelog.

If a flag's default here differs from `argparse` in `scripts/run.py`, the
code is authoritative and this file is the defect.

Related docs:

- `foundry-overview.md` — the load-on-first-trigger page.
- `../README.md` — one-page pointer + quick start.
- `../SKILL.md` — the skill body itself (the artifact other agents load).
- `../tests/_artifacts/e2e-skillopt-self.md` — the captured E2E smoke run.
- `../../.superpowers/sdd/plans/2026-10-14-skill-forge/progress.md` — the v1
  ruling ledger (RULING-1 .. RULING-9, immutable).
- `../../.superpowers/sdd/plans/2026-10-15-skill-forge-v2/progress.md` — the
  v2 ruling ledger (RULING-6 corollary, RULING-9 v2 corollary, RULING-10).

---

## 0. Ruling index

Every ruling that constrains behaviour is cited below with the commit that
landed it.

| Ruling | Subject | Commit |
|---|---|---|
| RULING-1 | `judge()` skips the rubric when `llm_call is None` | `4fc95e2` |
| RULING-2 | T7 step-5 expected reason (`rc=0` path) corrected | `66a7cf0` |
| RULING-3 | frontmatter fence = first `---` after line 1; `__init__.py` added | `353686f` |
| RULING-4 | `pythonpath = ["."]` so bare `pytest -q` works | `5a7c2dd` |
| RULING-5 | `description:` must be a YAML block scalar (`>-`) | `14c4ac9` |
| RULING-6 | `audit()` precedence: contract scan before body-length | `9155b4e` |
| RULING-7 | `bootstrap()` cycles the template bucket to reach `n_tasks` | `fd86978` |
| RULING-8 | rubric-skipped is invisible in the verdict; `baseline` reserved (v1) / consumed by the rubric prompt (v2-T2, `3020cb2`) | `4fc95e2` |
| RULING-9 | `route()` subprocess is unguarded → wrap at the call site | `bec007e`, wrapped `66a7cf0` |
| RULING-6 corollary | `audit()` fixtures targeting `contract`/`prompt` must start `description` with `Use when` | `4e3c1b4` |
| RULING-9 v2 | Router invokes the shim with `sys.executable`; shim takes the skill dir via `SKILL_DIR` env or `argv[0]` | `072db5e` |
| RULING-9 v2 corollary | `{**os.environ, "SKILL_DIR": ...}` — the router's value outranks any ambient `SKILL_DIR` | `5b2ab23` |
| RULING-10 | The dead `env` `RootCause` member and `TEMPLATES` bucket are dropped (Option A) | `b31ec91` |

The full text of each ruling lives in the v1 / v2 ledgers (paths above).

---

## 3. The six phases

`run.py` defines `PHASES = ("audit", "scope", "bootstrap", "forward",
"verify", "materialize")` and emits one `[phase N] name: …` line per phase via
`_emit()`. Phases run unconditionally; there is no short-circuit.

| Phase | Verb | Module | Landed |
|---|---|---|---|
| 0 | audit | `scripts/audit.py` | `9155b4e` |
| 1 | scope | argparse (`--scope`) | `66a7cf0` |
| 2 | bootstrap | `scripts/bootstrap_benchmark.py` | `fd86978` |
| 3 | forward | `scripts/router.py` + shim | `bec007e`, wrap `66a7cf0` |
| 4 | verify | `scripts/judge_triple.py` | `4fc95e2` |
| 5 | materialize | `scripts/run.py::_materialize` | `66a7cf0` |

### Phase 0 — audit (`root_cause` classification)

`audit(skill_dir) -> AuditReport(root_cause, confidence, evidence,
recommend_scope)`. `RootCause` is
`Literal["prompt", "routing", "contract", "missing", "other"]` (**v2**, five
members — v1 declared a sixth, `"env"`, that no branch ever returned; see
§ 9 RULING-10).

**RULING-6 (`9155b4e`) fixes this precedence order.** Deterministic
structural defects outrank soft quality heuristics; the plan's original
ordering made its own contract test unsatisfiable, because a fixture with a
6-char body short-circuited into `prompt` before the contract scan ran.

1. `missing` — `SKILL.md` absent → confidence `1.0`, scope `create`.
2. `FrontmatterError` → `other`, confidence `0.5`, scope `audit-only`.
3. `routing` — description does not start with `Use when` → `0.85`, scope `improve`.
4. **`contract`** — any `scripts/*.py` containing the substring `does_not_exist` → `0.9`, scope `audit-only`.
5. `prompt` — body under 60 chars → `0.8`, scope `improve`.
6. `other` — nothing matched → `0.4`, scope `audit-only`.

The precedence rule, restated: **contract > prompt**. An unresolvable import
is true-or-false and actionable at a known file; body length is a proxy that
is frequently a *symptom* of an earlier break.

Two known v1 limits:

- **RESOLVED in v2.** v1's `"env"` was a **dead** `RootCause` value — declared
  in the `Literal`, never returned by any branch. v2-T6 dropped the member and
  the matching `bootstrap_benchmark.TEMPLATES` bucket (RULING-10, Option A).
  Nothing that worked under v1 changes; only direct references to `"env"`
  break. External callers that round-trip an `"env"` root cause must add the
  classifier branch, the `Literal` member, the bucket, and the docs together —
  see § 9.
- **STILL TRUE.** The contract scan is a fixture-shaped substring heuristic
  (`does_not_exist` inside `scripts/*.py`), **not** an import resolver — do not
  read it as shipping general-purpose contract checking.

**Fixture precondition (RULING-6 corollary).** Because `routing` (step 3)
fires before `contract` (step 4) and `prompt` (step 5), **any fixture that
intends to exercise the `contract` or `prompt` branch must start `description`
with `Use when …`.** Without it, `routing` short-circuits first and the later
branches are unreachable — a test can look like it covers the body-length
heuristic while actually only re-testing `routing`.

### Phase 2 — bootstrap (RULING-7, `fd86978`)

`bootstrap(skill_dir, report, n_tasks=15) -> Path` writes
`<skill_dir>/skillopt-benchmark.jsonl`. **The default is 15 data rows per
root cause, not 3.** (Since v0.3.3 hero-query rows from
`references/hero-queries.md` take precedence; the template bucket is the
fallback.) Every bucket in `TEMPLATES` holds exactly 3 prompts, so
the plan's original `tasks[:n_tasks]` slice saturated at 3 for any
`n_tasks >= 3`, silently voiding the signature default. The binding
implementation cycles the bucket instead:

```python
for i, prompt in enumerate((tasks[k % len(tasks)] for k in range(n_tasks)), start=1):
```

Consequences to know: each bucket's 3 prompts recur 5× at the default, so
**duplicate `task` strings are expected v1 behaviour, not a bug**. The file is
sentinel-marked — its literal tail line is `# HERO_QUERY_EVAL_SET` (v0.3.3;
it was `# BOOTSTRAP_PENDING_REVIEW` before hero-query integration). Any JSONL
reader **must skip `#`-prefixed lines**; a naive `json.loads` on every line
crashes on the sentinel. Since v0.3.3 the benchmark carries hero-query rows
built from `references/hero-queries.md` when present (kind / expected / query /
why), and `run.py` passes the benchmark path to `judge_triple.judge()` so the
rubric prompt renders a `HERO QUERIES / BENCHMARK` block (max 20 rows).
Unknown root causes without a hero file fall back to `TEMPLATES["other"]`
via `TEMPLATES.get(root_cause, TEMPLATES["other"])`.

### Sample output — the T8 E2E smoke

Verbatim from `../tests/_artifacts/e2e-skillopt-self.md` (run against a copy
of the installed `skill-optimizer`, exit code `2`) — a v0.2-era run, kept as the
historical record:

```
[phase 0] audit: root_cause=routing scope=improve
warning: requested scope 'audit-only' differs from recommended 'improve'
[phase 1] scope: user chose audit-only
[phase 2] bootstrap: benchmark=C:\Temp\e2e-target\skill-optimizer\skillopt-benchmark.jsonl
[phase 3] forward: target=gbrain-skillopt degraded=False exit=1   # v0.2 marker (v0.3 prints `rewrite`)
[phase 4] verify: det=False rubric-skipped spot=None accept=False
[phase 5] materialize: wrote audit-report.md
```

The benchmark that run generated holds 15 data rows plus the sentinel (16
lines), confirming RULING-7's default at the default `n_tasks`.

## 4. The rewrite lane (v0.3 — no gbrain)

**v0.2 forwarded Phase 3 to `gbrain skillopt`. v0.3 forwards nothing.**

### What v0.2 did, and why it broke

`scripts/router.py::route()` looked for an optimizer with
`shutil.which("gbrain")` and, when it found one, ran it:

```python
cmd = [gbrain_bin, "skillopt", skill_dir.name, "--dry-run", "--bootstrap-reviewed"]
```

Three defects followed, in order of how often they bit:

1. **The binary's presence was not its health.** `shutil.which()` answers "is
   there a file at this path?", not "does it run?". On this host the bun shim
   `gbrain.exe` was still on `PATH` while the npm package behind it had been
   removed, so every invocation died with:

   ```
   error: Module not found ".../node_modules/gbrain/src/cli.ts"
   ```

   The router took the gbrain branch anyway, and the run failed *inside* the
   forward phase — the skill looked broken for a reason that had nothing to do
   with skills.

2. **The child touched the user's real brain.** Without an isolated
   `GBRAIN_HOME`, a live `gbrain serve` holding the PGLite datastore made the
   child exit 1 with `Error [pglite_busy]`.

3. **The forward produced nothing to judge.** `gbrain skillopt --dry-run`
   never wrote a file, and `run.py` set `candidate = skill_dir / "SKILL.md"` —
   the *unchanged* target. The rubric therefore compared the candidate with
   its own pre-run snapshot, and `best.md` was a copy of the original. The
   `improve` scope had never actually improved anything.

### What v0.3 does instead

**The caller is the optimizer.** skill-forge is a recipe for an agent, and the
agent *is* the model — there is no reason to outsource the rewrite to a second
process that needs its own brain, its own database, and its own config file.
What skill-forge supplies is the contract around the rewrite:

| Phase | What skill-forge provides |
|---|---|
| 0 audit | the root cause, and the measured token cost |
| 2 bootstrap | the benchmark the rewrite must satisfy |
| 3 rewrite | the pre-run snapshot — the BEFORE state the gate measures against |
| 4 verify | the three-judge gate |
| 5 materialize | `best.md` / `proposed.md`, never an in-place overwrite |

`route()` is now a **pure decision function**. It never runs a subprocess and
never touches `PATH`:

```python
def route(skill_dir, scope, report, *, candidate=None) -> RouteResult:
    if scope == "retire":
        return RouteResult("diagnose-only", 0, "retire: no rewrite, no change to the target skill",
                           degraded=True, reason="retire-scope")
    if is_managed(skill_dir):
        return RouteResult("diagnose-only", 0, "...managed-install-safety...",
                           degraded=True, reason="managed-install-safety")
    if scope == "audit-only":
        return RouteResult("diagnose-only", 0, "audit-only: no rewrite requested",
                           degraded=True, reason="audit-only-scope")
    if scope == "create":
        return RouteResult("diagnose-only", 0, "create: author directly with `--scope create --spec <file.json>` ...",
                           degraded=True, reason="create-uses-author-lane")
    if scope == "improve":
        return RouteResult("rewrite", 0, "rewrite: rewrite SKILL.md in place (or pass --candidate <file>) ...")
```

### The candidate

`--candidate <file>` is the file the gate judges; without it the target's own
`SKILL.md` is the candidate. The baseline is always the pre-run snapshot, so
"did this get better?" is measurable against a real BEFORE state — the defect
that made v0.2's `improve` a no-op.

The `create` scope now points at the **in-repo authoring lane**
(`scripts/author.py`), which applies the token rubric *at generation time*.
The v0.2 shim (`_legacy_init_skill.py` → `skill-creator/scripts/init_skill.py`)
was deleted in v0.3: the vendored `skill-creator/` tree was already gone from
the repo, so the shim could only fail.

### The failure modes that no longer exist

Because there is no subprocess, the RULING-9 failure modes are gone by
construction: there is no "optimizer absent", no "optimizer present but
broken", and no un-guarded `subprocess.run` to propagate out of `route()`.
`run.py` keeps its `try/except` as a belt-and-braces guard for a future
lane that does shell out.

## 5. Triple-judge contract

`judge(candidate, baseline, report, *, llm_call=None, spot_input=None) ->
TripleVerdict(deterministic_pass, llm_score, spot_accepted, accept)` in
`scripts/judge_triple.py`. Three independent judges, per spec § 6.4
"三路并行": the **deterministic** trace `_deterministic_trace(candidate)`
(requires the file to parse as frontmatter — `FrontmatterError` → `False` —
`name` a non-empty string, `description` lowercasing to a `Use when` prefix,
and no `TODO`/`TBD` in the body); the **LLM rubric**
`max(0.0, min(1.0, llm_call(f"score {candidate}")))`, passing at `>= 0.6`; and
the **spot-check**, `None` when unwired or `bool(spot_input.get("verdict"))`,
where only an explicit `False` blocks acceptance.

`accept = det and rubric_pass and (spot is not False)`.

### RULING-1 (`4fc95e2`): absence skips the rubric, it is not a failure

When `llm_call is None`, the gate is **skipped**:

```python
if llm_call is None:
    llm_score = 0.0    # RULING-1: rubric absent → score 0, gate SKIPPED
    rubric_pass = True
```

Defaulting the score to a passive `0.5` would put absence *below* the `0.6`
threshold, making "no judge" indistinguishable from "the judge said no" —
contradicting the spec intent that absent ≠ refuse. The cost of getting this
backwards: honest local-only runs would exit `2` even when deterministic and
spot both pass.

### RULING-8 (`4fc95e2`): derive rubric state from the call site, never from the score

**Part 1 — branch on `llm_call is None` at the call site.**
`llm_score == 0.0` is **ambiguous**: it is what a skipped rubric returns, but
`max(0.0, …)` also clamps a real model's negative score to `0.0`. Verified
empirically at T5 review — an absent rubric on a deterministic-fail candidate
yields `(llm_score=0.0, accept=False)`, byte-identical to a real model
returning a non-positive score on a deterministic-pass candidate. Therefore
any Phase 4 marker, log line, or report field describing what the rubric did
**must** branch on whether `llm_call` was `None` **at the call site**, and must
**never** infer rubric state from `v.llm_score`. Do **not** add a
`rubric_skipped` field to `TripleVerdict` from a downstream task — that is a
signature change to a T5-approved public dataclass, and belongs in the v2
backlog. `run.py` does this correctly:

```python
llm_call = None
v = judge(candidate, baseline, report, llm_call=llm_call, spot_input=None if args.spot_check == 0 else {"verdict": True})
rubric = "rubric-skipped" if llm_call is None else f"llm={v.llm_score:.2f}"
```

**Part 2 — `baseline: Path` was reserved in v1; v2 consumes it.**
In v1, `judge()` accepted `baseline` positionally and **never read it**: the
deterministic trace inspected `candidate` only, and the rubric prompt was
exactly `f"score {candidate}"` (verified at T5 review by capturing the prompt
string handed to an injected `llm_call`). Intentional v1 scope, not a defect.

**v2-T2 closed this.** The rubric prompt now carries both paths
(`f"score {candidate} (baseline={baseline})"`), so the comparison is built by
`judge()` rather than left to the caller's closure. Two limits remain and are
load-bearing:

- Closure is still at the **identifier** level — the prompt carries *paths*,
  not bodies. `Callable[[str], float]` declares no filesystem capability, so
  a real `llm_call` that needs the baseline's *content* must open the path
  itself.
- `run.py` hard-wires `llm_call = None`, so the rubric branch is currently
  **unreachable in production**. RULING-1 therefore still applies to every
  real run: the rubric is skipped, not failed.

Callers must still pass `baseline` through unchanged; the shipped pipeline
wires `baseline = candidate` as a placeholder (Phase 5 may separately re-pin
the SHA via the race check — see § 6).

**Part 3 — `report: AuditReport` is type-only.**
`judge()` does not branch on `report.root_cause`; `report` is consumed only by
`isinstance(report, AuditReport)`. Do not add a redundant `report`-dependent
classifier in v1: RULING-6 fixes the `audit()` precedence on disk, and a
second classifier would re-derive the same order with no test backing.

### Injecting a real LLM call

```python
from pathlib import Path
from scripts.audit import audit
from scripts.judge_triple import judge

report = audit(Path("some-skill"))
candidate = Path("some-skill/SKILL.md")
baseline = Path("baseline/SKILL.md")   # reserved; judge() never reads it

# RULING-8: the prompt is exactly f"score {candidate}". Build any
# candidate-vs-baseline comparison here by closing over `baseline`.
v = judge(candidate, baseline, report, llm_call=lambda prompt: 0.82)
print(v.deterministic_pass, v.llm_score, v.spot_accepted, v.accept)
```

`TripleVerdict` exposes **only** the four fields listed above — there is no
`rubric_pass` field, precisely because of RULING-8 Part 1.

## 6. Managed-install safety and the file-state model

**NEVER write an installed `SKILL.md`.** In v1 this was an operator discipline,
not a code invariant. From v2 it is enforced, and from v0.3 the *detection* no
longer depends on gbrain.

### What v1 and v2 did

v1 read nothing: `_materialize()` wrote exactly one artifact, `audit-report.md`.
v2 (v2-T4) added `scripts/_lib/bundle.py::is_bundled(skill_dir)`, which read
**`~/.gbrain/install.json`** — gbrain's marketplace registry — and returned
`True` iff the resolved `skill_dir` appeared among the recorded paths.

That answer was *correct* about the property we cared about ("is this install
owned by a host?") but it was **scoped to gbrain's world**. On any host
without gbrain the file does not exist, the check fails open, and the guard is
inert. The v2 docs recorded this as a known limitation: the check "will **not**
fire here, even when `--skill` points straight at a marketplace install".

### What v0.3 does

**`scripts/_lib/bundle.py::is_managed(skill_dir)`.** The question is answered
from the filesystem, with two independent signals:

1. **The marker.** A `.skill-forge-managed` file inside the skill dir. The
   explicit opt-in for any host.
2. **The host skill roots.** The resolved skill dir lives under
   `~/.minimax/skills`, `~/.claude/skills`, `~/.claude/plugins/marketplaces`,
   `~/.codex/skills`, or anything named in `SKILL_FORGE_HOST_SKILL_ROOTS`
   (os.pathsep-separated).

Two properties callers rely on:

- **Never raises.** Guarded against `(OSError, ValueError, RuntimeError)`
  including the `Path.resolve()` symlink-loop class on Windows. Callers need
  no `try/except`.
- **Fails open, by design.** An install that matches neither signal is treated
  as a local working copy. The marker and the root list are heuristics; the
  *destructive* half of the safety story does not depend on them, because
  Phase 5 never overwrites `SKILL.md` on any path.

`is_managed()` is consulted in two places:

| Site | Effect when managed |
|---|---|
| `router.py::route()` | Returns `diagnose-only`, `exit_code=0`, `degraded=True`, `reason="managed-install-safety"`. Nothing is rewritten in place. |
| `run.py::main()` / `_materialize()` | Selects the `proposed.md` artifact instead of `best.md`, and arms the race check (below). |

**Read the `reason` field, not the message.** `RouteResult.stdout` is
diagnostic prose written for a human reading logs; `RouteResult.reason` is the
machine-readable discriminator. Branch on `reason == "managed-install-safety"`.

**`scripts/_lib/baseline_log.py` + the SHA race check (v2-T5).**
`<skill_dir>/.skill-forge-baseline.json` records `{"sha": <8-hex>, "ts": …}`
for the `SKILL.md` as it stood at the end of the last **successful** run. It
is written atomically (temp file in the same dir + `os.replace`); the
`.skill-forge-baseline.<rand>.tmp` intermediate is gitignored. `read_baseline`
/ `write_baseline` / `race` never raise — an unreadable baseline is treated as
"no prior run".

On accept, Phase 5 compares the recorded SHA against the current one
(`race(skill_dir, current_sha)`):

| Drifted? | Managed? | Behaviour |
|---|---|---|
| yes | yes | `[FATAL]` on stderr, `return 3` (`EEXIT_RACE`), **nothing written** — no `proposed.md`, no `audit-report.md`. |
| yes | no | `[WARN]` on stderr, run **proceeds**: `best.md` captures the new state. |
| no | either | normal materialize. |
| no baseline on record | either | treated as first run — no drift. |

Exit `3` is deliberately distinct from the refuse exit `2` so CI can tell a
race refusal from a quality refusal. The baseline is re-pinned **only** on
accept: a refuse must not pin a SHA, or it would lock the skill out of future
improvement.

### The file-state model

| Artifact | Written when | Managed install? |
|---|---|---|
| `audit-report.md` | every run | yes — same content either way |
| `best.md` | accept, **local copy** only | no |
| `proposed.md` | accept, **managed install** only | yes |
| `.skill-forge-baseline.json` | accept only | yes |

The **target skill's own** `SKILL.md` is **never overwritten** by any path. That
is the safety-critical invariant; `best.md` / `proposed.md` are reviewable
artifacts that the user merges by hand.

### What "the caller's working copy" means

`proposed.md` and `audit-report.md` are written **into `skill_dir`**, and for
a managed install `skill_dir` **is** the install. They are *not* redirected to
a scratch directory. The intended workflow is that the caller copies the
installed skill to a working dir and points `--skill` at the copy:

```bash
cp -r ~/.minimax/skills/<name> C:/Temp/work/<name>
skill-forge --skill C:/Temp/work/<name> --scope improve
```

`is_managed()` is a **safety net for the case where the caller forgot to
copy** — it catches the mistake, but it cannot undo artifacts already written
before the check. Copy first; treat the guard as the second line of defence.

### How this fixes the v2 inertness

v2's guard could not fire on this host because `~/.gbrain/install.json` did not
exist. v0.3's guard fires on **filesystem evidence that is actually present**:
a skill under `~/.minimax/skills` or `~/.claude/skills` is detected as managed
on every host, with no registry file and no brain involved. The
`SKILL_FORGE_HOST_SKILL_ROOTS` environment variable covers a host this
package has never heard of, without a code change.

### Body-parsing invariant (v2)

**The body always comes from `body_of()`, which reuses the `load()` fence
rule.** Two consumers — `audit()`'s body-length branch and
`judge_triple._deterministic_trace()`'s `TODO`/`TBD` scan — read the same
`body_of(path)` helper instead of each slicing the raw text.

Why this matters: the old ad-hoc parser was `text.split("---", 2)[-1]`, which
splits on the **first `---` anywhere in the file**, including one embedded
mid-line inside a frontmatter block scalar. RULING-3 defines the closer as the
first `---` **alone on its own line** after line 1. The two disagreed, and the
disagreement was invisible until a skill happened to contain a `---`-like
line inside its `description`. Centralising on one helper means `audit()` and
`_deterministic_trace()` cannot drift apart again — it removes the
possibility rather than adding a test that would catch the next divergence.

### v2 backlog — what v1 parked, and what v2 closed

Every item v1 parked here is now landed. For the record:

| v1 backlog item | Closed by |
|---|---|
| Promote `baseline` from reserved to consumed (+ regression test on the prompt) | v2-T2 |
| Type-guard `description` in `_deterministic_trace` (a YAML-list `description` raised `AttributeError` instead of refusing — a gate should never raise) | v2-T2 |
| Have `frontmatter.load()` return `(fm, body)` or export a `body_of(path)` so `audit()` and `_deterministic_trace` cannot drift | v2-T1 — see the invariant above |
| Replace bare `"python"` with `sys.executable` in `router.py` and pass `--path str(skill_dir.resolve())` | v2-T3 |
| Enforce managed-install detection | v2-T4 via `~/.gbrain/install.json` → v0.3 via marker + host roots — see § 6 |
| Resolve the dead `"env"` bucket | v2-T6 (RULING-10, Option A) |
| Produce `best.md` | v2-T5 |

### Still open (not v2)

- Wire a real `llm_call`. Until `run.py` stops hard-wiring `None`, the rubric
  branch is unreachable and every run is `rubric-skipped` (RULING-1).
- A held-out split (`--held-out N`, refusing `N < 5`) to measure improvement
  against data the judges have not seen. **Landed in v2-T8** — see
  `foundry-overview.md` § 2. What remains open is *using* the split (scoring
  held-out rows separately in the verify phase); the flag itself only sizes
  the Phase 2 benchmark.
- A complementary bundled-detection signal, so the guard is not dependent on
  `~/.gbrain/install.json` existing.
- The contract scan is still a substring heuristic, not an import resolver.

## 9. v2 changelog

v2 was eight tasks (T1 parser → T2 judge → T3 router → T4 bundle → T5 race →
T6 env → T7 docs → T8 held-out) landing on the v1 HEAD, all on `main`. **All
eight have landed** (T1–T7 landed in v2-T7; T8 in v2-T8, which also closed the
v2-T7 reviewer's M-1 by recording T8 here). What changed, and the rulings that
pin it:

| Task | Change | Ruling |
|---|---|---|
| v2-T1 | `body_of()` helper; `audit()` and `_deterministic_trace()` share one fence rule | RULING-3 extended |
| v2-T2 | `baseline` promoted reserved → consumed (prompt carries both paths); `description` type-guard in the deterministic trace so a YAML-list value refuses instead of raising | RULING-8 part 2 |
| v2-T3 | Router uses `sys.executable`; shim takes the skill dir via `SKILL_DIR` env or `argv[0]`; `--path` is the resolved dir | RULING-9 v2 |
| v2-T4 | `is_bundled()` + the `bundled-skill-safety` refuse in `route()` | Default Decision #2 (fail-open) |
| v0.3 | `is_managed()` + the `managed-install-safety` refuse; no gbrain, no subprocess | § 4, § 6 |
| v2-T5 | `.skill-forge-baseline.json` SHA race check; `best.md` (local) / `proposed.md` (managed); exit `3` on a managed race | Default Decisions #3, #6 |
| v2-T6 | The dead `env` `RootCause` member and its `TEMPLATES` bucket dropped | RULING-10 |
| v2-T7 | This file, `README.md`, `SKILL.md`, and the v1 plan-doc typo; env-merge order flip + 5 regression tests | RULING-9 v2 corollary, RULING-6 corollary |
| v2-T8 | `--held-out N` flag threaded into Phase 2's `n_tasks`; refuses with exit `2` before any phase runs when `N < 5`. Default `15` unchanged | Default Decision #3 (race stays `3`) |

**Rulings added in v2** (full text in the v2 ledger, linked at the top of this
file):

- **RULING-6 corollary** — an `audit()` fixture targeting the `contract` or
  `prompt` branch must start `description` with `Use when …`, because
  `routing` fires first. (See § 3.)
- **RULING-9 v2 corollary** — the env-merge order in `router.py` is
  `{**os.environ, "SKILL_DIR": …}`: the router's value outranks an ambient
  one, and `**os.environ` must stay load-bearing. (See § 4.)
- **RULING-10** — `env` is dropped from the `RootCause` contract. (See § 3.)

Two candidate rulings (the "briefs are reviewed for consistency" rule and the
`body_of` API rule) were deliberately **not** numbered: the first is a
process rule with no behavioural invariant, the second is enforced by the
code's shape and documented above as an invariant instead. Numbering them
would have created a second home for decisions that already have one — the
double-maintenance drift the ledger exists to prevent.

---

## Pointer back

For install, CLI flags, Phase 5 output, and the failure-mode catalog, see
`foundry-overview.md`.