# Local deployment backup

This document is the source-of-truth record of how `skill-forge` is deployed on the local machine so that **cc-haha** (and any other Claude variant that scans `~/.claude/skills/`) can call it. If the junction or the installed package ever drifts, this file is what you re-apply from.

Last updated: **2026-12-30** (v0.3 — gbrain dependency removed; junction target corrected).

> **v0.3 (2026-12-30).** Phase 3 no longer forwards to `gbrain skillopt`. The
> pipeline runs no subprocess at all: the caller rewrites the SKILL.md and
> skill-forge judges the rewrite against the pre-run snapshot. There is no
> external brain, no brain config, and no `~/.gbrain` dependency. The
> gbrain-specific CLI flags (`--split`, `--max-usd`, `--gbrain-home`,
> `--skills-dir`) were removed.

---

## 0. Two-junction layout (v0.2.0)

`skill-forge` v2 lives in **two** parallel locations on disk, both pointing at the same v2 source:

| Path | What it is | Why |
|---|---|---|
| `C:\Users\Duanyi\.claude\skills\skill-forge\` (junction → `F:\soft\00selfmade\skill-forge\`) | User-scope skill — shown in cc-haha settings panel as a "技能" card | Discovered by filesystem enumeration of `~/.claude/skills/` |
| *(removed in v0.3)* | Marketplace-link skill under the `gbrain` plugin | No longer needed — the skill no longer depends on the gbrain plugin |

**Why the user-scope junction is enough (v0.3)**: the marketplace-link junction existed only so the skill could be invoked as `gbrain:skill-forge` under the gbrain plugin. With the gbrain dependency gone, the user-scope junction at `~/.claude/skills/skill-forge` is the single deployment surface.

The junction points at `F:\soft\00selfmade\skill-forge\`, the single source of truth. **Note:** the target was `F:\soft\00selfmade\skill-optimizer\skill-forge\` until the repo was moved on 2026-12-30; the junction was re-pointed in the same pass.

---

## 0b. MiniMax Code deployment (verified 2026-10-16)

MiniMax Code (the `minimax` runtime, `activeDataDir = E:\Users\Duanyi\.minimax\.minimax`) also
discovers `skill-forge`, through **no extra junction**: it scans the Claude compat surface
`~/.claude/skills/` in addition to its native `skills/` directory. The existing junction from §0
therefore already satisfies MiniMax Code.

A skill living under the native `~/.minimax/skills/` directory is treated as a **managed
install** by skill-forge (see `is_managed()` in `scripts/_lib/bundle.py`): such skills get
`proposed.md` instead of `best.md`, and their `SKILL.md` is never touched.

**Verified state (2026-10-16, this machine):**

| Check | Result |
|---|---|
| `skill` tool load by name `skill-forge` | succeeds; reports `Location: files:///F:/soft/00selfmade/skill-optimizer/skill-forge/SKILL.md` (junction resolved to the F: source) |
| Catalog listing | `skill-forge` present in the skill catalog, auto-trigger + explicit `/skill-forge` both available |
| Junction target | `C:\Users\Duanyi\.claude\skills\skill-forge` → `F:\soft\00selfmade\skill-forge` (Junction / ReparsePoint) |
| Interpreter | `C:\Python314\python.exe` 3.14.6, `pyyaml` 6.0.2 |
| External tools | **none required** — the pipeline runs no subprocess (v0.3) |
| `python -m pytest -q` | **199 passed** in 2.7s (2026-12-30, after the v0.3 pass) |
| `python -m scripts.run --skill . --scope audit-only` | rc=0, all 6 phase markers printed, `audit-report.md` + `best.md` written |

**Deliberately NOT done: a second copy under `.minimax/.minimax\skills\skill-forge`.**
The native skills directory already holds 40 skills and shares no names with `.claude/skills/`,
so a duplicate `skill-forge` entry there would introduce a name collision and ambiguous
resolution for zero functional gain — the Claude compat junction already resolves to the same
F: source. If you ever want the Claude compat surface removed, add the junction then:

```powershell
New-Item -ItemType Junction `
    -Path 'E:\Users\Duanyi\.minimax\skills\skill-forge' `
    -Target 'F:\soft\00selfmade\skill-forge'
```

…and delete the `.claude` junction in the same step, never both.

### Known runtime condition — RESOLVED by the v0.3 rewrite

**The old symptom (2026-10-24 → 2026-12-30).** Phase 3 forwarded to
`gbrain skillopt <dir> --dry-run --bootstrap-reviewed`. That made an external
brain a hard dependency of a skill-forging skill, and it failed on this host in
two different ways:

1. **The binary was a stale shim.** `E:\Users\Duanyi\.claude\Cache\.bun\bin\gbrain.exe`
   existed on PATH, but the npm package behind it had been removed, so every
   invocation died with:

```
error: Module not found "E:\Users\Duanyi\.claude\Cache\.bun\install\global\node_modules\gbrain\src\cli.ts"
```

   `shutil.which("gbrain")` returned a path, so the router took the gbrain
   branch and the run failed *inside* the forward phase.

2. **The child touched the user's real `~/.gbrain`.** While a `gbrain serve`
   held the PGLite datastore, gbrain exited 1 with:

```
Error [pglite_busy]: GBrain's local database is already open through `gbrain serve`
(MCP, PID <n>). Use the live serve's IPC/MCP tools or stop it before opening this PGLite datastore.
```

**The v0.3 fix.** The forward phase is gone. `scripts/router.py::route()` is a
pure decision function: it picks a lane (`rewrite` or `diagnose-only`) from the
scope and from whether the install is managed, and it never runs a subprocess.
The caller rewrites the SKILL.md (or passes `--candidate <file>`); skill-forge
judges the rewrite against the pre-run snapshot and materializes the result.

```
[phase 3] rewrite: lane=rewrite degraded=False reason=—
[phase 4] verify: det=True rubric-skipped spot=None accept=True
[phase 5] materialize: wrote best.md
```

Consequences worth knowing:

- No external tool, no brain config, no `~/.gbrain` read or write.
- `--split`, `--max-usd`, `--gbrain-home` and `--skills-dir` were **removed**;
  passing one now fails loudly instead of being silently ignored.
- `--candidate <file>` is the new lever: the file the gate judges.
- The managed-install check no longer reads `~/.gbrain/install.json`; it uses a
  `.skill-forge-managed` marker or a known host skill root.

---

## 1. Deployment target

| Field | Value |
|---|---|
| **Discoverable path** | `C:\Users\Duanyi\.claude\skills\skill-forge\` |
| **Junction target** | `F:\soft\00selfmade\skill-forge\` |
| **Junction type** | Windows directory junction (`ReparsePoint`, no admin needed) |
| **Editable install** | `pip install -e .` already run; package `skill-forge-0.1.0` registered |
| **Entry point** | `skill-forge = "scripts.run:main"` (declared in `pyproject.toml`) |
| **Python** | `C:\Python314\python.exe` (3.14); `pyyaml` + `pytest` pulled by `pip install -e .` |
| **Managed installs (never overwritten)** | any skill under `~/.minimax/skills`, `~/.claude/skills`, a plugin marketplace, or carrying a `.skill-forge-managed` marker — these get `proposed.md`, never `best.md` |

## 2. How the deployment was made

```powershell
# 1. User-scope junction (settings panel):
New-Item -ItemType Junction `
    -Path 'C:\Users\Duanyi\.claude\skills\skill-forge' `
    -Target 'F:\soft\00selfmade\skill-optimizer\skill-forge'

# 2. Install the package + dependencies:
cd F:\soft\00selfmade\skill-forge
C:\Python314\python.exe -m pip install -e .
# → installs skill-forge-0.1.0, pyyaml>=6.0, pytest>=8.0

# 3. Smoke test:
C:\Python314\python.exe -m scripts.run --skill . --scope audit-only
# → all 6 phases print, rc=0
C:\Python314\python.exe -m pytest -q
# → 199 passed (2026-12-30, after the v0.3 pass)
```

After step 1, the junction is transparent to skill discovery. The local repo at `F:\soft\00selfmade\skill-forge\` remains the single source of truth; edits there are immediately visible at `C:\Users\Duanyi\.claude\skills\skill-forge\`.

## 3. Re-deployment (idempotent)

If the junction is gone or the `pip install -e .` was wiped, run steps 1–2 above. Both are idempotent: `New-Item` errors on a pre-existing junction (so delete first if re-running), and `pip install -e .` re-resolves any drifted egg-info.

## 4. Why this exists (vs. the v0 marketplace install)

The v0 skill under the gbrain marketplace (`~/.claude/plugins/marketplaces/gbrain/plugin/skills/skill-optimizer/`) is a 208-line prompt-only recipe — it tells the LLM what to do but ships no code. The current skill at `~/.claude/skills/skill-forge/` is a real Python package: 6-phase CLI, deterministic + LLM-rubric judge, managed-install safety, SHA-baseline race check, exit codes 0/2/3, and 199 tests. Both can coexist; the host picks the one whose frontmatter description matches the user intent.

The marketplace v0 is intentionally not replaced. It serves workflows that want a pure-prompt recipe (no Python needed). The user-scope v2 serves workflows that want an executable, gated, auditable pipeline.

## 5. Verification (run after any re-deploy)

```bash
# Junction exists and points to the right target
powershell -NoProfile -Command "(Get-Item 'C:\Users\Duanyi\.claude\skills\skill-forge').Attributes"
# expect: Directory, ReparsePoint

