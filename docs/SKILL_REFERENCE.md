# SKILL.md reference

Heavy reference material that complements `SKILL.md`. Per the progressive disclosure principle (PRINCIPLES.md § 3), `SKILL.md` body should stay lean (~150 lines, loadable in a single screen); anything that isn't on the hot path of an invocation lives here.

**When to read this file**: troubleshooting a specific failure, writing a new skill that should follow the same shape, or auditing a target skill that uses a similar pattern. Not on every skill invocation.

---

## Output Format

A successful `skill-forge` run produces a 6-phase transcript on stdout followed by two files on disk:

**On stdout (one line per phase):**

```
[phase 0] audit: root_cause=<routing|contract|prompt|missing|other> scope=<create|improve|audit-only|retire>
[phase 1] scope: user chose <scope>
[phase 2] bootstrap: benchmark=<path-to-jsonl>
[phase 3] rewrite: lane=<rewrite|diagnose-only> degraded=<True|False> reason=<...|—>
[phase 4] verify: det=<True|False> rubric=<rubric-skipped|llm=N.NN@model> spot=<None|True|False> violations=<N> accept=<True|False>
[phase 5] materialize: wrote <audit-report.md|best.md|proposed.md>
```

The `model` in `llm=N.NN@model` is the resolved judge model ref (for example
`custom_provider:provider-c8c31f/DeepSeek-Flash` from the host config, or the
explicit `--rubric-model` ref).

**On disk (in `--skill <dir>`):**

| File | When | Content |
|---|---|---|
| `audit-report.md` | always | `root_cause: ...`, `verdict: accept\|refuse` |
| `best.md` | accept + local copy | the candidate `SKILL.md` content, verbatim |
| `proposed.md` | accept + managed install | the candidate `SKILL.md` content, written next to the installed `SKILL.md` (which is untouched) |
| `skillopt-benchmark.jsonl` | always | hero-query benchmark rows built from `references/hero-queries.md` (fallback: root-cause template rows) + `# HERO_QUERY_EVAL_SET` sentinel. Rows carry `kind` (`positive`/`negative`/`neighbor`), `expected` (`match`/`no-match`), `query`, `why`, `task`, `judge`; rendered into the Phase 4 rubric prompt (max 20 rows) |
| `.skill-forge-baseline.json` | accept | the SHA of the TARGET's `SKILL.md` at the time of the run, plus ISO timestamp |

