"""skill-forge main entry: 6-phase pipeline + argparse CLI."""
from __future__ import annotations
import argparse
import subprocess
import sys
from pathlib import Path
from typing import Sequence
from scripts.audit import audit
from scripts.author import author_skill, load_spec
from scripts.bootstrap_benchmark import bootstrap as bootstrap_benchmark
from scripts._lib.baseline_log import race, write_baseline
from scripts._lib.bundle import is_managed
from scripts._lib.frontmatter import (
    FrontmatterError,
    load as load_frontmatter,
    validate_skill_body,
    validate_skill_frontmatter,
)
from scripts._lib.sha import content_hash
from scripts.judge_triple import judge
from scripts._lib.token_cost import measure_skill
from scripts._lib.snapshot import (
    clear_snapshot,
    diff_bodies,
    read_snapshot,
    snapshot_skill,
)
from scripts._lib.llm_channel import (
    discover_rubric_script,
    http_channel_from_env,
    make_host_judge_call,
    make_llm_call,
)
from scripts.router import RouteResult, route

PHASES = ("audit", "scope", "bootstrap", "rewrite", "verify", "materialize")

# Per Perplexity's gotcha flywheel: when the audit returns a non-trivial
# root_cause, the audit-report.md should suggest 1-2 gotchas the author
# should add to the target skill's Red Flags / Anti-Patterns. Without
# this, the flywheel has no fuel — gotchas stay frozen at v0.2.0 instead
# of growing from observed failures.
#
# The mapping is deliberately small and curated. Each suggestion must be:
# (a) actionable — the author can copy it into Red Flags as a bullet
# (b) root-cause specific — it should help with THIS root_cause, not be
#     generic "always test your skill"
# (c) rooted in Perplexity or skill-forge's own principles, not invented
#
# `missing` (no SKILL.md → create scope) and `other` (FrontmatterError /
# no branch matched → audit-only scope) deliberately have no suggestions:
# the verdict is non-actionable at the gotcha level.
_SUGGESTED_GOTCHAS: dict[str, tuple[str, ...]] = {
    "prompt": (
        "Body under 60 chars gives the agent nothing to anchor on. "
        "Add an explicit Phases section and a Common Rationalizations table.",
        "Thin bodies are usually a sign the SKILL.md was authored from the "
        "audit output, not from the position statement. Re-author from the "
        "top — 'What this is' first, gotchas last.",
    ),
    "routing": (
        "Description does not start with 'Use when …' or 'Load when …'; "
        "the resolver's short-circuit fails and the skill is matched by "
        "similarity, not by routing.",
        "Add 3+ concrete trigger phrases to the `triggers:` list (5-7 is the "
        "sweet spot). The validator warns on < 3 and on descriptions > 50 words.",
    ),
    "contract": (
        "`scripts/*.py` contains the substring `does_not_exist` — an "
        "unresolvable import. The skill cannot run; the agent will throw "
        "before producing output.",
        "Audit bundled scripts for missing imports before shipping. Add an "
        "ImportError pattern to the skill's Anti-Patterns section so this "
        "fails loudly next time.",
    ),
    # 'missing' and 'other' deliberately omitted — non-actionable verdicts.
}


def _suggested_gotchas(root_cause: str) -> list[str]:
    """Return the suggested gotchas for `root_cause`, or [] if the verdict
    is non-actionable (missing / other). Pure helper, easy to unit-test."""
    return list(_SUGGESTED_GOTCHAS.get(root_cause, ()))


def _emit(phase: int, name: str, msg: str) -> None:
    print(f"[phase {phase}] {name}: {msg}", flush=True)


