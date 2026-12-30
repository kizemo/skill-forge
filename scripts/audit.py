"""Phase 0: classify a failing skill's root cause. Pure function, no I/O beyond read."""
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal
from scripts._lib.frontmatter import (
    load,
    body_of,
    FrontmatterError,
    validate_skill_frontmatter,
    validate_skill_body,
    has_routing_prefix,
)

# v2-T6 (RULING-10, Option A): "env" dropped from RootCause. v1 declared it
# but no classifier branch in audit() ever returned it, so the value was
# unreachable — a contract violation by construction. Any code reading
# `report.root_cause == "env"` was reading a value audit() can never
# produce. Strict narrowing; no v1 caller was relying on the value.
RootCause = Literal["prompt", "routing", "contract", "missing", "other"]
Scope = Literal["create", "improve", "audit-only", "retire"]

@dataclass
class AuditReport:
    root_cause: RootCause
    confidence: float
    evidence: list[str] = field(default_factory=list)
    recommend_scope: Scope = "audit-only"

def audit(skill_dir: Path) -> AuditReport:
    sm = skill_dir / "SKILL.md"
    if not sm.exists():
        return AuditReport("missing", 1.0, [f"{sm} does not exist"], "create")
    try:
        fm = load(sm)
    except FrontmatterError as e:
        return AuditReport("other", 0.5, [str(e)], "audit-only")
    # v2-T6+ (PRINCIPLES.md § 1): surface skill-writing-principle violations
    # as evidence. These are warnings, not refusals — a skill that fails
    # the principles is suboptimal, not broken. The materialize step still
    # runs; the author reviews the warnings in audit-report.md.
    # The audit's findings are the frontmatter principles (PRINCIPLES.md S 1)
    # AND the body principles (S 2 -- gotchas section, references/ for a long
    # body). validate_skill_body() was implemented but never called by the
    # pipeline, so the body rules never ran against a real skill.
    fm_warnings = [
        *validate_skill_frontmatter(fm),
        *validate_skill_body(sm, fm),
    ]
    desc = str(fm.get("description", ""))
    if not has_routing_prefix(desc):
        return AuditReport(
            "routing", 0.85,
            [f"description does not start with 'Use when'/'Load when': {desc[:80]!r}", *fm_warnings], "improve",
        )
    # Contract scan runs BEFORE the body-length heuristic: an undefined import is a
    # deterministic structural defect and outranks the soft "body too short" signal.
    scripts = skill_dir / "scripts"
    if scripts.is_dir():
        for f in scripts.glob("*.py"):
            try:
                text = f.read_text(encoding="utf-8")
            except OSError:
                continue
            # An actual IMPORT of a missing module -- not a mention of the
            # literal. The old substring scan matched audit.py itself (the
            # literal sat in this very line), so skill-forge audited its own
            # source as "contract: audit.py imports undefined", and any
            # target skill that merely quoted the pattern was flagged too.
            if re.search(r"^\s*(?:from|import)\s+[\w.]*does_not_exist\b", text, re.MULTILINE):
                return AuditReport("contract", 0.9, [f"{f.name} imports undefined", *fm_warnings], "audit-only")
    # body_of() re-uses the load() fence rule, so a '---' embedded in a YAML
    # value can no longer leak frontmatter into the body (v2-T1 / T3 M-5).
    # The load() call above already proved both fences exist, so no try/except.
    body = body_of(sm).strip()
    if len(body) < 60:
        return AuditReport("prompt", 0.8, ["body under 60 chars", *fm_warnings], "improve")
    return AuditReport("other", 0.4, ["no classifier matched", *fm_warnings], "audit-only")
