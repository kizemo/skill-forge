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
