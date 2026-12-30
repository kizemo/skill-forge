"""Phase 3: the routing decision — which lane this run takes.

**v0.3 (2026-12-30): the gbrain forward is GONE.**

The v0.2 pipeline shelled out to `gbrain skillopt` to produce an improved
SKILL.md. That made an EXTERNAL BRAIN — a separate CLI, a separate brain
database, a separate install, a separate config file — a hard dependency of
a skill whose entire purpose is to make skills better. On a host without
gbrain the pipeline failed at Phase 3 and the skill was unusable; on a host
with a BROKEN gbrain (the common case: a leftover `gbrain.exe` whose npm
package was removed) the failure was worse, because the subprocess exit
code was read as a verdict.

The rewrite is now done by the CALLING AGENT. skill-forge is a recipe for
an agent, and the agent IS the model — skill-forge's job is to supply the
contract around that rewrite, not to outsource it:

  - the diagnosis (Phase 0) and the root cause,
  - the benchmark the rewrite must satisfy (Phase 2),
  - the BEFORE state, so "did this get better?" is measurable (snapshot),
  - the three-judge gate that decides accept vs refuse (Phase 4),
  - the materialized deliverable: best.md / proposed.md (Phase 5).

No subprocess, no external brain, no brain config. A run that cannot
produce a candidate says so plainly instead of half-failing.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from scripts.audit import AuditReport
from scripts._lib.bundle import is_managed

Target = Literal["rewrite", "diagnose-only"]


@dataclass
class RouteResult:
    """Which lane the run took, and why.

    `forwarded_to` is the LANE, not an external program. There is no
    subprocess behind it any more, so there is no exit code to read from
    a third party: `exit_code` is skill-forge's own verdict about the
    lane (0 = the lane was taken normally).
    """

    forwarded_to: Target
    exit_code: int
    stdout: str
    degraded: bool = False
    # Machine-readable lane cause. Kept for compatibility with callers
    # that branch on the reason string.
    reason: str | None = None


def route(
    skill_dir: Path,
    scope: str,
    report: AuditReport,
    *,
    candidate: Path | None = None,
) -> RouteResult:
    """Decide the lane for this run. Never raises, never runs a subprocess.

    Lanes:
      - ``rewrite``    — the agent rewrites the skill; skill-forge judges it.
      - ``diagnose-only`` — nothing may be changed; the run reports.
    """
    if scope == "retire":
        return RouteResult(
            "diagnose-only", 0,
            "retire: no rewrite, no change to the target skill",
            degraded=True, reason="retire-scope",
        )
    # Managed-install safety: a skill that a HOST installed (a marketplace
    # plugin, a host-managed skills directory) is not ours to rewrite in
    # place. We still diagnose it, and Phase 5 writes proposed.md instead
    # of best.md. This replaces the v0.2 check that keyed on gbrain's
    # ~/.gbrain/install.json — the property we actually wanted is
    # "is this install managed by someone else", and that question does not
    # need a brain to answer.
    if is_managed(skill_dir):
        return RouteResult(
            "diagnose-only", 0,
            f"[managed-install-safety] {skill_dir} is a host-managed install; "
            "diagnosing only, changes land in proposed.md",
            degraded=True, reason="managed-install-safety",
        )
    if scope == "audit-only":
        return RouteResult(
            "diagnose-only", 0,
            "audit-only: no rewrite requested",
            degraded=True, reason="audit-only-scope",
        )
    if scope == "create":
        # The v0.2 lane forwarded to Anthropic's skill-creator script. That
        # script is no longer vendored, and the package ships a better
        # authoring lane anyway (scripts/author.py applies the token rubric
        # AT GENERATION TIME). Creating is therefore a separate entry
        # point: `skill-forge --scope create --spec <file.json>`.
        return RouteResult(
            "diagnose-only", 0,
            "create: author directly with `--scope create --spec <file.json>`; "
            "the authoring lane applies the token rubric at generation time",
            degraded=True, reason="create-uses-author-lane",
        )
    if scope == "improve":
        if candidate is not None:
            return RouteResult(
                "rewrite", 0,
                f"rewrite: candidate supplied at {candidate}",
            )
        return RouteResult(
            "rewrite", 0,
            "rewrite: rewrite SKILL.md in place (or pass --candidate <file>); "
            "the pre-run snapshot is the baseline the gate compares against",
        )
    return RouteResult(
        "diagnose-only", 0,
        f"unknown scope {scope!r}; diagnosing only",
        degraded=True, reason="unknown-scope",
    )
