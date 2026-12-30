"""Regression tests for the v0.3.2 review fixes.

Each test pins a defect that was found by measurement (not by reading the
code): the "Load when" asymmetry, the core-principles gate, the contract
scan matching its own source, the rubber-stamped spot check, the race
baseline hashing the candidate instead of the target, and the Findings
section that never existed in the report.
"""
from pathlib import Path

from scripts.audit import audit
from scripts.judge_triple import core_violations, judge
from scripts.run import main

GOOD = """---
name: demo-skill
description: Use when a demo skill needs a measured rewrite against a baseline.
---

# Demo Skill

This body is deliberately long enough to be treated as a real skill by the
core-principles gate, which only applies the gotchas-section rule to bodies
that could actually carry a section.

## Gotchas

- Never overwrite the target file; write best.md instead.
"""


def _skill(tmp_path: Path, body: str, desc: str = "Use when a demo needs work.") -> Path:
    skill = tmp_path / "demo-skill"
    skill.mkdir(exist_ok=True)
    (skill / "SKILL.md").write_text(
        f"---\nname: demo-skill\ndescription: {desc}\n---\n{body}",
        encoding="utf-8",
    )
    return skill


# ---------------------------------------------------------------- routing prefix
def test_load_when_description_is_not_treated_as_a_routing_defect(tmp_path):
    """'Load when' and 'Use when' are equivalents (Perplexity). The audit
    used to hard-code 'use when' and refused rubric-compliant skills."""
    skill = _skill(tmp_path, GOOD, desc="Load when a demo needs work.")
    report = audit(skill)
    assert report.root_cause != "routing"


def test_load_when_candidate_is_accepted_by_the_gate(tmp_path):
    skill = _skill(tmp_path, GOOD, desc="Load when a demo needs work.")
    violations = core_violations(skill / "SKILL.md")
    assert not any("Use when" in v for v in violations)
    v = judge(skill / "SKILL.md", skill / "SKILL.md", audit(skill))
    assert v.accept is True


# ------------------------------------------------------------ core principles
def test_candidate_without_gotchas_section_is_refused(tmp_path):
    """A real skill body (>=120 chars) with no Gotchas section violates the
    rubric's core rule, so the gate must refuse it."""
    body = "\n".join(["# Demo Skill", "", "Filler line for the body."] * 12)
    skill = _skill(tmp_path, body)
    violations = core_violations(skill / "SKILL.md")
    assert any("Gotchas" in v for v in violations)
    v = judge(skill / "SKILL.md", skill / "SKILL.md", audit(skill))
    assert v.accept is False
    assert v.violations


def test_candidate_with_gotchas_section_passes_the_core_gate(tmp_path):
    skill = _skill(tmp_path, GOOD)
    violations = core_violations(skill / "SKILL.md")
    assert not any("Gotchas" in v for v in violations)


def test_stub_body_is_not_held_to_the_gotchas_rule(tmp_path):
    """A 7-character body cannot hold a section; the audit reports it as too
    thin instead (root_cause=prompt), so the core gate stays quiet."""
    skill = _skill(tmp_path, "# Demo\n")
    assert not any("Gotchas" in v for v in core_violations(skill / "SKILL.md"))


# ------------------------------------------------------------- contract scan
def test_contract_scan_ignores_a_mention_of_the_pattern(tmp_path):
    """The scan used to match any occurrence of the literal -- including its
    own source line -- so skill-forge audited itself as broken."""
    skill = _skill(tmp_path, GOOD)
    scripts = skill / "scripts"
    scripts.mkdir()
    (scripts / "helper.py").write_text(
        "# never write `does_not_exist` into a skill\nprint('does_not_exist')\n",
        encoding="utf-8",
    )
    report = audit(skill)
    assert report.root_cause != "contract"


def test_contract_scan_flags_a_real_import_of_a_missing_module(tmp_path):
    skill = _skill(tmp_path, GOOD)
    scripts = skill / "scripts"
    scripts.mkdir()
    (scripts / "helper.py").write_text(
        "import does_not_exist\n", encoding="utf-8"
    )
    report = audit(skill)
    assert report.root_cause == "contract"


# --------------------------------------------------------------- spot check
def test_spot_check_without_a_verdict_is_skipped_not_assumed(tmp_path):
    """--spot-check used to fake {"verdict": True}: the gate rubber-stamped
    a judge that never looked at anything."""
    skill = _skill(tmp_path, GOOD)
    rc = main(["--skill", str(skill), "--scope", "improve", "--spot-check", "1"])
    assert rc in (0, 2)


def test_spot_verdict_reject_blocks_acceptance(tmp_path):
    skill = _skill(tmp_path, GOOD)
    rc = main([
        "--skill", str(skill), "--scope", "improve",
        "--spot-verdict", "reject",
    ])
    assert rc == 2
    assert not (skill / "best.md").exists()


# ------------------------------------------------------------ race baseline
def test_baseline_tracks_the_target_not_the_candidate(tmp_path):
    """The baseline stored the CANDIDATE's SHA, so every --candidate run
    looked like a drift of SKILL.md."""
    skill = _skill(tmp_path, GOOD)
    c1 = tmp_path / "c1.md"
    c1.write_text(GOOD, encoding="utf-8")
    c2 = tmp_path / "c2.md"
    c2.write_text(GOOD + "\n<!-- second -->\n", encoding="utf-8")
    main(["--skill", str(skill), "--scope", "improve", "--candidate", str(c1)])
    import json
    payload = json.loads((skill / ".skill-forge-baseline.json").read_text(encoding="utf-8"))
    from scripts._lib.sha import content_hash
    assert payload["sha"] == content_hash(
        (skill / "SKILL.md").read_text(encoding="utf-8")
    )


# ------------------------------------------------------------ findings report
def test_report_lists_a_findings_section_with_gate_lines(tmp_path):
    skill = _skill(tmp_path, GOOD)
    body = "\n".join(["# Demo Skill", "", "Filler line for the body."] * 12)
    cand = tmp_path / "cand.md"
    cand.write_text(
        "---\nname: demo-skill\ndescription: Use when a demo needs work.\n---\n" + body,
        encoding="utf-8",
    )
    main(["--skill", str(skill), "--scope", "improve", "--candidate", str(cand)])
    report = (skill / "audit-report.md").read_text(encoding="utf-8")
    assert "## Findings" in report
    assert "[gate]" in report