**Exit codes:** `0` accept · `2` refuse · `3` race (a managed install's `SKILL.md` SHA drifted between audit and materialize). Distinct codes for distinct failure modes so CI can route them differently.

---

## Anti-Patterns

- **Skip Phase 5 to ship faster.** No materialize, no run. Materialize is what makes the run auditable.
- **Run against a managed install directly.** The `is_managed()` guard is defence-in-depth, not a lock. Always `cp -r <installed> <scratch>` first.
- **Skip the MECE check against other skills.** This is a `skill-creator` concern, but `skill-forge` will fail loudly if a target skill has empty `triggers:` — that's the closest the audit comes to MECE.
- **Use `description: y` or any other 1-word description.** The skill resolver cannot match 1-word descriptions. Use a block scalar with a clear "Use when …" + concrete triggers (see PRINCIPLES.md § 1.1).
- **Skip the verification checklist.** Each item on the checklist is a contract with the user; skipping it loses the audit trail.
- **Add a `--dry-run` default.** skill-forge has no `--dry-run`. The output of every phase is already a report; running it produces an `audit-report.md` you can read instead of looking at the stdout transcript.
- **Read `verdict.llm_score` to decide accept/refuse.** Always branch on `llm_call is None` at the call site, never on the score (RULING-8 part 1).
- **Assume `--spot-check` means the spot check passed.** It does not: `--spot-check` only DECLARES that a human looked. The verdict must be supplied as `--spot-verdict accept|reject`; without it the spot judge is SKIPPED, never assumed to be an accept.
- **Treat `accept=True` as proof of quality.** With no judge channel configured the rubric is skipped, and the gate accepted on the deterministic trace plus the core principles only. The Phase 4 marker says `rubric-skipped` for exactly this case.
- **Write the candidate to `SKILL.md` directly.** skill-forge writes to `best.md` (local copy) or `proposed.md` (managed install) and pins a SHA baseline. The user diffs and merges by hand. Direct `SKILL.md` overwrites lose the audit trail and silently clobber manual edits.
- **Invent a `RootCause` value the code can't produce.** RULING-10 dropped the dead `"env"` member; adding a new one is a contract violation by construction. The audit's `Literal` is the source of truth.

---

## When it fails

- **`rc == 2` (refuse)** — the deterministic trace caught a structural problem (e.g. `TODO` in body, missing frontmatter keys), or a CORE PRINCIPLE violation (no routing-trigger description, description over 50 words, no Gotchas section, unresolved placeholder), or `--held-out N<5` was passed. `audit-report.md` is written with `verdict: refuse`; the baseline is NOT updated; no candidate is written. The report's `## Findings` section lists the reason: `[target]` lines are the audit's evidence, `[candidate]` lines are the candidate's frontmatter/body warnings, `[gate]` lines are the core principle violations that blocked acceptance.
- **`rc == 3` (race)** — the SHA-baseline check detected a drift between audit and materialize on a managed install. This is **not a code bug**; it means the user edited the installed `SKILL.md` between runs. Re-copy the skill to a scratch dir, re-run. The local-copy path is more forgiving: it `[WARN]`-and-proceeds.
- **Phase 3 reports `degraded=True`** — the scope is `audit-only` / `retire`, or the skill is a host-managed install. The pipeline still completes and the audit report is written; nothing is rewritten in place. To iterate on a managed install, copy it to a scratch dir first.
- **`FrontmatterError` from `audit()`** — the `SKILL.md` has no `---` closer, or the YAML is malformed, or the parsed YAML is not a dict. Open the file and check the fence rule (RULING-3: first `---` after line 1 is the closer; later `---` lines are body content).
- **The skill was not recognised as managed** — `is_managed()` is a heuristic: a `.skill-forge-managed` marker, or a known host skill root. An install outside every known root is treated as a local copy. The audit completes and the materialize writes `best.md`; the installed `SKILL.md` is still never overwritten — only `best.md` / `proposed.md` are written.
- **Frontmatter validation warnings in `audit-report.md` evidence** — `validate_skill_frontmatter()` runs as part of Phase 0 (PRINCIPLES.md § 1), and `validate_skill_body()` (PRINCIPLES.md § 2) runs with it: the gotchas-section rule and the long-body rule are checked against the real file. Warnings about missing `triggers:`, `mutating:`, `when_to_use:`, or `version:` are non-fatal but indicate the target skill violates the frontmatter principles. They are now printed in the report's `## Findings` section — before v0.3.2 they were collected and never shown.
- **`rubric-skipped` with `--rubric-transport host`** — the host `config.yaml` was not found, had no `defaultModel`, or the model/provider had no usable `baseURL`/`apiKey`. Override the config path with `--rubric-config <path>` or `SKILL_FORGE_JUDGE_CONFIG`.

---

## Tools Used

| Tool | How skill-forge uses it |
|---|---|
| `bash` | runs the 6-phase pipeline via `python -m scripts.run` |
| `read` | reads the target `SKILL.md` (and `docs/foundry.md` on-demand for the heavy reference) |
| `write` | writes `best.md` / `proposed.md` / `audit-report.md` (Phase 5 only; `SKILL.md` is never written) |
| `edit` | edits `~/.claude/skills/skill-forge/SKILL.md` for the local deployment (deployment-mode only) |
| `grep` | finds `does_not_exist` in `scripts/*.py` for the contract scan (Phase 0) |
| `glob` | enumerates `scripts/*.py` for the contract scan (Phase 0) |

The local deployment adds a `pip install -e .` step (run once) and a PowerShell junction from `~/.claude/skills/skill-forge/` to the package directory — see `docs/DEPLOYMENT.md` for the full recipe.

---

## Cross-references

- `docs/PRINCIPLES.md` — the 8 frontmatter principles + body principles this file references
- `docs/foundry.md` — heavy reference; ~670 lines, loaded only when troubleshooting
- `docs/DEPLOYMENT.md` — local Claude-skills deployment backup
- `docs/DEPLOYMENT.md` § 0 — the two-junction layout that makes `@skill-forge` callable from cc-haha
- `analysis-2026-10-14.md` — the v0 spec that started the project

---

## v3 specifics (post v0.3.1)

- **No external brain** — v0.2 forwarded Phase 3 to `gbrain skillopt`, which made an external CLI (and its brain database and config) a hard dependency of a skill-forging skill. v0.3 has no subprocess in the pipeline at all; the caller rewrites, skill-forge judges.
- **Exit codes** — `0` accept · `2` refuse · `3` race (a managed install's `SKILL.md` SHA drifted between audit and materialize). Note that `2` also covers usage errors (`--held-out < 5`, a missing `--skill` directory, a missing `--candidate` file, an invalid `--spec`) — the exit codes separate accept / refuse / race, not accept / usage-error / refuse.
- **Race check** — `.skill-forge-baseline.json` records the TARGET's `SKILL.md` SHA from the last successful run (v0.3.2 fixed it to hash the target, not the candidate — hashing the candidate made every `--candidate` run look like a drift). A drift on a managed install refuses with exit `3`; a local copy warns and proceeds. `SKILL.md` is untouched either way.
- **Managed-install safety** — `is_managed(skill_dir)` returns true when the skill carries a `.skill-forge-managed` marker, OR lives under a known host skill root (`~/.minimax/skills`, `~/.claude/skills`, `~/.claude/plugins/marketplaces`, `~/.codex/skills`, or anything named in `SKILL_FORGE_HOST_SKILL_ROOTS`), OR an ancestor directory is a known host data dir (`.minimax` / `.claude` / `.codex` / `.gemini` / `.cursor`). The third signal exists because a host data dir can live on a different drive from the user profile. Such installs get `proposed.md` only; the installed `SKILL.md` is never touched.
- **`--candidate <file>`** — the file the gate judges. Without it the target's own `SKILL.md` is the candidate and the before/after diff is empty by construction.
- **`--spot-verdict accept|reject`** — the human spot check's verdict. `--spot-check` alone declares that a human looked; it does NOT supply a verdict, and the spot judge is skipped (never assumed to be an accept).
- **`--held-out N`** — overrides the default 15-row benchmark; refuses with exit `2` when `N < 5`.
- **Host-configured LLM judge (v0.3.3)** — `--rubric-transport host` reuses the invoking app's configured model from MiniMax Code's `config.yaml` (`defaultModel`, `provider`, `custom_provider`; Anthropic-messages or OpenAI-completions endpoints). Config discovery: `SKILL_FORGE_JUDGE_CONFIG` → runtime data-dir env vars (`__MAVIS_PARENT_DATA_DIR`, `MINIMAX_DATA_DIR`, `MINIMAX_HOME`) → newest `config.yaml` among `~/.minimax`, `~/minimax`, and the same user path on other Windows drives. `--rubric-model auto|host` picks the configured `defaultModel` under the `auto` transport; `--rubric-config <path>` overrides the config file. With no `--rubric-model` and no host transport, the rubric stays skipped (RULING-1), so tests never hit the network. The API key is never printed; only the resolved model ref is echoed.
- **Hero-query benchmark (v0.3.3)** — Phase 2 parses `references/hero-queries.md` (tables: Positive / Negative / Neighbor-confusion) into JSONL tasks with `kind`, `expected` (`match`/`no-match`), `query`, `why`; targets without that file fall back to the legacy root-cause templates. `judge()` renders up to 20 benchmark rows into a `HERO QUERIES / BENCHMARK` block in the rubric prompt, and the rubric's routing criterion scores whether the candidate's description + triggers match positives and avoid negatives/neighbors.
- **Triple-judge details** — `description` must be a YAML block scalar (RULING-5); a YAML-list `description` refuses instead of raising; the rubric prompt carries both bodies so a judge without filesystem access can still compare; rubric-skipped is invisible in `verdict.llm_score` — branch on `llm_call is None` at the call site (RULING-8).
- **Skip optional deps gracefully** — without `pyyaml` the frontmatter loader raises; the rubric is skipped when no judge channel is configured.
- **Core principles gate (v0.3.2)** — besides the structural trace, a candidate is refused when it breaks a CORE rule of the rubric: no routing-trigger description (`Use when` / `Load when` — both are accepted, they are equivalents), a description over 50 words, no Gotchas / Common pitfalls section, or an unresolved `TODO` / `TBD`. Everything else the validator reports stays a warning.