# SKILL.md is accessible through the junction
ls C:\Users\Duanyi\.claude\skills\skill-forge\SKILL.md
# expect: a non-empty file

# Package is importable
python -c "import scripts._lib.frontmatter; print('ok')"
# expect: ok

# Full test suite
cd C:\Users\Duanyi\.claude\skills\skill-forge && python -m pytest -q
# expect: 233 passed

# End-to-end smoke
cd C:\Users\Duanyi\.claude\skills\skill-forge && python -m scripts.run --skill . --scope audit-only
# expect: 6 phase markers, rc=0

# No external tool is invoked (v0.3): the run must work with gbrain absent,
# broken, or uninstalled.
```

## 6. SKILL.md snapshot (as deployed)

The full content of `skill-forge/SKILL.md` is preserved here so that if the local
junction breaks, the deployed text is still recoverable from the repo. The
authoritative live version is at the junction; this snapshot is a freeze.

```markdown
---
name: skill-forge
version: 0.3.3
description: >-
  Use when an Agent Skill underperforms, fails to trigger, or needs a
  benchmark, an improvement, or a clean retirement.
triggers:
  - "improve this skill"
  - "skill won't trigger"
  - "audit skill quality"
mutating: true
when_to_use: >-
  One named skill, one symptom, one rewrite to judge.
---

# skill-forge

**Violating the letter of these rules is violating the spirit of these rules.**

## What this is

A meta-skill that turns "this skill could be better" into a measured,
verifiable improvement — or an honest decision to retire it. **You** are the
optimizer: this skill supplies the diagnosis, the benchmark, the before/after
baseline, and the gate that decides whether the rewrite is worth shipping.

## When to use

- One identified skill underperforms, misses triggers, or needs a benchmark.
- A rewrite must be measured against a frozen BEFORE state, not against taste.
- A skill has outlived its purpose and the honest answer is retirement.

## When NOT to use

- You have not identified a specific failing skill and an observable symptom.
- "Improve" means you want to change taste or style, not quality.
- The skill already passes a deterministic trace + LLM rubric + spot check.

## Run it

```bash
python -m scripts.run --skill <target-dir> --scope improve --candidate <rewritten.md> --rubric-transport host
```

`--candidate` is how your rewrite reaches the gate: write the rewritten
SKILL.md to a separate file and pass it. Without it the gate judges the
target's own file, so the diff is empty and nothing you changed is measured.

`--rubric-transport host` makes the LLM rubric reuse the invoking app's
configured model (MiniMax Code `config.yaml` `defaultModel`, or pass an
explicit `--rubric-model <ref>`). Without a judge channel the rubric is
skipped and the gate says so — accepted on structure only.

Tools: `bash` runs the pipeline; `read`/`grep`/`glob` inspect the target;
`write`/`edit` produce the rewritten candidate. `SKILL.md` is never written
by the tool — it produces `best.md` or `proposed.md` for a human to merge.

## Core Process

| Phase | Verb | What happens |
|---|---|---|
| 0 | audit | Static scan of the target → root cause: prompt / routing / contract / missing / other; prints the measured index/load token cost and the principle violations found |
| 1 | scope | You pick: create / improve / audit-only / retire |
| 2 | bootstrap | Builds the hero-query benchmark from `references/hero-queries.md` (positive / negative / neighbor-confusion queries with expected routing; falls back to root-cause templates). Refuses `--held-out N < 5`; rows are rendered into the Phase 4 rubric prompt |
| 3 | rewrite | **You** rewrite the SKILL.md into a separate file and pass `--candidate <file>`; the pre-run snapshot is the baseline the gate measures against |
| 4 | verify | Deterministic trace + core principles + LLM rubric (scores routing against the hero-query benchmark) + spot check against a REAL baseline; absent rubric ≠ failure but is reported as unverified; any violation refuses |
| 5 | materialize | `audit-report.md` (always: `## Findings`, `## Cost`, `## Change`) + `best.md` (local accept) or `proposed.md` (managed install); the target `SKILL.md` is never overwritten |