def _cost_section(skill_dir: Path) -> str:
    """Render the measured token cost of the target skill.

    This is the section that makes the cost axis matter. Perplexity's
    three tiers, each with its own budget and its own pain:

      index  ~100 tok  paid by EVERY session, EVERY user, always
      load   ~5,000 tok  paid on every trigger
      files  unlimited  paid only when the agent reads one

    A number in the report is what makes the problem visible. A rule
    without a number is a rule nobody applies.
    """
    cost = measure_skill(skill_dir)
    if cost.index_tokens == 0 and cost.load_tokens == 0:
        return ""
    lines = [
        "## Cost",
        "",
        "| tier | used | budget | status |",
        "|---|---|---|---|",
    ]
    for tier, used, budget, status in cost.as_report_rows():
        budget_s = f"~{budget}" if budget else "unlimited"
        lines.append(f"| {tier} | {used} tok | {budget_s} | {status} |")
    lines.append("")
    if cost.index_over_budget:
        lines.append(
            f"index tier is {cost.index_tokens - cost.index_budget} tokens over "
            f"budget — it is paid by every session whether or not this skill is "
            f"invoked, and it stacks across the whole installed portfolio."
        )
    if cost.load_over_budget:
        lines.append(
            f"load tier is {cost.load_tokens - cost.load_budget} tokens over "
            f"budget — paid on every trigger. Move the heavy detail into "
            f"references/ and state the read condition in the body."
        )
    if cost.files_breakdown:
        lines.append("")
        lines.append("Files tier (unlimited, paid only when read):")
        for rel, n in sorted(cost.files_breakdown.items(), key=lambda kv: -kv[1])[:12]:
            lines.append(f"- `{rel}` — {n} tok")
    lines.append("")
    return "\n".join(lines)


def _change_section(skill_dir: Path, candidate: Path | None = None) -> str:
    """Render the before/after delta of the candidate.

    This is what the real baseline buys: the report can now say WHAT
    changed, not just whether a gate passed. With `baseline = candidate`
    (the pre-P0 placeholder) there was no before to compare against, so
    a run could report "accept" without anyone knowing what it accepted.

    v0.3: the candidate may be an external file (`--candidate`), so the
    diff compares the pre-run snapshot against THAT file, not against
    the target's own SKILL.md.
    """
    snap = read_snapshot(skill_dir)
    cur = candidate if candidate is not None else (skill_dir / "SKILL.md")
    if snap is None or not cur.is_file():
        return ""
    try:
        before = snap.read_text(encoding="utf-8")
        after = cur.read_text(encoding="utf-8")
    except OSError:
        return ""
    delta = diff_bodies(before, after)
    if not delta["changed"]:
        return ""
    lines = [
        "## Change",
        "",
        f"Candidate vs the pre-run snapshot: "
        f"**+{delta['added']} / -{delta['removed']}** lines.",
        "",
    ]
    if delta["lines"]:
        lines.append("```diff")
        lines.extend(delta["lines"])
        lines.append("```")
        lines.append("")
    return "\n".join(lines)


def _candidate_warnings(candidate: Path) -> list[str]:
    """Frontmatter + body warnings for the CANDIDATE (non-blocking).

    The target's own warnings live in `AuditReport.evidence`, but they were
    never printed anywhere: a skill could violate six principles and the
    report would say nothing. The same checks are applied to the candidate
    so the report names what is still non-conforming.
    """
    try:
        fm = load_frontmatter(candidate)
    except (OSError, FrontmatterError):
        return []
    return [
        *validate_skill_frontmatter(fm),
        *validate_skill_body(candidate, fm),
    ]


