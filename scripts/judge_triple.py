"""Phase 4: three-judge gate. Deterministic + LLM rubric + user spot-check.

When llm_call is None the rubric gate is SKIPPED (RULING-1 in
.superpowers/sdd/plans/2026-10-14-skill-forge/progress.md), not defaulted
to a passive 0.5. Absent != failure.
"""
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Callable
from scripts._lib.frontmatter import load, body_of, FrontmatterError, has_routing_prefix
from scripts._lib.llm_channel import RubricError
from scripts.audit import AuditReport

# P0-2: the rubric prompt must carry the candidate and baseline BODIES.
# v2-T2 (RULING-8 part 2) deliberately passed only the paths, on the
# theory that the downstream llm_call would read the files itself. That
# works only for a judge with filesystem access — a remote model sees
# two paths and nothing else, and scores nothing. P0-2 supersedes that
# decision: the bodies travel in the prompt, so any judge that can read
# text can judge.
RUBRIC_TEMPLATE = """You are an independent reviewer of Agent Skills.
Compare the CANDIDATE against the BASELINE and score how much better the
CANDIDATE is, from 0.0 to 1.0.

JUDGE PRINCIPLES, NOT LENGTH. A longer body is NOT a better skill. Extra
explanatory prose, "default behavior" notes, navigation pointers to other
docs and tutorial sentences are a TAX paid by every user on every session
("each skill is a tax"). The Pascal test applies: for every sentence ask
"would the agent fail without this?" If no, the sentence is dead weight
and the SHORTER body wins. Length alone is NEVER a reason to score a
candidate higher; deleting dead weight is an improvement.

Score the candidate on:
- Routing clarity: does the description start with "Use when ..." or
  "Load when ...", stay under 50 words, and name the user's intent?
- Hero-query routing: does the description + triggers match the POSITIVE
  queries and stay silent on the NEGATIVE / NEIGHBOR queries in the
  HERO QUERIES / BENCHMARK block below?
- Information density: is every sentence a decision signal or a constraint
  (phases, gotchas, red flags, verification) rather than filler? Does the
  body carry gotchas (Common Rationalizations / Red Flags / Anti-Patterns)?
- Placeholders: is it free of unresolved TODO / TBD?

Score 1.0 only when the candidate is clearly better on these points.
Score below 0.5 only when the candidate is genuinely worse.

Reply with ONLY a single number between 0.0 and 1.0. No explanation.
{benchmark_block}
--- BASELINE ({baseline_path}) ---
{baseline_body}

--- CANDIDATE ({candidate_path}) ---
{candidate_body}
"""

# Each body is capped so the prompt stays inside the OS command-line
# limit on Windows (32,767 chars) and inside a sane token budget.
DEFAULT_BODY_LIMIT = 12_000
BENCHMARK_ROW_LIMIT = 20


@dataclass
class TripleVerdict:
    deterministic_pass: bool
    llm_score: float
    spot_accepted: bool | None
    accept: bool
    # Core principle violations of the CANDIDATE (gate-blocking). Empty means
    # the candidate conforms to the rubric's core rules.
    violations: list[str] = field(default_factory=list)


def _read_for_rubric(path: Path, limit: int) -> str:
    """Read a SKILL.md body for the rubric prompt, truncated to `limit`."""
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return "(unreadable)"
    if len(text) > limit:
        return text[:limit] + f"\n... [truncated; {len(text)} chars total]"
    return text


def _read_benchmark(path: Path | None, limit: int = BENCHMARK_ROW_LIMIT) -> list[dict]:
    """Read up to `limit` JSONL benchmark rows. Unreadable -> []."""
    if path is None:
        return []
    try:
        raw = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    rows: list[dict] = []
    for line in raw.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            obj = json.loads(line)
        except ValueError:
            continue
        if isinstance(obj, dict) and isinstance(obj.get("task"), str):
            rows.append(obj)
            if len(rows) >= limit:
                break
    return rows


def _render_benchmark(rows: list[dict]) -> str:
    if not rows:
        return ""
    lines = ["", "HERO QUERIES / BENCHMARK (routing eval set; the candidate's "
             "description + triggers must get these right):"]
    for row in rows:
        kind = row.get("kind") or "task"
        expected = row.get("expected")
        label = f"{kind} → {expected}" if expected else kind
        task = " ".join(str(row.get("task", "")).split())
        lines.append(f"- [{label}] {task}")
    lines.append("")
    return "\n".join(lines)


def rubric_prompt(candidate: Path, baseline: Path, *,
                  limit: int = DEFAULT_BODY_LIMIT,
                  benchmark: Path | None = None) -> str:
    """Build the rubric prompt: candidate + baseline bodies + hero queries."""
    benchmark_block = _render_benchmark(_read_benchmark(benchmark))
    return RUBRIC_TEMPLATE.format(
        candidate_path=candidate,
        baseline_path=baseline,
        candidate_body=_read_for_rubric(candidate, limit),
        baseline_body=_read_for_rubric(baseline, limit),
        benchmark_block=benchmark_block,
    )