**Authoring** is a separate lane: `--scope create --spec <file.json>` generates a
new skill that is already inside the token budget, with its read-conditions table
and gotchas in place — the rubric applied at generation time, not reported afterwards.

## Common Rationalizations

| Rationalization | Reality |
|---|---|
| "Audit passed, must be ready to optimize" | Audit names root cause; the rewrite still needs benchmark + judges. |
| "Rule judges are cheap, skip the LLM rubric" | Model can game rule judges by emitting the literal keywords. |
| "Triple judge is overkill, two is enough" | Three judges cover three failure modes: shape (deterministic), intent (rubric), acceptance (spot). Drop one, lose one. |
| "Skip Phase 5 to ship faster" | Materialize is what makes the run auditable. No materialize, no run. |
| "Phase 3 needs an optimizer tool" | You are the optimizer. The tool would only be a second opinion on your rewrite. |
| "Rubric skipped is fine, accept=True shipped it" | Skipped rubric means quality was NOT independently verified. Run with `--rubric-transport host`. |

## Red Flags

- The rewrite was written INTO the target's `SKILL.md` before the run: the baseline is then the rewrite, the diff is empty, and the run measures nothing. Write a separate file and pass `--candidate`.
- `violations=0` but the report's `## Findings` lists candidate warnings — the candidate is not clean yet.
- `rubric-skipped` together with `accept=True` — accepted on structure and core principles only; quality was not independently verified.
- Deterministic trace 100% pass, LLM rubric 0% pass.
- best.md older than SKILL.md at end of Phase 5.

## Read these files when

| File | Read it when |
|---|---|
| `docs/SKILL_REFERENCE.md` | a run fails, or you need the exact stdout / artifact / exit-code contract |
| `docs/PRINCIPLES.md` | you are changing a skill's frontmatter or body structure |
| `docs/foundry-overview.md` | you need the design rationale behind a phase before changing it |

## Verification

- [ ] Each phase prints its verb on stdout, Phase 0 through Phase 5
- [ ] Phase 2 benchmark rows carry `kind` / `expected` / `query` when `references/hero-queries.md` exists
- [ ] Phase 4 prints `violations=0`, and the report's `## Findings` has no `[gate]` line
- [ ] Phase 4 names the judge model (`llm=…@<model_ref>`) or says `rubric-skipped`
- [ ] `audit-report.md` shows a `## Cost` section — index ≤ ~100 tok, load ≤ ~5,000 tok
- [ ] `audit-report.md` shows a `## Change` diff when the rewrite changed the skill
- [ ] Managed-install runs emit `proposed.md`, not `best.md`
- [ ] The candidate's frontmatter passes `validate_skill_frontmatter()` with no warnings
```

(Snapshot regenerated from the live `SKILL.md` (v0.3.3) on 2026-12-30. If `SKILL.md` in the repo changes, regenerate this snapshot by running `cat SKILL.md` from the repo root and pasting the body into § 6 above.)

## 7. Git state at deployment time

| Field | Value |
|---|---|
| Local HEAD | `24a92c0` |
| `origin/main` | `24a92c0` (matches local) |
| Tag | `v0.2.0-rc1` (annotated, peels to `d765930`, the pre-SKILL.md-revision commit) |
| Total commits since v1 final `5a7c2dd` | 17 (12 v2 + 4 post-v2 hardening + 1 SKILL.md update) |
| Test count | 147 (was 58 at the v0.2.0 snapshot, 98 before the P0-1/P0-2 pass) |
| Word count of SKILL.md | 797 (within the ≤ 1000 gate; was 903 before the Pascal trim) |

## 8. What NOT to do

- **Do not** copy this `skill-forge/` directory anywhere else. The junction is the deployment; the repo is the source. If you need a separate copy, clone the GitHub repo, not the local path.
- **Do not** edit files inside `C:\Users\Duanyi\.claude\plugins\marketplaces\gbrain\plugin\skills\skill-optimizer\`. That is the v0 marketplace install and is read-only by v2 design.
- **Do not** `pip install` the package into a system location with `--break-system-packages` or similar. Use the same Python that `python -m scripts.run` already uses; the egg-info is at `skill-forge/skill_forge.egg-info/`, gitignored.
- **Do not** add secrets to the repo. `.skill-forge-baseline.json` is the only file the skill writes at runtime; it contains only SHA + ISO timestamp, no secrets.