def _materialize(
    skill_dir: Path,
    verdict: bool,
    root_cause: str,
    *,
    managed: bool = False,
    candidate: Path | None = None,
    evidence: list[str] | None = None,
    violations: list[str] | None = None,
) -> Path:
    out = skill_dir / "audit-report.md"
    gotchas = _suggested_gotchas(root_cause)
    body = (
        f"# skill-forge audit\n\n"
        f"root_cause: {root_cause}\n"
        f"verdict: {'accept' if verdict else 'refuse'}\n"
    )
    findings: list[str] = []
    for e in (evidence or []):
        findings.append(f"[target] {e}")
    if candidate is not None and candidate.is_file():
        for w in _candidate_warnings(candidate):
            findings.append(f"[candidate] {w}")
    for v in (violations or []):
        findings.append(f"[gate] {v}")
    if findings:
        body += "\n## Findings\n\n" + "\n".join(f"- {f}" for f in findings) + "\n"
    if gotchas:
        # Markdown bullet list — each line is directly copy-pasteable into
        # the target skill's Red Flags / Anti-Patterns section.
        bullets = "\n".join(f"- {g}" for g in gotchas)
        body += f"\n## Suggested gotchas\n\n{bullets}\n"
    cost = _cost_section(skill_dir)
    if cost:
        body += f"\n{cost}\n"
    change = _change_section(skill_dir, candidate)
    if change:
        body += f"\n{change}\n"
    out.write_text(body, encoding="utf-8")
    if verdict and not managed and candidate is not None and candidate.exists():
        # v2-T5: for a local working copy on accept, the candidate SKILL.md
        # content is written to best.md verbatim. SKILL.md is NOT overwritten
        # — the user compares and merges manually. best.md is the "desired
        # overwrite" target that replaces v1's destructive in-place write.
        best = skill_dir / "best.md"
        best.write_text(candidate.read_text(encoding="utf-8"), encoding="utf-8")
        return best  # newest written path, for the phase-5 marker
    if managed and verdict:
        # v2-T4: managed installs are read-only from skill-forge's perspective.
        # Write the proposed SKILL.md content to proposed.md (caller-side, for
        # human review before merge); never write to the installed SKILL.md.
        proposed = skill_dir / "proposed.md"
        # The proposed content is the candidate when there is one, because
        # the rewrite phase produced it; otherwise the verdict + root_cause
        # note. Either way the installed SKILL.md is never touched.
        if candidate is not None and candidate.exists():
            proposed.write_text(candidate.read_text(encoding="utf-8"), encoding="utf-8")
        else:
            proposed.write_text(
                f"# Proposed changes for managed skill at {skill_dir}\n\n"
                f"audit root_cause: {root_cause}\nverdict: {'accept' if verdict else 'refuse'}\n\n"
                f"(See audit-report.md for the full audit summary.)\n",
                encoding="utf-8",
            )
        return proposed  # newest written path, for the phase-5 marker
    return out

