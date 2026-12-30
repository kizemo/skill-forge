# skill-forge

> A six-phase meta-skill for auditing, creating, improving, and retiring other skills — built on the [Perplexity skill-writing principles](#-good-skill-standards) and dogfooding every one of them.

**Current version: 0.3.3** — no gbrain dependency · host-configured LLM judge (`--rubric-transport host`) · hero-query benchmark rendered into the rubric · managed-install safety from filesystem signals.

<div align="right">

[🇺🇸 English](#en) · [🇨🇳 中文](#zh)

</div>

---

<a id="en"></a>

## 🇺🇸 English

### ⚡ The 5-minute version

**What this is.** A CLI that **writes, audits, judges, and safely lands** Agent
Skills. The write lane generates a skill that is *already inside the token
budget*; the improve lane turns "this skill isn't working" into a measured,
verifiable change.

**The 8 standards a good skill meets** — the rubric skill-forge scores
against, and half of it is checked in code:

| # | Standard | In one line | Who checks it |
|---|---|---|---|
| 1 | Description is a routing trigger | `Use when…` / `Load when…`, ≤ 50 words, **no trigger list inside the description** | validator |
| 2 | A skill is a folder, not a file | Lean `SKILL.md` hub + `scripts/` `references/` `assets/` spokes, loaded on demand | validator |
| 3 | Gotchas are the highest-value content | ≥ 1 `## Gotchas` / `## Common Rationalizations` / `## Red Flags` section | validator |
| 4 | Pascal test, every sentence | "Without this instruction, would the agent fail?" If no → delete it | human |
| 5 | Token budget 100 / 5,000 / ∞ | **index** ~100 tok (every session, every user) · **load** ~5,000 tok (every trigger) · **files** unlimited | measured |
| 6 | Action at a distance | Changing one skill's description can break a neighbour's recall | process |
| 7 | Write evals first | 5-10 hero queries: positive + negative + neighbour-confusion | the author writes them |
| 8 | Dir name == frontmatter `name` | `my-skill/SKILL.md` must declare `name: my-skill` | validator |

**The 5 practices that keep it good** — the process, not the shape:

| # | Practice | In one line |
|---|---|---|
| P1 | Gotcha flywheel | agent failed → append a gotcha · wrong skill loaded → tighten the description |
| P2 | Eval-driven iteration | benchmark → optimize → judge → materialize; every run is a measurable delta |
| P3 | Safe-by-default landing | never overwrite `SKILL.md`; write `best.md` / `proposed.md` and let a human merge |
| P4 | Concurrent-edit safety | a SHA baseline catches "you edited it between audit and materialize" |
| P5 | Distinct exit codes | `0` accept · `2` refuse · `3` race — CI can branch on each |

**Which one do you actually want?**

| If you want… | Use |
|---|---|
| a prompt that tells an agent how to write a good skill | Anthropic's `skill-creator` |
| a tool that *makes* good skills, and proves what they cost | `skill-forge --scope create` |
| to know **why** a skill underperforms | `skill-forge --scope audit-only` |
| to iterate a skill with a real before/after | `skill-forge --scope improve` |
| a dashboard of eval results | Anthropic's `skill-creator` (it ships an HTML viewer) |

→ **Full detail:** [the standards, the practices, the scoring sheet, and how
skill-forge holds itself to them](docs/SKILL-DESIGN-GUIDE.md)

### What it is

`skill-forge` is a CLI that **writes, audits, judges, and safely lands** Agent Skills.

**The write lane** — `--scope create --spec <file.json>` generates a skill that is
*already inside the token budget*, with its read-conditions table and gotchas in
place. The rubric is applied at generation time, not reported afterwards.

**The improve lane** — a six-phase pipeline that turns "this skill isn't working"
into a measured, verifiable change:

1. **Audit** — classifies the failure as `prompt` / `routing` / `contract` / `missing` / `other` (RULING-6 order); prints the measured index/load token cost.
2. **Scope** — user picks `create` / `improve` / `audit-only` / `retire`.
3. **Bootstrap** — builds the hero-query benchmark from `references/hero-queries.md` (positive / negative / neighbor-confusion queries with expected routing; falls back to root-cause template rows). Default 15 rows (or `--held-out N`, refuses `N<5`). Rows are rendered into the Phase 4 rubric prompt.
4. **Rewrite** — the caller rewrites the SKILL.md (or passes `--candidate <file>`); the pre-run snapshot is the baseline the gate measures against. No external tool, no subprocess.
5. **Verify** — deterministic trace + LLM rubric (scores routing against the hero-query benchmark) + optional spot-check, judged against a **real baseline** (the pre-run snapshot); absent rubric ≠ failure (RULING-1); `--rubric-transport host` reuses the invoking app's configured model (MiniMax Code `config.yaml`).
6. **Materialize** — writes `audit-report.md` (always, with a `## Cost` section and a `## Change` diff) + `best.md` (local working copy) or `proposed.md` (managed install); never overwrites the target `SKILL.md`. Emits **Suggested gotchas** when the verdict is non-trivial.

The body still gets written by a human or by an agent — but skill-forge now owns
the whole loop: it can **author** a skill that starts inside the budget, and it
can **measure** what any skill costs to load.

### Why a pipeline at all

A skill usually fails for one of three reasons: the description doesn't trigger, the body is too thin, or the body references code that doesn't exist. The first is `routing`, the second is `prompt`, the third is `contract`. Without a classifier, you fix all three and hope. With `skill-forge`'s six phases you fix only the one the audit named.

The judge phase (Phase 4) is what makes the difference: an identical candidate passes (deterministic + skip-rubric + skip-spot = `accept`), so a no-op rewrite is provably safe. A candidate with `TODO` markers refuses, so you can't ship "I'll finish this later" by accident. A candidate whose `description` is a YAML list refuses instead of raising, so a partial-formatted frontmatter is caught at the gate.

The materialize phase (Phase 5) is the safety story: a **managed install** (a skill carrying a `.skill-forge-managed` marker, or living under a host skill root such as `~/.minimax/skills`) is **refused** from being written. The candidate lands in `proposed.md` next to it; the installed `SKILL.md` is untouched. The race check against `.skill-forge-baseline.json` catches the case where you edited `SKILL.md` between audit and materialize — exit code `3` on a managed install, `[WARN]` on a local working copy.

### 🆚 vs Anthropic's `skill-creator`

The honest comparison, because Anthropic ships an official skill-creator and
this project has to earn its keep against it.

| Dimension | Anthropic `skill-creator` | `skill-forge` |
|---|---|---|
| **Shape** | A prompt + scripts + an `agents/` subagent directory — the agent reads it and follows it | A standalone CLI with a 6-phase pipeline plus a write lane |
| **Write lane** | An interview + research flow, a writing guide, and a full **description-optimization loop** (`improve_description.py`: generate trigger eval queries → review → run the loop → apply) | ✅ **Built-in author** (`--scope create --spec`): generates SKILL.md + `references/` + `assets/` + `scripts/`, **with the token rubric and the progressive-disclosure structure applied at generation time**. The interview and the description loop are still the agent's job — skill-forge is the generator, not the interviewer |
| **Token cost measurement** | `total_tokens` recorded per run; `benchmark.json` reports `pass_rate`, `time`, and `tokens` | ✅ **Same, and more**: a three-tier axis (index / load / files) measured by `scripts/_lib/token_cost.py`, printed in the Phase 0 marker and written to the report's `## Cost` section |
| **Before / after** | Snapshots the pre-change skill and points the baseline run at the copy | ✅ **Same**: `scripts/_lib/snapshot.py` snapshots the before state in Phase 0, judges the candidate against it, and writes a `## Change` diff (`+4 / -0` lines) to the report |
| **Body budget** | "< 500 lines ideal"; "> 300 lines → add a table of contents" | ✅ **Token-based**: ~5,000-token load tier (measured, not word-counted), ~100-token index tier; the body ceiling is *reported*, never enforced |
| **Eval set** | Hero queries: 5-10, positives + negatives, neighbouring-confusion pool | ✅ **The author writes one for every skill** (`references/hero-queries.md`), with the positives **derived from `triggers:`** so the machine-readable short-circuit and the human rubric cannot drift |
| **Root-cause diagnosis** | Per-assertion grader feedback + an analyzer agent — it tells you *which assertion failed*, not *which class of defect* it is | ✅ **`audit()` returns `prompt` / `routing` / `contract` / `missing` / `other`** with a confidence score and a **typed** `recommend_scope` (`create` / `improve` / `audit-only` / `retire`) — a class, not just a failing check |
| **Eval presentation** | ✅ A full eval viewer (`eval-viewer/`) — per-assertion grades, qualitative outputs, and a benchmark view | ❌ Plain-text `audit-report.md` — parseable and diffable, but not a dashboard |
| **Blind comparison** | ✅ A/B the old and new skill without knowing which is which | ❌ The `## Change` diff shows the delta; it does not hide which side is which |
| **Bundling repeated work** | ✅ Reads the transcripts and notices when every run re-invented the same helper, then bundles it into `scripts/` | ❌ The author will put a script in `scripts/` if the spec says so, but it does not mine transcripts for it |
| **Safety invariants** | Manual `cp -r` before editing | ✅ **Enforced in code**: a managed install is never written in place — it only ever gets `proposed.md`; the SHA race check refuses with exit `3`; **`SKILL.md` is never overwritten by any path** |
| **Exit codes** | n/a (a prompt) | `0` accept · `2` refuse · `3` race — three distinct failure modes, CI-routable |
| **Agent orchestration** | ✅ Same-turn parallel subagents (with-skill + baseline) | ❌ A CLI does not spawn agents — **and it should not**: that is the caller's job |
| **Runs headless / in CI** | Needs a harness that can spawn subagents | ✅ It IS a CLI — `python -m scripts.run` in CI, exit code and report as the contract |
| **Judge provenance** | Model provenance matters; `--models-strict` can abort | ✅ The judge model is named explicitly (`--rubric-model`) and echoed in the Phase 4 marker, so the judge is auditable and can be a *different* model from the author — cross-family runs with DeepSeek-Flash, qwen4-max and MiniMax-M4 as judges agree on accept/refuse and on the good > padded ranking (`docs/XFAMILY-EVAL-2026-12-30.md`) |

### 💪 Where skill-forge wins outright

**1. It applies the rubric at the moment of authoring.** Anthropic's
skill-creator teaches the agent to write well; skill-forge *generates* a skill
that is already inside the budget, with a read-conditions table, a gotcha
section, and a `references/hero-queries.md` — and then measures its own output
(`index=97tok load=304tok`). A skill that comes out of the author passes
skill-forge's own validator with **zero warnings**.

**2. It knows *why* a skill fails, not just that it does.** `audit()` names the
root cause and a typed scope. Batch-governing forty skills without a classifier
means reading forty skills by hand.

**3. It cannot destroy anything.** A managed install (host skill root or
marker) only ever gets `proposed.md`; the target `SKILL.md` is never overwritten
by any code path; a concurrent edit between audit and materialize is detected
and refused with a distinct exit code. Anthropic's skill-creator edits in place
and relies on you having made a copy.

**4. It measures the thing users actually pay.** The index tier is the cost
every session pays whether or not the skill is ever invoked, and it stacks
across the whole installed portfolio. skill-forge puts that number in the
first line of the output.

**5. It is a CLI, not a prompt.** It runs headless, in CI, in a cron job, from
a different host. It exits with a code a pipeline can branch on.

### 🟡 The real gaps

**1. Agent orchestration.** Anthropic's harness runs the with-skill and
baseline subagents in the same turn, grades each assertion with a grader
agent, and ships an HTML eval viewer. skill-forge is a CLI and does not spawn
agents. That is a deliberate boundary — a CLI that spawned agents would be tied
to one harness — but it means the parallel A/B and the dashboard are the
caller's job.

**2. The authoring conversation.** Anthropic's skill-creator *interviews* you
(interview → research → write → report → iterate) and optimizes the
description against generated trigger queries. skill-forge's author takes a
finished spec. It generates a compliant skill; it does not interview you into
one.

**What skill-forge does instead:** it is the *audit and safety* layer, and it
is a CLI. Use it where you need a machine-checkable verdict, a token cost, a
before/after diff, and the guarantee that nothing was overwritten. Use
Anthropic's skill-creator where you need a conversation and a dashboard.

### The 30-second version

> Anthropic's `skill-creator` is **a recipe for writing a skill**.
> `skill-forge` is **a pipeline for owning a skill's whole life** — author it
> inside the budget, measure what it costs, diagnose why it fails, judge it
> against a real baseline, and land it without being able to break anything.
>
> Use `skill-creator` if you want a prompt that tells an agent how to write a
> good skill. Use `skill-forge` if you want a tool that *makes* good skills and
> proves it.

### Install

```bash
git clone https://github.com/kizemo/skill-forge
cd skill-forge
pip install -e .
```

`pip install -e .` puts the `skill-forge` console script on `PATH` (entry point declared in `pyproject.toml`). The same code also runs as `python -m scripts.run` from the repository root.

### Quick start

```bash
# WRITE a new skill, already inside the token budget.
python -m scripts.run --skill C:/Temp/e2e-target/my-new-skill \
    --scope create --spec C:/Temp/e2e-target/my-new-skill.json

# OR improve an existing one. Copy a target skill into a scratch dir FIRST
# (do not run against a managed install until you have read the
# managed-install safety section).
cp -r ~/.minimax/skills/my-skill C:/Temp/e2e-target/

# Audit-only — classifies the failure, writes audit-report.md, does not
# modify SKILL.md. Default exit 0 on accept, 2 on refuse.
python -m scripts.run --skill C:/Temp/e2e-target/my-skill --scope audit-only

# Improve — full pipeline. Writes best.md (local working copy) or proposed.md
# (managed install) with the candidate content, leaving SKILL.md untouched.
# The rewritten skill is passed as --candidate (never written in place).
python -m scripts.run --skill C:/Temp/e2e-target/my-skill --scope improve \
    --candidate C:/Temp/e2e-target/candidate.md

# Phase 4 judge: --rubric-transport host reuses the invoking app's configured
# model (MiniMax Code config.yaml, or --rubric-config <path>). The resolved
# model ref is echoed in the Phase 4 marker: llm=0.95@custom_provider:.../model.
python -m scripts.run --skill C:/Temp/e2e-target/my-skill --scope improve \
    --candidate C:/Temp/e2e-target/candidate.md --rubric-transport host

# Held-out task count: refuse if N<5 (a benchmark smaller than 5 rows cannot be judged).
python -m scripts.run --skill C:/Temp/e2e-target/my-skill --scope improve --held-out 5
```

### Managed vs. local working copies

`skill-forge` distinguishes a *managed install* from a *local working copy* with three filesystem signals (`is_managed()` in `scripts/_lib/bundle.py`):

1. the skill dir carries a `.skill-forge-managed` marker (explicit opt-in for any host);
2. the skill dir lives under a host skill root (`~/.minimax/skills`, `~/.claude/skills`, `~/.codex/skills`, a plugin marketplace, or anything named in `SKILL_FORGE_HOST_SKILL_ROOTS`);
3. the path is `<host-data-dir>/skills/<name>` for a known host data dir name (`.minimax`, `.claude`, `.codex`, …, also on another drive — e.g. `D:\Users\<user>\.minimax\skills\<name>`). An ordinary project folder that merely shares a host name (`.../claude/my-project`) is **not** managed.

Unrecognised installs are treated as local — and in both cases `SKILL.md` is never overwritten. No gbrain registry is read.

| Scenario | `is_managed()` returns | What `materialize` writes | Exit on accept |
|---|---|---|---|
| Working copy under `C:/Temp/e2e-target/my-skill` | `False` | `best.md` (candidate) + `audit-report.md` | `0` |
| Host-managed install at `<data-dir>/skills/<name>` | `True` | `proposed.md` (candidate) + `audit-report.md`; installed `SKILL.md` untouched | `0` |
| Unknown host with a `.skill-forge-managed` marker | `True` | `proposed.md` + `audit-report.md` | `0` |
| Project folder that merely sits under a directory named `claude` / `minimax` | `False` (local) | `best.md` + `audit-report.md` | `0` |

The managed check is **defence-in-depth**, not a lock. The real safety property is that you copy the skill to a scratch dir before iterating. `is_managed()` exists so that if you forget, a host-managed `SKILL.md` is not silently overwritten.

### Exit codes

| Code | Meaning |
|---|---|
| `0` | Accept — `audit-report.md` (always) + `best.md` (local working copy) or `proposed.md` (managed install) written; baseline updated |
| `2` | Refuse — `audit-report.md` written with `verdict: refuse`; no candidate written; no baseline update. Triggered by: deterministic failure (e.g. `TODO` in body), a core-practice violation (missing routing prefix, no gotcha section …), `--held-out N<5`, or a `--candidate` path that does not exist |
| `3` | Race — a managed skill's `SKILL.md` SHA drifted between audit and materialize; refusing protects the managed install. Distinct from refuse so CI can route them differently |

### Repository layout

```
skill-forge/
├── SKILL.md                  # 974 words incl. frontmatter (921 body, 94 lines). Iron Law + 6 phases + Common Rationalizations.
├── README.md                 # this file
├── pyproject.toml            # package + console script + pytest pythonpath (RULING-4)
├── references/               # heavy docs loaded on demand
│   ├── hero-queries.md       # 5 positive + 5 negative + 4 neighbor-confusion queries
│   └── token-budget.md       # 100/5000/unlimited tier checklist
├── docs/
│   ├── PRINCIPLES.md         # the rules skill-forge enforces (§ 1-12)
│   ├── foundry-overview.md   # load on first trigger (~2,515 tokens: install / CLI / Phase 5 / failure catalog)
│   ├── foundry-details.md    # load only when troubleshooting (~7,976 tokens: phases / judges / safety)
│   ├── foundry.md            # redirect (kept one release for backwards-compatible links)
│   ├── SKILL-DESIGN-GUIDE.md   # THE standards doc: 8 standards + 5 practices + scoring sheet (EN + 中文)
│   ├── SKILL_DESIGN_RUBRIC.md  # the source article's own ordering, and where each principle came from
│   ├── SKILL_REFERENCE.md    # load-on-demand heavy reference (output contract / host judge / hero benchmark)
│   ├── DEPLOYMENT.md         # local install record (Claude / MiniMax Code junctions)
│   ├── REVIEW-2026-12-30-SKILL-FORGE.md             # v0.3.0 → v0.3.2 review (the fixes that made the gate real)
│   ├── PLAN-2026-12-30-GBRAIN-DECOUPLING.md         # v0.3: gbrain dependency removed
│   ├── NEXT-STAGE-2026-12-30-JUDGE-HERO-INSTALL.md  # v0.3.3: host judge channel, hero benchmark, install
│   ├── XFAMILY-EVAL-2026-12-30.md                   # cross-family eval (DeepSeek / Qwen / MiniMax) + guide numbers
│   ├── AUDIT_2026-10-15_PERPLEXITY_PRINCIPLES.md    # the audit that produced the 7 gaps
│   ├── AUDIT_2026-10-25_SKILL_FORGE_TOKEN_EFFICIENCY.md
│   └── GBRAIN_UPSTREAM_FEEDBACK_2026-10-24.md
├── scripts/                  # executable code
│   ├── audit.py              # Phase 0: root-cause classifier
│   ├── author.py             # the WRITE lane: generates a skill inside the budget
│   ├── bootstrap_benchmark.py # Phase 2: hero-query benchmark generator (falls back to template rows)
│   ├── judge_triple.py       # Phase 4: deterministic + LLM rubric (consumes the benchmark) + spot-check
│   ├── router.py             # Phase 3: lane decision + managed-install short-circuit (no subprocess)
│   ├── run.py                # 6-phase CLI + materialize + the create lane
│   └── _lib/                 # pure helpers
│       ├── frontmatter.py    # loader + frontmatter/body validators
│       ├── token_cost.py     # the three-tier token cost axis
│       ├── snapshot.py       # the real baseline (before/after)
│       ├── llm_channel.py    # pluggable judge channel (host config / HTTP / script)
│       ├── baseline_log.py   # SHA race check
│       ├── bundle.py         # managed-install detection (filesystem signals, no gbrain)
│       └── sha.py
└── tests/                    # 236 tests, split per phase
```

### The upstream comparison reference

The comparison table above is written against Anthropic's official
`skill-creator` (the 2026-10 snapshot: `SKILL.md` + `agents/{analyzer,comparator,grader}.md` +
`scripts/{run_eval,run_loop,improve_description,aggregate_benchmark,generate_report}.py` +
`eval-viewer/` + `references/schemas.md`).

The vendored copies that used to live beside this package (`../skill-creator/`,
`../skill-creator-upstream/`, and the `skill-creator.skill` bundle) were **removed**
when the repository was flattened to its root: nothing in the runtime depends on
them any more (the legacy create-scope shim `_legacy_init_skill.py` was deleted
with them). Refreshing a local reference copy is optional:

```bash
cd /c/Temp && gh api repos/anthropics/skills/tarball/main > repo.tar.gz
tar -xzf repo.tar.gz --wildcards "*/skills/skill-creator/*"
cp -r anthropics-skills-*/skills/skill-creator /c/Temp/skill-creator-upstream
```

### Rulings that shape this package

`skill-forge` has 10 cross-task rules, each pinned to a commit:

- **RULING-3** — `frontmatter.load()` and `body_of()` use the same closer (`_find_closer`); the fence rule lives in one place (`3020f`).
- **RULING-4** — `[tool.pytest.ini_options] pythonpath = ["."]` in `pyproject.toml`, so bare `pytest -q` works from `skill-forge/` without `python -m pytest` (`5a7c2dd`).
- **RULING-6** — `audit()` precedence is `missing → other(frontmatter) → routing → contract → prompt → other` (`9155b4e`). The `routing` check fires first because the description is the user-facing entry point; without it the deeper branches would shadow each other.
- **RULING-6 corollary** — any `audit()` fixture targeting `contract` or `prompt` must start `description` with `Use when`; the routing gate is a silent precondition for reaching the deeper branches (`4e3c1b4`).
- **RULING-7** — `bootstrap()` cycles the hero-query rows (or the template bucket when no hero file exists) to reach `n_tasks`; default 15 rows, sentinel `# HERO_QUERY_EVAL_SET` (`fd86978`; v0.3.3 hero-query update).
- **RULING-8 part 1** — rubric-skipped is invisible in `verdict.llm_score`; branch on `llm_call is None` at the call site, never on the verdict (`4fc95e2`).
- **RULING-8 part 2 (v2-T2)** — `baseline` is consumed by the rubric prompt (`f"score candidate=… baseline=…"`); the LLM call can perform a candidate-vs-baseline comparison (`3020cb2`).
- **RULING-9 v2** — *(v0.2, historical: v0.3 deleted the create-scope shim and the router no longer spawns anything)* the router invoked the shim with `sys.executable` (not bare `python`); the shim read the skill dir from `SKILL_DIR` env (cwd-agnostic); it refused with `[FATAL] …` if both `SKILL_DIR` and `argv` were missing (`072db5e`).
- **RULING-9 v2 corollary** — *(v0.2, historical)* the env-merge order in the router was `{**os.environ, "SKILL_DIR": ...}`; the router's value outranked any ambient `SKILL_DIR` so a stale parent env could not reintroduce v1's wrong-directory bug class (`5b2ab23`).
- **RULING-10** — the dead `"env"` `RootCause` member and its `TEMPLATES` bucket are dropped; strict narrowing of the v1 contract (`b31ec91`).

Full ledger: `docs/foundry-details.md` § 0 (ruling index). The foundry is the heavy reference; this README is the 5-minute tour.

### Development

```bash
cd skill-forge
pip install -e .[dev]      # or: pip install pytest pyyaml
pytest -q                  # bare invocation, RULING-4
python -m pytest -q        # equivalent
```

Test counts: **236** (`233` at v0.3.3 + `3` for the narrowed host-ancestor rule). The `tests/` directory is split per phase (`test_audit.py`, `test_author.py`, `test_baseline.py`, `test_bootstrap_benchmark.py`, `test_bundle.py`, `test_cost_reporting.py`, `test_frontmatter.py`, `test_hero_benchmark.py`, `test_hero_queries.py`, `test_host_judge_channel.py`, `test_judge_triple.py`, `test_llm_channel.py`, `test_llm_channel_http.py`, `test_review_v032.py`, `test_router.py`, `test_rubric.py`, `test_run.py`, `test_sha.py`, `test_token_cost.py`).

### License

The project is shipped without a license file; under default copyright, all rights are reserved by the author. Add a `LICENSE` file (e.g. MIT, Apache-2.0) to grant downstream rights.

---

<a id="zh"></a>

## 🇨🇳 中文

**当前版本：0.3.3** — 不再依赖 gbrain · 复用调用方已配置模型的 LLM 判官（`--rubric-transport host`）· 英雄查询 benchmark 渲染进评分提示词 · 受管安装判定来自文件系统信号。

### ⚡ 5 分钟版

**这是什么。** 一个 **写、审、判、安全落地** Agent Skill 的 CLI。写作通道生成的 skill
**一出生就在 token 预算内**;改进通道把「这个 skill 不工作」变成可测量、可验证的改动。

**好 skill 要满足的 8 条标准** —— skill-forge 的评分标尺,其中一半是代码自动检查的:

| # | 标准 | 一句话 | 谁来查 |
|---|---|---|---|
| 1 | 描述是路由触发器 | `Use when…` / `Load when…`,≤ 50 词,**description 里不放 trigger 清单** | validator |
| 2 | skill 是文件夹不是单文件 | 精简的 `SKILL.md` 当 hub + `scripts/` `references/` `assets/` 当按需加载的 spoke | validator |
| 3 | Gotcha 是最高价值内容 | 至少有一个 `## Gotchas` / `## Common Rationalizations` / `## Red Flags` 小节 | validator |
| 4 | Pascal 测试,逐句过 | 「没这句 agent 会不会失败?」不会 → 删 | 人 |
| 5 | Token 预算 100 / 5,000 / ∞ | **index** ~100 tok(每会话、每用户)· **load** ~5,000 tok(每次触发)· **files** 无限 | 实测 |
| 6 | Action at a distance | 改一个 skill 的 description 会破坏邻居的召回 | 流程 |
| 7 | 先写 evals | 5-10 条 hero query:正面 + 负面 + 邻居混淆 | author 自动写 |
| 8 | 目录名 == frontmatter `name` | `my-skill/SKILL.md` 必须声明 `name: my-skill` | validator |

**让它持续变好的 5 条实践** —— 是过程,不是形状:

| # | 实践 | 一句话 |
|---|---|---|
| P1 | Gotcha 飞轮 | agent 失败 → 追加 gotcha · 加载错 skill → 收紧 description |
| P2 | 评测驱动迭代 | benchmark → 优化 → 判分 → 物化;每次运行都是可测量的 delta |
| P3 | 默认安全的落地 | 永不覆盖 `SKILL.md`;写 `best.md` / `proposed.md`,让人来合 |
| P4 | 并发编辑安全 | SHA 基线抓得住「你在 audit 和 materialize 之间改了它」 |
| P5 | 不同的退出码 | `0` 接受 · `2` 拒绝 · `3` 竞态 —— CI 可分别分支 |

**你到底想要哪个?**

| 你想要… | 用 |
|---|---|
| 一份告诉 agent 怎么写好 skill 的提示词 | Anthropic 的 `skill-creator` |
| 一个**制造**好 skill、并证明它成本多少的工具 | `skill-forge --scope create` |
| 知道 skill 为什么表现不好 | `skill-forge --scope audit-only` |
| 带真实前后对照地迭代一个 skill | `skill-forge --scope improve` |
| 评测结果的仪表盘 | Anthropic 的 `skill-creator`(它有 HTML viewer) |

→ **完整版:** [标准、实践、评分表,以及 skill-forge 如何要求自己](docs/SKILL-DESIGN-GUIDE.md)

### 这是什么

`skill-forge` 是一个 **写、审、判、安全落地** Agent Skill 的 CLI。

**写作通道** —— `--scope create --spec <file.json>` 生成的 skill **一出生就在 token 预算内**,
读取条件表和 gotchas 都已就位。标尺是在**生成时**施加的,不是事后才报告超标。

**改进通道** —— 一条六阶段流水线,把「这个 skill 不工作」变成可测量、可验证的改动:

1. **审计(Audit)** — 把失败原因分类为 `prompt` / `routing` / `contract` / `missing` / `other`(遵循 RULING-6 顺序);并打印实测的 index/load token 成本。
2. **范围(Scope)** — 用户选 `create` / `improve` / `audit-only` / `retire`。
3. **基准生成(Bootstrap)** — 从 `references/hero-queries.md` 生成英雄查询 benchmark（正例 / 负例 / 邻居混淆，回退到根因模板行），默认 15 行(可用 `--held-out N` 覆盖,`N<5` 拒绝)；这些行会渲染进 Phase 4 评分提示词。
4. **改写(Rewrite)** — 由调用方(就是 agent 自己)改写 SKILL.md,或用 `--candidate <file>` 指定候选;运行前的快照就是闸门对比的基线。不依赖任何外部工具,流水线里没有子进程。
5. **验证(Verify)** — 确定性检查 + LLM 评分（对照英雄查询 benchmark 给路由打分）+ 可选人工 spot-check,对照**真基线**(运行前的快照)判定;评分器缺省 ≠ 失败(RULING-1);`--rubric-transport host` 复用调用方已配置的模型（MiniMax Code `config.yaml`）。
6. **物化(Materialize)** — 始终写 `audit-report.md`(含 `## Cost` 段和 `## Change` diff);接受时本地工作副本写 `best.md`、受管安装写 `proposed.md`;**绝不覆盖**目标 `SKILL.md`。

正文仍然由人或 agent 写 —— 但整个闭环现在归 skill-forge 管:它能**创作**一个一出生就合预算的 skill,
也能**测量**任何 skill 的加载成本。

### 为什么要一条流水线

一个 skill 失败通常是这三种之一:描述不触发(是 `routing`)、正文太薄(是 `prompt`)、正文引用的代码不存在(是 `contract`)。没有分类器,你只能三种都改然后碰运气。有 `skill-forge` 的六阶段,你只改审计指出的那一种。

第四阶段(Verify)的判分是真正的差异:同一个候选通过(确定性 + 跳过评分 + 跳过 spot = `accept`),所以"无意义重写"是被证明无害的;带 `TODO` 的候选直接拒绝,所以"我等下再补完"不能蒙混过关;`description` 是 YAML 列表时,`isinstance(desc, str)` 守卫会拒绝而不是抛 `AttributeError`,所以半成品 frontmatter 在闸口就被截住。

第五阶段(Materialize)是安全故事的本体:一个**受管安装**(带 `.skill-forge-managed` 标记,或位于 `~/.minimax/skills` 这类宿主技能目录下的)被**拒绝**写入。候选落到同目录的 `proposed.md`;被安装的 `SKILL.md` 始终不动。`.skill-forge-baseline.json` 记录上一次成功运行时的 SHA,下一次运行比对 —— 如果 audit 和 materialize 之间你手改了 `SKILL.md`,受管安装直接 `exit 3` 拒绝,本地工作副本走 `[WARN]` 放行。

### 🆚 对比 Anthropic 的 `skill-creator`

诚实的对比 —— Anthropic 有官方 skill-creator,这个项目得凭真本事站住。

| 维度 | Anthropic `skill-creator` | `skill-forge` |
|---|---|---|
| **形态** | 提示词 + 脚本 + `agents/` 子 agent 目录 —— agent 读了照着做 | 独立 CLI:6 阶段流水线 + 写作通道 |
| **写作通道** | 访谈 + 调研流程、一份写作指南,以及完整的 **description 优化循环**(`improve_description.py`:生成触发 eval query → 复核 → 跑循环 → 应用) | ✅ **自带 author**(`--scope create --spec`):生成 SKILL.md + `references/` + `assets/` + `scripts/`,**在生成时就施加 token 标尺与渐进式披露结构**。访谈和 description 循环仍然是 agent 的活 —— skill-forge 是生成器,不是访谈者 |
| **token 成本度量** | 每次运行记录 `total_tokens`;`benchmark.json` 输出 `pass_rate` / `time` / `tokens` | ✅ **一样,而且更多**:三层(index / load / files)由 `scripts/_lib/token_cost.py` 实测,打在 Phase 0 marker 上,写进报告的 `## Cost` 段 |
| **前后对照** | 快照改动前的 skill,让 baseline run 指向副本 | ✅ **一样**:`scripts/_lib/snapshot.py` 在 Phase 0 快照 before 态,拿候选跟它判分,报告给 `## Change` diff(`+4 / -0` 行) |
| **正文预算** | 「< 500 lines ideal」;「> 300 lines 要加目录」 | ✅ **按 token 计**:load 层 ~5,000 token(实测,不是数字数)、index 层 ~100 token;正文上限**只报不拦** |
| **评测集** | hero query:5-10 条,含正例/负例/邻居混淆池 | ✅ **author 给每个 skill 都写一份**(`references/hero-queries.md`),正面 query **由 `triggers:` 派生**,机器可读短路列表与人读的标尺不会漂移 |
| **根因诊断** | 逐条断言的 grader 反馈 + 一个 analyzer agent —— 它告诉你*哪条断言挂了*,不告诉你*这是哪一类缺陷* | ✅ **`audit()` 返回 `prompt` / `routing` / `contract` / `missing` / `other`**,带置信度 + **类型化** `recommend_scope`(`create` / `improve` / `audit-only` / `retire`) —— 是一类缺陷,不只是某条检查没过 |
| **评测呈现** | ✅ 完整的 eval viewer(`eval-viewer/`)—— 逐条断言评分、质性输出、benchmark 视图 | ❌ 纯文本 `audit-report.md` —— 可解析、可 diff,但不是仪表盘 |
| **盲测对比** | ✅ 不告诉 agent 哪份是新哪份是旧,直接 A/B | ❌ `## Change` diff 展示差异,但不隐藏哪边是哪边 |
| **把重复劳动打包** | ✅ 读运行记录,发现每次都重新造同一个 helper,就打包进 `scripts/` | ❌ spec 里写了,author 就会放进 `scripts/`;但它不会去挖运行记录 |
| **安全不变量** | 手工 `cp -r` 备份后再改 | ✅ **代码强制**:受管安装绝不就地写入、只出 `proposed.md`;SHA 竞态检查以 exit `3` 拒绝;**任何路径都不覆盖 `SKILL.md`** |
| **退出码** | n/a(它是一段提示词) | `0` 接受 · `2` 拒绝 · `3` 竞态 —— 三种失败模式分开,CI 可分支 |
| **agent 编排** | ✅ 同 turn 并行跑 with-skill / baseline 两个 subagent | ❌ CLI 不 spawn agent —— **而且它不该**:那是调用方的活 |
| **headless / CI 运行** | 需要能 spawn subagent 的 harness | ✅ 它本来就是 CLI —— CI 里 `python -m scripts.run`,退出码和报告就是契约 |
| **判官来源** | 模型来源重要;`--models-strict` 可能中止 | ✅ 判官模型显式指定(`--rubric-model`)并在 Phase 4 marker 回显,可审计,且**可以和作者不是同一个模型** —— DeepSeek-Flash / qwen4-max / MiniMax-M4 三个模型族作判官的跨族实测在 accept/refuse 与 good > padded 排序上一致（`docs/XFAMILY-EVAL-2026-12-30.md`） |

### 💪 skill-forge 明确胜出的地方

**1. 它在「写」的当下就施加标尺。** Anthropic 的 skill-creator 教 agent 怎么写好;
skill-forge **生成**一个一出生就合预算的 skill —— 带读取条件表、带 gotcha 小节、带
`references/hero-queries.md`,然后测量自己的产出(`index=97tok load=304tok`)。
从 author 出来的 skill 通过 skill-forge 自家 validator 时**零警告**。

**2. 它知道 skill 为什么坏,而不只是知道它坏了。** `audit()` 给出根因和类型化的 scope。
没有分类器,批量治理 40 个 skill 就意味着手读 40 个。

**3. 它破坏不了任何东西。** 受管安装（宿主技能根或标记）只会得到 `proposed.md`;目标 `SKILL.md`
任何代码路径都不覆盖;audit 与 materialize 之间被人手改过会被检测并以独立退出码拒绝。
Anthropic 的 skill-creator 是就地编辑,靠你自己记得先备份。

**4. 它量的是用户真正付的钱。** index 层是**每个会话都付**的成本 —— 无论 skill 是否被触发 ——
而且在整份已安装技能清单上累加。skill-forge 把这个数字放在输出的第一行。

**5. 它是 CLI,不是提示词。** 能 headless 跑、能进 CI、能进定时任务、能在别的机器上跑,
并且以流水线可分支的退出码结束。

### 🟡 真实的差距

**1. agent 编排。** Anthropic 的 harness 在同一个 turn 里并发跑 with-skill 和 baseline 两个
subagent,用 grader agent 逐条判断言,还提供一个 HTML eval viewer。skill-forge 是 CLI,
不 spawn agent。这是有意的边界 —— 一个会 spawn agent 的 CLI 就被绑死在某个 harness 上了 ——
但代价是并行 A/B 和仪表盘得由调用方来做。

**2. 创作过程是对话。** Anthropic 的 skill-creator 会**访谈**你(访谈 → 调研 → 写 → 报告 →
迭代),并针对生成的触发 query 优化 description。skill-forge 的 author 接受一份成型的 spec。
它生成一个合规的 skill;它不通过访谈把你引导到那一步。

**skill-forge 的替代定位:** 它是**审计与安全层**,而且是个 CLI。当你要的是可机器判定的结论、
token 成本、前后 diff,以及"什么都没被覆盖"的保证时用 skill-forge。当你要的是一次对话和一块
仪表盘时,用 Anthropic 的 skill-creator。

### 30 秒版总结

> Anthropic 的 `skill-creator` 是**一份教你怎么写 skill 的配方**。
> `skill-forge` 是**一条掌管 skill 全生命周期的流水线** —— 在预算内创作它、测量它的加载成本、
> 诊断它为什么坏、对照真基线判分,并且在落地时无法破坏任何东西。
>
> 想要一份「告诉 agent 怎么写好 skill」的提示词 → 用 `skill-creator`。
> 想要一个**制造**好 skill 并且**证明**它的工具 → 用 `skill-forge`。

### 安装

```bash
git clone https://github.com/kizemo/skill-forge
cd skill-forge
pip install -e .
```

`pip install -e .` 把 `skill-forge` 控制台脚本放到 `PATH`(入口在 `pyproject.toml` 声明)。同一份代码也可以在仓库根目录用 `python -m scripts.run` 运行。

### 快速开始

```bash
# 写一个新 skill —— 一出生就在 token 预算内。
python -m scripts.run --skill C:/Temp/e2e-target/my-new-skill \
    --scope create --spec C:/Temp/e2e-target/my-new-skill.json

# 或者改进一个已有的。第一步:把目标 skill 复制到 scratch 目录(在读懂
# 受管安装安全章节之前,不要直接对宿主技能目录里的安装跑)。
cp -r ~/.minimax/skills/my-skill C:/Temp/e2e-target/

# 只审计 — 分类失败原因,写 audit-report.md,不动 SKILL.md。
# 默认接受时 exit 0,拒绝时 exit 2。
python -m scripts.run --skill C:/Temp/e2e-target/my-skill --scope audit-only

# Improve — 全流水线。写 best.md(本地工作副本)或 proposed.md(受管安装),
# SKILL.md 不动。改写后的 skill 通过 --candidate 传入(绝不就地写入)。
python -m scripts.run --skill C:/Temp/e2e-target/my-skill --scope improve \
    --candidate C:/Temp/e2e-target/candidate.md

# Phase 4 判官:--rubric-transport host 复用调用方应用已配置的模型
# (MiniMax Code config.yaml,或 --rubric-config <path>)。解析出的模型名会回显在
# Phase 4 marker 里:llm=0.95@custom_provider:.../model。
python -m scripts.run --skill C:/Temp/e2e-target/my-skill --scope improve \
    --candidate C:/Temp/e2e-target/candidate.md --rubric-transport host

# held-out 任务数:N<5 拒绝(少于 5 行的基准无法判分)。
python -m scripts.run --skill C:/Temp/e2e-target/my-skill --scope improve --held-out 5
```

### 受管安装 vs. 本地工作副本

`skill-forge` 用三个文件系统信号区分**受管安装**和**本地工作副本**（`scripts/_lib/bundle.py` 的 `is_managed()`）：

1. 技能目录里带 `.skill-forge-managed` 标记（任何宿主的显式 opt-in）；
2. 技能目录位于宿主技能根之下（`~/.minimax/skills`、`~/.claude/skills`、`~/.codex/skills`、插件市场，或 `SKILL_FORGE_HOST_SKILL_ROOTS` 指定的任意路径）；
3. 路径形如 `<宿主数据目录>/skills/<name>`（已知宿主数据目录名：`.minimax` / `.claude` / `.codex` / …，跨盘也适用，例如 `D:\Users\<user>\.minimax\skills\<name>`）。只是碰巧同名的普通项目目录（`.../claude/my-project`）**不算**受管。

识别不出的按本地处理；两种情况都**不覆盖** `SKILL.md`，也不读任何 gbrain 注册表。

| 场景 | `is_managed()` 返回 | materialize 写什么 | 接受时退出码 |
|---|---|---|---|
| `C:/Temp/e2e-target/my-skill` 下的工作副本 | `False` | `best.md`（候选）+ `audit-report.md` | `0` |
| `<data-dir>/skills/<name>` 下的受管安装 | `True` | `proposed.md`（候选）+ `audit-report.md`；已安装的 `SKILL.md` 不动 | `0` |
| 带 `.skill-forge-managed` 标记的未知宿主 | `True` | `proposed.md` + `audit-report.md` | `0` |
| 只是位于名为 `claude` / `minimax` 的目录下的普通项目 | `False`（本地） | `best.md` + `audit-report.md` | `0` |

受管检测是**纵深防御**，不是锁。真正的安全属性是：**你在迭代之前把 skill 复制到 scratch 目录**。`is_managed()` 的存在是为了：就算你忘了，宿主受管的 `SKILL.md` 也不会被悄悄覆盖。

### 退出码

| 码 | 含义 |
|---|---|
| `0` | 接受 — `audit-report.md`(总是写) + `best.md`(本地工作副本)或 `proposed.md`(受管安装) 已写;baseline 已更新 |
| `2` | 拒绝 — `audit-report.md` 写 `verdict: refuse`;不写候选;不更新 baseline。触发场景:确定性失败(比如正文有 `TODO`)、核心实践违规(缺路由前缀、无 gotcha 小节等)、`--held-out N<5`、或 `--candidate` 指向的文件不存在 |
| `3` | 竞态 — 受管 skill 的 `SKILL.md` SHA 在 audit 和 materialize 之间被改过;拒绝以保护受管安装。和"拒绝"区分开,方便 CI 走不同分支 |

### 仓库布局

```
skill-forge/
├── SKILL.md                  # 974 词（含 frontmatter；正文 921 词、94 行）。Iron Law + 6 阶段 + Common Rationalizations。
├── README.md                 # 本文件
├── pyproject.toml            # 包 + 控制台入口 + pytest pythonpath（RULING-4）
├── references/               # 按需加载的重量级文档
│   ├── hero-queries.md       # 5 正面 + 5 负面 + 4 邻居混淆 查询
│   └── token-budget.md       # 100/5000/无限 层级 checklist
├── docs/
│   ├── PRINCIPLES.md         # skill-forge 强制执行的规则(§ 1-12)
│   ├── foundry-overview.md   # 首次触发时加载(~2,515 tokens:安装/CLI/Phase 5/失败目录)
│   ├── foundry-details.md    # 仅在排错时加载(~7,976 tokens:阶段细节/判分器/安全)
│   ├── foundry.md            # 跳转页(保留一个 release 周期以兼容老链接)
│   ├── SKILL-DESIGN-GUIDE.md   # 标准类文档入口:8 条标准 + 5 条实践 + 评分表(EN + 中文)
│   ├── SKILL_DESIGN_RUBRIC.md  # 原文自己的排序,以及每条原则的出处
│   ├── SKILL_REFERENCE.md    # 按需加载的重量级参考(输出契约 / host judge / 英雄查询 benchmark)
│   ├── DEPLOYMENT.md         # 本地安装备查(Claude / MiniMax Code junction)
│   ├── REVIEW-2026-12-30-SKILL-FORGE.md             # v0.3.0 → v0.3.2 复核(让闸门真正生效的修复)
│   ├── PLAN-2026-12-30-GBRAIN-DECOUPLING.md         # v0.3:去除 gbrain 依赖
│   ├── NEXT-STAGE-2026-12-30-JUDGE-HERO-INSTALL.md  # v0.3.3:host judge 通道、英雄查询 benchmark、安装
│   ├── XFAMILY-EVAL-2026-12-30.md                   # 跨模型族评测(DeepSeek / Qwen / MiniMax)+ 指南数字修正
│   ├── AUDIT_2026-10-15_PERPLEXITY_PRINCIPLES.md    # 产生 7 个 gap 的审计
│   ├── AUDIT_2026-10-25_SKILL_FORGE_TOKEN_EFFICIENCY.md
│   └── GBRAIN_UPSTREAM_FEEDBACK_2026-10-24.md
├── scripts/                  # 可执行代码
│   ├── audit.py              # Phase 0:根因分类器
│   ├── author.py             # 写作通道:生成一个一出生就合预算的 skill
│   ├── bootstrap_benchmark.py # Phase 2:英雄查询 benchmark 生成器（回退到模板行）
│   ├── judge_triple.py       # Phase 4:确定性 + LLM 评分（消费 benchmark）+ spot-check
│   ├── router.py             # Phase 3:分道决策 + 受管安装短路（无子进程）
│   ├── run.py                # 6 阶段 CLI + materialize + create 通道
│   └── _lib/                 # 纯辅助
│       ├── frontmatter.py    # 加载器 + frontmatter/body 校验器
│       ├── token_cost.py     # 三层 token 成本轴
│       ├── snapshot.py       # 真基线(before/after)
│       ├── llm_channel.py    # 可插拔判官通道（host config / HTTP / script）
│       ├── baseline_log.py   # SHA 竞态检查
│       ├── bundle.py         # 受管安装检测（文件系统信号，不读 gbrain）
│       └── sha.py
└── tests/                    # 236 个测试,按阶段分文件
```

### 上游对比参照

上面那张对比表是照着 Anthropic 官方 `skill-creator` 写的（2026-10 快照：`SKILL.md` +
`agents/{analyzer,comparator,grader}.md` + `scripts/{run_eval,run_loop,improve_description,aggregate_benchmark,generate_report}.py` +
`eval-viewer/` + `references/schemas.md`）。

原先放在本包旁边的 vendored 副本（`../skill-creator/`、`../skill-creator-upstream/` 和
`skill-creator.skill`）在仓库扁平化到根目录时已**移除**：运行时不再依赖它们任何一项
（旧 create-scope shim `_legacy_init_skill.py` 一并删除）。本地刷新一份参考副本是可选的：

```bash
cd /c/Temp && gh api repos/anthropics/skills/tarball/main > repo.tar.gz
tar -xzf repo.tar.gz --wildcards "*/skills/skill-creator/*"
cp -r anthropics-skills-*/skills/skill-creator /c/Temp/skill-creator-upstream
```

### 塑造这个项目的 10 条规则

`skill-forge` 跨任务有 10 条规则,每条都钉在一次 commit 上:

- **RULING-3** — `frontmatter.load()` 和 `body_of()` 用同一个 closer(`_find_closer`);栅栏规则只在一处(`3020f`)。
- **RULING-4** — `pyproject.toml` 里的 `[tool.pytest.ini_options] pythonpath = ["."]`,让 `skill-forge/` 下裸跑 `pytest -q` 也能工作,不用 `python -m pytest`(`5a7c2dd`)。
- **RULING-6** — `audit()` 优先级是 `missing → other(frontmatter) → routing → contract → prompt → other`(`9155b4e`)。`routing` 排在最前,因为描述是面向用户的入口;不排前的话,后面的分支会互相遮挡。
- **RULING-6 corollary** — 任何针对 `contract` 或 `prompt` 分支的 `audit()` fixture 必须以 `Use when` 开头;`routing` 闸门是触达更深分支的隐式前置条件(`4e3c1b4`)。
- **RULING-7** — `bootstrap()` 循环英雄查询行(无英雄查询文件时回退到模板桶)以凑齐 `n_tasks`;默认 15 行,带哨兵 `# HERO_QUERY_EVAL_SET`(`fd86978`;v0.3.3 英雄查询更新)。
- **RULING-8 part 1** — rubric-skipped 在 `verdict.llm_score` 里不可见;在调用现场用 `llm_call is None` 判断,不要从 verdict 推断(`4fc95e2`)。
- **RULING-8 part 2 (v2-T2)** — `baseline` 被 rubric prompt 消费(`f"score candidate=… baseline=…"`);真实 LLM 调用可以做候选 vs baseline 对比(`3020cb2`)。
- **RULING-9 v2** — *(v0.2 历史规则：v0.3 已删除 create-scope shim，路由器不再 spawn 任何子进程)* 路由器用 `sys.executable`(不是裸 `python`)调 shim;shim 从 `SKILL_DIR` 环境变量读 skill 目录(与 cwd 无关);两者都缺时,shim 输 `[FATAL] …` 然后退出 2(`072db5e`)。
- **RULING-9 v2 corollary** — *(v0.2 历史规则)* 当时 `router.py:34` 的 env 合并顺序是 `{**os.environ, "SKILL_DIR": ...}`;路由器的值盖过任何环境里的 `SKILL_DIR`,防止陈旧父环境让 v1 的"错目录"bug 类重新出现(`5b2ab23`)。
- **RULING-10** — 死值 `"env"` `RootCause` 成员及其 `TEMPLATES` 桶被删;v1 契约的严格缩窄(`b31ec91`)。

完整台账:见 `docs/foundry-details.md` § 0(规则索引)。foundry 是大而全的参考;这份 README 是 5 分钟导览。

### 开发

```bash
cd skill-forge
pip install -e .[dev]      # 或:pip install pytest pyyaml
pytest -q                  # 裸调用,RULING-4
python -m pytest -q        # 等价
```

测试数:**236**（v0.3.3 的 233 条 + 收窄 host 祖先进制后的 3 条）。`tests/` 目录按阶段分文件（`test_audit.py`、`test_author.py`、`test_baseline.py`、`test_bootstrap_benchmark.py`、`test_bundle.py`、`test_cost_reporting.py`、`test_frontmatter.py`、`test_hero_benchmark.py`、`test_hero_queries.py`、`test_host_judge_channel.py`、`test_judge_triple.py`、`test_llm_channel.py`、`test_llm_channel_http.py`、`test_review_v032.py`、`test_router.py`、`test_rubric.py`、`test_run.py`、`test_sha.py`、`test_token_cost.py`）。

### 许可证

项目未带 `LICENSE` 文件;按默认版权,所有权利归作者所有。添加 `LICENSE`(例如 MIT、Apache-2.0)即可向下游授予权限。