def _deterministic_trace(path: Path) -> bool:
    try:
        fm = load(path)
    except FrontmatterError:
        return False
    name = fm.get("name")
    desc = fm.get("description", "")
    if not isinstance(name, str) or not name:
        return False
    # v2-T2 (RULING-8 v2 item 1): a non-string `description` (e.g. a YAML
    # list) would raise AttributeError on .lower(). A gate must never raise;
    # refuse instead. Same total-gate guarantee as the v2-T1 try/except
    # around body_of() below — see review-v2-task-1.md § 7 carry-forward #3.
    if not has_routing_prefix(desc):
        return False
    # body_of() re-uses the load() fence rule (v2-T1). A gate must never
    # raise, so any structural error degrades to False just like load() does.
    try:
        body = body_of(path)
    except FrontmatterError:
        return False
    if "TODO" in body or "TBD" in body:
        return False
    return True

# The rubric's CORE rules -- requirements, not preferences. Each is
# mechanically checkable and free of false positives, so a violation
# blocks acceptance instead of merely warning.
DESCRIPTION_WORD_CAP = 50
# A body shorter than this cannot hold a section; the audit reports it as
# "body under 60 chars" instead (root_cause=prompt).
_GOTCHA_MIN_BODY = 120
_GOTCHA_HEADING_RE = re.compile(r"^#{1,6}\s*(.+)$", re.MULTILINE)
_GOTCHA_HEADINGS = (
    "gotcha", "pitfall", "red flag", "anti-pattern", "anti pattern",
    "rationaliz", "when it fails", "failure", "trap", "caveat",
)


def core_violations(path: Path) -> list[str]:
    """Return the candidate's CORE principle violations (empty = conforms).

    Core = a routing-trigger description, a description inside the 50-word
    cap, a gotchas-style section, and no unresolved placeholder. These are
    the rules the rubric states as requirements; everything else the
    validator reports stays a warning (suboptimal, not broken).
    """
    out: list[str] = []
    try:
        fm = load(path)
        body = body_of(path)
    except FrontmatterError as e:
        return [f"SKILL.md could not be parsed: {e}"]
    desc = fm.get("description", "")
    if not has_routing_prefix(desc):
        out.append("description does not start with 'Use when'/'Load when'")
    if isinstance(desc, str):
        words = len(desc.split())
        if words > DESCRIPTION_WORD_CAP:
            out.append(f"description is {words} words (cap is {DESCRIPTION_WORD_CAP})")
    if "TODO" in body or "TBD" in body:
        out.append("body still contains an unresolved TODO/TBD placeholder")
    if len(body.strip()) >= _GOTCHA_MIN_BODY:
        headings = [h.strip().lower() for h in _GOTCHA_HEADING_RE.findall(body)]
        if not any(any(k in h for k in _GOTCHA_HEADINGS) for h in headings):
            out.append(
                "body has no Gotchas / Common pitfalls section — add one, or "
                "state the read condition for the file that holds it"
            )
    return out


def judge(candidate: Path, baseline: Path, report: AuditReport, *,
          llm_call: Callable[[str], float] | None = None,
          spot_input: dict | None = None,
          benchmark: Path | None = None,
          on_rubric_error: Callable[[str], None] | None = None) -> TripleVerdict:
    """Run the three gates.

    RULING-1: `llm_call is None` means the rubric is SKIPPED, not failed.

    P0-2: a rubric that is configured but ERRORS (network, auth, an
    unreadable answer) is an infrastructure failure, not a quality
    verdict. It is reported through `on_rubric_error` and the rubric is
    skipped — it must not become a score of 0.0, because 0.0 reads as
    "the judge said no". Without a sink there is nowhere to report the
    error, so it propagates rather than vanishing.

    v0.3.3: `benchmark` (the Phase 2 hero-query JSONL) is rendered into
    the rubric prompt so the judge scores routing against the hero set.
    """
    det = _deterministic_trace(candidate)
    violations = core_violations(candidate)
    if llm_call is None:
        llm_score = 0.0  # RULING-1: rubric absent → score 0, gate SKIPPED
        rubric_pass = True
    else:
        # P0-2: the prompt carries the candidate and baseline BODIES (not
        # just their paths), so a judge without filesystem access can still
        # compare the two skills. v2-T2 (RULING-8 v2 item 2) deliberately
        # passed paths only, on the theory that the llm_call would read the
        # files itself — true only for an in-process judge. P0-2 supersedes
        # that: any judge that can read text can judge.
        prompt = rubric_prompt(candidate, baseline, benchmark=benchmark)
        try:
            raw = llm_call(prompt)
        except RubricError as e:
            if on_rubric_error is None:
                raise
            on_rubric_error(str(e))
            llm_score = 0.0
            rubric_pass = True  # skipped, not failed
        else:
            llm_score = max(0.0, min(1.0, raw))
            rubric_pass = llm_score >= 0.6
    if spot_input is None:
        spot = None
    else:
        spot = bool(spot_input.get("verdict"))
    accept = det and not violations and rubric_pass and (spot is not False)
    return TripleVerdict(det, llm_score, spot, accept, violations)