def _run_author(args, skill_dir: Path) -> int:
    """The WRITE lane: author a new skill from a spec.

    Reports the measured cost of what it just produced, so the author
    is held to the same standard as an audited skill.
    """
    try:
        spec = load_spec(args.spec)
    except (OSError, ValueError) as e:
        print(f"error: invalid spec {args.spec}: {e}", file=sys.stderr)
        return 2
    try:
        result = author_skill(spec, skill_dir)
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    for w in result.warnings:
        print(f"[WARN] {w}", file=sys.stderr)
    c = result.cost
    _emit(0, "author", f"wrote {result.skill_md_path.name} "
                      f"index={c.index_tokens}tok load={c.load_tokens}tok "
                      f"files={c.files_tokens}tok")
    for rel in result.written:
        _emit(1, "write", rel)
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="skill-forge")
    p.add_argument("--skill", required=True, type=Path)
    p.add_argument("--scope", required=True, choices=["create", "improve", "audit-only", "retire"])
    p.add_argument("--benchmark", type=Path, default=None)
    p.add_argument("--spot-check", type=int, default=0,
                   help="Declare that a human spot check was performed.")
    p.add_argument("--spot-verdict", choices=["accept", "reject"], default=None,
                   help="The human spot check's verdict. Without it the spot "
                        "judge is SKIPPED, never assumed to be an accept.")
    # v2-T8: held-out task count is threaded into bootstrap_benchmark as
    # n_tasks. The benchmark must be big enough to judge against, so the
    # CLI surfaces the constraint up front instead of generating an
    # unusable benchmark.
    p.add_argument("--held-out", type=int, default=None,
                   help="Number of held-out tasks (refuses if <5).")
    # v0.3: the candidate the gate judges. Either a path to a rewritten
    # SKILL.md, or absent — in which case the target's own SKILL.md is
    # the candidate and the pre-run snapshot is the baseline.
    p.add_argument("--candidate", type=Path, default=None,
                   help="Path to the rewritten SKILL.md to judge "
                        "(default: the target's own SKILL.md).")
    # P0-2: the rubric judge. The judge must be a DIFFERENT source from
    # whoever authored the candidate, so the model is named explicitly and
    # echoed in the Phase 4 marker. Omit --rubric-model to keep the
    # rubric skipped (RULING-1: absent rubric != failure).
    p.add_argument("--rubric-model", default=None,
                   help="Model that judges the candidate (e.g. minimax/MiniMax-M3, "
                        "or 'auto'/'host' for the host app's configured defaultModel). "
                        "Omit to skip the rubric entirely (RULING-1).")
    p.add_argument("--rubric-script", type=Path, default=None,
                   help="llm-call script that performs the judge call "
                        "(default: auto-discover the llm-call skill).")
    p.add_argument("--rubric-timeout", type=int, default=180,
                   help="Seconds the judge may take before it is treated as errored.")
    p.add_argument("--rubric-transport", choices=["auto", "host", "http", "script"],
                   default="auto",
                   help="How the judge is reached: 'host' uses the invoking app's "
                        "configured model (MiniMax Code config.yaml), 'http' uses "
                        "the ambient Anthropic-compatible endpoint, 'script' uses "
                        "the llm-call script, 'auto' tries host then http then script.")
    p.add_argument("--rubric-config", type=Path, default=None,
                   help="Explicit host config.yaml for the 'host' transport "
                        "(default: auto-discover the active MiniMax Code data dir).")
    # P1: the WRITE lane. --scope create with a spec authors a NEW skill
    # with skill-forge's own author, which applies the token rubric and
    # the progressive-disclosure structure at generation time. This is
    # the lane that replaces Anthropic's skill-creator for authoring.
    p.add_argument("--spec", type=Path, default=None,
                   help="Author spec (JSON) for --scope create: name, description, "
                        "triggers, intent, gotchas, references, assets, scripts.")
    args = p.parse_args(argv)
    # v2-T8: early guard, before the skill_dir existence check and before any
    # phase runs — the pipeline is never entered for N<5.
    if args.held_out is not None and args.held_out < 5:
        print(
            f"[FATAL] --held-out must be >= 5 (a benchmark smaller than 5 "
            f"rows cannot be judged); got {args.held_out}",
            file=sys.stderr,
        )
        return 2  # refuse, per v1's refuse code; race stays 3 (Default Decision #3)
    skill_dir: Path = args.skill
    # P1: the WRITE lane short-circuits the audit/judge pipeline. A new
    # skill has nothing to audit, and the author's own output IS the
    # deliverable. The rubric is applied at generation time, so the
    # result comes out inside the budgets rather than being reported
    # as over-budget afterwards.
    if args.scope == "create" and args.spec is not None:
        return _run_author(args, skill_dir)
    if not skill_dir.exists():
        print(f"error: {skill_dir} does not exist", file=sys.stderr)
        return 2
    managed = is_managed(skill_dir)  # v0.3: computed once, reused by _materialize
    report = audit(skill_dir)
    # P0: the cost axis starts at Phase 0. The index tier is the one that
    # is paid by every session whether or not the skill is invoked, so
    # the number belongs in the first marker, not only in the report.
    _cost = measure_skill(skill_dir)
    # P0: capture the BEFORE state, before the rewrite phase can touch the
    # skill. This is the real baseline: the rubric compares the candidate
    # against this snapshot, not against itself (the pre-P0 placeholder
    # was `baseline = candidate`, so the judge compared the candidate to
    # its own reflection and no before/after was measurable).
    _snapshot = snapshot_skill(skill_dir)
    _emit(0, "audit", f"root_cause={report.root_cause} scope={report.recommend_scope} "
                      f"index={_cost.index_tokens}tok load={_cost.load_tokens}tok")
    if args.scope != report.recommend_scope and report.confidence >= 0.85 and report.root_cause != "missing":
        print(f"warning: requested scope '{args.scope}' differs from recommended '{report.recommend_scope}'", file=sys.stderr)
    _emit(1, "scope", f"user chose {args.scope}")
    # v2-T8: --held-out threads n_tasks through to the bootstrap generator;
    # bootstrap's own n_tasks=15 default is preserved when the flag is absent.
    n_tasks = args.held_out if args.held_out is not None else 15
    # v2-T8 M-3: an explicit --benchmark short-circuits the bootstrap call, so
    # n_tasks (and therefore --held-out) is silently discarded. Warn instead of
    # dropping the user's intent on the floor.
    if args.benchmark is not None and args.held_out is not None:
        print(
            f"[WARN] --held-out {args.held_out} ignored: "
            f"--benchmark <{args.benchmark}> takes precedence (no bootstrap run)",
            file=sys.stderr,
        )
    bench = args.benchmark or bootstrap_benchmark(skill_dir, report, n_tasks=n_tasks)
    _emit(2, "bootstrap", f"benchmark={bench}")
    # v0.3: the rewrite gate. There is no external process behind this any
    # more — the caller (the agent) rewrites the skill, and skill-forge
    # decides whether the rewrite is worth shipping. route() is a pure
    # decision function and never raises, but the guard stays: a lane
    # change must not be able to take the pipeline down.
    try:
        rresult = route(
            skill_dir, args.scope, report,
            candidate=args.candidate,
        )
    except (OSError, subprocess.SubprocessError) as e:
        rresult = RouteResult("diagnose-only", 2, str(e), degraded=True)
    _emit(3, "rewrite", f"lane={rresult.forwarded_to} degraded={rresult.degraded} reason={rresult.reason or '—'}")
    if rresult.stdout:
        print(f"[phase 3] rewrite: {rresult.stdout}")
    # v0.3: the candidate is the file the gate judges. --candidate points
    # at a rewritten copy; without it the target's own SKILL.md is the
    # candidate (i.e. "judge what is there now").
    candidate = args.candidate if args.candidate is not None else (skill_dir / "SKILL.md")
    if not candidate.exists():
        print(
            f"error: candidate {candidate} does not exist",
            file=sys.stderr,
        )
        return 2
    # P0: a REAL baseline. The pre-run snapshot of SKILL.md, so the rubric
    # compares the candidate against what it was BEFORE this run. The old
    # `baseline = candidate` placeholder meant Phase 4 compared the
    # candidate with itself — no before/after was measurable, and
    # best.md had nothing to diff against. When no snapshot exists (no
    # SKILL.md, or a malformed one) we fall back to the candidate so the
    # pipeline still runs; the report then shows no Change section.
    baseline = _snapshot if (_snapshot and _snapshot.exists()) else candidate
    # v1 wires no rubric; RULING-8: rubric state is derived from llm_call at the call
    # site, never inferred from v.llm_score (0.0 both when skipped and when clamped).
    # P0-2: when --rubric-model is given, a real judge is wired in. The judge
    # is a different source from the candidate's author, so the model is named
    # in the Phase 4 marker. A judge that ERRORS is reported, not hidden, and
    # is treated as skipped rather than as a "no".
    llm_call = None
    rubric_errors: list[str] = []
    judge_model = args.rubric_model
    want_judge = bool(args.rubric_model) or args.rubric_transport == "host"
    if want_judge:
        host_model = None if args.rubric_model in (None, "", "auto", "host", "default") else args.rubric_model
        if args.rubric_transport in ("auto", "host"):
            host = make_host_judge_call(
                model=host_model, config_path=args.rubric_config,
                timeout=args.rubric_timeout,
            )
            if host is not None:
                llm_call, judge_spec = host
                judge_model = judge_spec.model_ref
        if llm_call is None and host_model and args.rubric_transport in ("auto", "http"):
            llm_call = http_channel_from_env(host_model)
        if llm_call is None and host_model and args.rubric_transport in ("auto", "script"):
            rubric_script = args.rubric_script or discover_rubric_script()
            llm_call = make_llm_call(
                model=host_model, script=rubric_script, timeout=args.rubric_timeout,
            )
        if llm_call is None:
            print(
                f"[WARN] rubric judge requested ({judge_model or 'host default'}) but no judge "
                f"channel is available; the rubric will be skipped",
                file=sys.stderr,
            )
    # The third judge is the HUMAN's spot check. It used to be faked as
    # {"verdict": True} whenever --spot-check was passed -- the gate
    # rubber-stamped a judge that never looked at anything. A verdict must
    # now be supplied explicitly; without one the spot judge is skipped.
    if args.spot_check and args.spot_verdict is None:
        print(
            "[WARN] --spot-check was declared but no --spot-verdict was given; "
            "the spot judge is SKIPPED, not assumed to be an accept",
            file=sys.stderr,
        )
    spot_input = (
        None if args.spot_verdict is None
        else {"verdict": args.spot_verdict == "accept"}
    )
    v = judge(candidate, baseline, report, llm_call=llm_call,
              spot_input=spot_input, benchmark=bench,
              on_rubric_error=rubric_errors.append)
    for err in rubric_errors:
        print(
            f"[WARN] rubric judge errored ({err}); treating the rubric as "
            f"skipped, not failed",
            file=sys.stderr,
        )
    if llm_call is None or rubric_errors:
        rubric = "rubric-skipped"
    else:
        rubric = f"llm={v.llm_score:.2f}@{judge_model}"
    _emit(4, "verify", f"det={v.deterministic_pass} {rubric} spot={v.spot_accepted} "
                       f"violations={len(v.violations)} accept={v.accept}")
    if v.accept and llm_call is None and not rubric_errors:
        print(
            "[WARN] accepted on the deterministic trace + core principles only; "
            "the LLM rubric was skipped, so quality was NOT independently verified",
            file=sys.stderr,
        )
    # v2-T5: SHA-baseline race check before materialize. If SKILL.md drifted
    # since the last successful run, a managed install is refused outright
    # (exit 3, EEXIT_RACE — distinct from the refuse exit 2) and a
    # local working copy warns and proceeds to best.md.
    if v.accept:
        # The race check asks "did the TARGET's SKILL.md change since the last
        # successful run?" -- so it hashes the target, not the candidate.
        # Hashing the candidate made every --candidate run look like a drift
        # (the candidate is a different file each time) and produced a false
        # "SKILL.md has drifted" warning.
        target_md = skill_dir / "SKILL.md"
        current_sha = (
            content_hash(target_md.read_text(encoding="utf-8"))
            if target_md.exists() else ""
        )
        if race(skill_dir, current_sha):
            if managed:
                print(
                    "[FATAL] skill_dir SKILL.md has drifted since the last skill-forge "
                    "run (race condition); refusing to overwrite the managed install",
                    file=sys.stderr,
                )
                return 3  # EEXIT_RACE per Default Decision #3
            print(
                "[WARN] skill_dir SKILL.md has drifted since the last skill-forge "
                "run; writing best.md to capture the new state, not overwriting",
                file=sys.stderr,
            )
    materialize_path = _materialize(
        skill_dir, v.accept, report.root_cause, managed=managed, candidate=candidate,
        evidence=report.evidence, violations=v.violations,
    )
    _emit(5, "materialize", f"wrote {materialize_path.name}")
    # v2-T5: pin the baseline on success only. A refuse (rc=2) must not pin a
    # SHA — otherwise a refuse would lock the skill out of future improvement.
    if v.accept:
        write_baseline(skill_dir, current_sha)
    # The snapshot has served its purpose: it was the before state for
    # this run's comparison and the report's Change section. Leaving it
    # behind would make the NEXT run's snapshot a no-op (snapshot_skill
    # refuses to overwrite), so the next run would compare against a
    # two-runs-old state.
    clear_snapshot(skill_dir)
    return 0 if v.accept else 2

if __name__ == "__main__":
    raise SystemExit(main())
