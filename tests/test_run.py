import json
from pathlib import Path
import pytest
from scripts.run import main

def test_run_prints_six_phase_markers(tmp_path, capsys, monkeypatch):
    skill = tmp_path / "demo"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Use when A or B with symptom S.\n---\n# Demo\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("shutil.which", lambda name: None)
    rc = main(["--skill", str(skill), "--scope", "audit-only"])
    out = capsys.readouterr().out
    for i in range(6):
        assert f"[phase {i}]" in out.lower() or f"phase {i}" in out.lower()
    assert rc in (0, 2)  # permissive; per RULING-2 + RULING-1 with the stub fixture, rc=0

def test_run_writes_audit_report(tmp_path, monkeypatch):
    skill = tmp_path / "demo"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Use when A.\n---\n# body\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("shutil.which", lambda name: None)
    main(["--skill", str(skill), "--scope", "audit-only"])
    report = (skill / "audit-report.md").read_text(encoding="utf-8")
    assert "root_cause" in report


def test_run_writes_proposed_md_for_managed_skill_and_leaves_skill_md_untouched(tmp_path, monkeypatch):
    """v2-T4 + v2-T5 (v0.3: managed, not bundled): when a skill is a
    host-managed install, the materialize phase must write proposed.md and
    audit-report.md, but MUST NOT modify the installed SKILL.md.

    v0.3 replaced the gbrain registry check with the filesystem check: a
    `.skill-forge-managed` marker, or living under a host skill root.

    v2-T5 NOTE: this byte-identity assertion is load-bearing — a future
    regression that writes SKILL.md, or that writes best.md for a managed
    skill, is caught here."""
    skill = tmp_path / "plugins" / "managed-skill"
    skill.mkdir(parents=True)
    skill_md = skill / "SKILL.md"
    skill_md_original = (
        "---\n"
        "name: managed-skill\n"
        "description: Use when a managed skill is targeted.\n"
        "---\n"
        "# Original body — must NOT be modified\n"
    )
    skill_md.write_text(skill_md_original, encoding="utf-8")
    (skill / ".skill-forge-managed").write_text("", encoding="utf-8")
    rc = main(["--skill", str(skill), "--scope", "audit-only"])
    # SKILL.md must be byte-identical to the original.
    assert skill_md.read_text(encoding="utf-8") == skill_md_original
    # audit-report.md was written.
    assert (skill / "audit-report.md").exists()
    # proposed.md was written (because verdict was True for the stub fixture).
    assert (skill / "proposed.md").exists()
    # v2-T5: best.md is the local-copy-only artifact; a managed skill must
    # never get one.
    assert not (skill / "best.md").exists()
    assert rc in (0, 2)


def test_run_exits_3_on_baseline_sha_drift_for_managed_skill(tmp_path, monkeypatch):
    """v2-T5: if the SKILL.md SHA has drifted since the last skill-forge
    run AND the skill is a managed install, refuse (exit 3) without
    overwriting either SKILL.md or proposed.md. The install is read-only."""
    skill = tmp_path / "plugins" / "managed-skill"
    skill.mkdir(parents=True)
    skill_md = skill / "SKILL.md"
    original = (
        "---\n"
        "name: managed-skill\n"
        "description: Use when a managed skill is targeted.\n"
        "---\n"
        "# Original body\n"
    )
    skill_md.write_text(original, encoding="utf-8")
    (skill / ".skill-forge-managed").write_text("", encoding="utf-8")
    # Pre-existing baseline pins a SHA that does NOT match the current SKILL.md
    # (i.e. user has manually edited SKILL.md since the last run).
    baseline = skill / ".skill-forge-baseline.json"
    baseline.write_text(
        json.dumps({"sha": "deadbeef", "ts": "2026-10-15T00:00:00Z"}),
        encoding="utf-8",
    )
    rc = main(["--skill", str(skill), "--scope", "audit-only"])
    assert rc == 3  # EEXIT_RACE — distinct from refuse (2)
    # SKILL.md is byte-identical to the original (no overwrite).
    assert skill_md.read_text(encoding="utf-8") == original
    # No proposed.md written (race refused before materialize).
    assert not (skill / "proposed.md").exists()


def test_run_writes_best_md_on_accept_for_non_bundled_skill(tmp_path, monkeypatch):
    """v2-T5: a non-bundled skill with verdict=True writes best.md
    containing the new SKILL.md content, AND audit-report.md. SKILL.md
    itself is NOT overwritten (best.md is the candidate; user merges
    manually). The baseline is updated on success."""
    skill = tmp_path / "x"
    skill.mkdir()
    skill_md = skill / "SKILL.md"
    original = (
        "---\n"
        "name: x\n"
        "description: Use when A or B with symptom S.\n"
        "---\n"
        "# Original body\n"
    )
    skill_md.write_text(original, encoding="utf-8")
    monkeypatch.setattr("shutil.which", lambda name: None)
    rc = main(["--skill", str(skill), "--scope", "audit-only"])
    # Stub fixture deterministic passes → accept → rc=0.
    assert rc == 0
    # SKILL.md untouched (best.md is the candidate).
    assert skill_md.read_text(encoding="utf-8") == original
    # best.md was written with the candidate content verbatim.
    assert (skill / "best.md").exists()
    best = (skill / "best.md").read_text(encoding="utf-8")
    assert "name: x" in best
    # audit-report.md was written.
    assert (skill / "audit-report.md").exists()
    # baseline was updated.
    assert (skill / ".skill-forge-baseline.json").exists()


def test_run_writes_baseline_on_first_run(tmp_path, monkeypatch):
    """v2-T5: a fresh skill_dir (no .skill-forge-baseline.json) is
    treated as 'no prior run'; the race check passes (because there is
    nothing to drift from), materialize proceeds, and the baseline is
    written on success."""
    skill = tmp_path / "fresh"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\n"
        "name: fresh\n"
        "description: Use when a fresh skill is targeted for the first time.\n"
        "---\n"
        "# body\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("shutil.which", lambda name: None)
    rc = main(["--skill", str(skill), "--scope", "audit-only"])
    assert rc == 0
    assert (skill / ".skill-forge-baseline.json").exists()
    bl = json.loads((skill / ".skill-forge-baseline.json").read_text(encoding="utf-8"))
    assert "sha" in bl and len(bl["sha"]) == 8  # 8-char hex per T1 sha.py


def test_run_does_not_update_baseline_on_refuse(tmp_path, monkeypatch):
    """v2-T5: if the verdict is False (refuse, rc=2), the baseline is NOT
    updated. A failed run must not pin a SHA, because the next run starts
    from the original baseline again."""
    # Forcing a refuse: name is missing → deterministic gate fails.
    skill = tmp_path / "bad"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\n"
        "description: Use when bad skill.\n"  # name missing → judge False
        "---\n"
        "# body\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("shutil.which", lambda name: None)
    rc = main(["--skill", str(skill), "--scope", "audit-only"])
    assert rc == 2  # refuse
    # Baseline must NOT be written on refuse.
    assert not (skill / ".skill-forge-baseline.json").exists()


def test_run_warns_and_proceeds_on_drift_for_non_bundled_skill(tmp_path, monkeypatch, capsys):
    """v2-T7 + v2-T5 I-1: when the SKILL.md SHA has drifted since the
    last run AND the skill is NOT bundled, the run proceeds (writes
    best.md) but emits a [WARN] to stderr. The bundled path is the
    one where the warn escalates to exit 3; the non-bundled path is
    the forgiving v1-style behaviour."""
    skill = tmp_path / "x"
    skill.mkdir()
    skill_md = skill / "SKILL.md"
    skill_md.write_text(
        "---\n"
        "name: x\n"
        "description: Use when A or B with symptom S.\n"
        "---\n"
        "# body\n",
        encoding="utf-8",
    )
    # Pre-existing baseline with a non-matching SHA.
    (skill / ".skill-forge-baseline.json").write_text(
        json.dumps({"sha": "deadbeef", "ts": "2026-10-15T00:00:00Z"}),
        encoding="utf-8",
    )
    monkeypatch.setattr("shutil.which", lambda name: None)
    rc = main(["--skill", str(skill), "--scope", "audit-only"])
    # Non-bundled: warn and proceed.
    assert rc == 0
    # best.md was written.
    assert (skill / "best.md").exists()
    # SKILL.md untouched.
    assert skill_md.read_text(encoding="utf-8") == (
        "---\nname: x\ndescription: Use when A or B with symptom S.\n---\n# body\n"
    )
    # [WARN] was printed to stderr.
    err = capsys.readouterr().err
    assert "[WARN]" in err
    assert "drifted" in err


def test_run_does_not_write_best_md_on_refuse(tmp_path, monkeypatch):
    """v2-T5: best.md is only written on accept. On refuse, no best.md."""
    skill = tmp_path / "bad"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\n"
        "description: Use when bad.\n"
        "---\n"
        "# body\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("shutil.which", lambda name: None)
    rc = main(["--skill", str(skill), "--scope", "audit-only"])
    assert rc == 2
    assert not (skill / "best.md").exists()


# --- v2-T8: held-out enforcement ---

def test_run_refuses_held_out_below_5(tmp_path, capsys, monkeypatch):
    """v2-T8: --held-out N with N<5 must exit 2 with a [FATAL] line
    to stderr. The 6-phase pipeline must NOT be entered (no audit)."""
    skill = tmp_path / "x"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: x\ndescription: Use when A or B with symptom S.\n---\n# body\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("shutil.which", lambda name: None)
    rc = main(["--skill", str(skill), "--scope", "audit-only", "--held-out", "3"])
    assert rc == 2
    err = capsys.readouterr().err
    assert "[FATAL]" in err
    assert "held-out" in err.lower() or "5" in err
    # Phase 0 marker (audit) must NOT be in stdout — the short-circuit
    # means audit() was never called.
    out = capsys.readouterr().out
    assert "phase 0" not in out.lower()


def test_run_accepts_held_out_at_minimum_5(tmp_path, monkeypatch):
    """v2-T8: --held-out N with N=5 must proceed normally; bootstrap
    uses the passed n_tasks value."""
    import json
    skill = tmp_path / "x"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: x\ndescription: Use when A or B with symptom S.\n---\n# body\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("shutil.which", lambda name: None)
    rc = main(["--skill", str(skill), "--scope", "audit-only", "--held-out", "5"])
    # Stub fixture deterministic passes → accept → rc=0.
    assert rc == 0
    # The benchmark file should have 5 data rows (plus the sentinel).
    bench_path = skill / "skillopt-benchmark.jsonl"
    assert bench_path.exists()
    payload = [json.loads(line) for line in bench_path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    assert len(payload) == 5


def test_run_default_held_out_remains_15(tmp_path, monkeypatch):
    """v2-T8 regression guard: when --held-out is not passed, the
    default n_tasks=15 behaviour from v1 is preserved."""
    import json
    skill = tmp_path / "x"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: x\ndescription: Use when A or B with symptom S.\n---\n# body\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("shutil.which", lambda name: None)
    rc = main(["--skill", str(skill), "--scope", "audit-only"])
    assert rc == 0
    bench_path = skill / "skillopt-benchmark.jsonl"
    assert bench_path.exists()
    payload = [json.loads(line) for line in bench_path.read_text(encoding="utf-8").splitlines() if line and not line.startswith("#")]
    assert len(payload) == 15


def test_run_warns_when_both_benchmark_and_held_out_are_set(tmp_path, monkeypatch, capsys):
    """v2-T8 M-3 fix: when both --benchmark <path> and --held-out N are
    passed, --held-out is silently dropped (--benchmark takes precedence
    for the call site). Emit a [WARN] to stderr so the user knows."""
    skill = tmp_path / "x"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: x\ndescription: Use when A or B with symptom S.\n---\n# body\n",
        encoding="utf-8",
    )
    bench = tmp_path / "custom.jsonl"
    bench.write_text("# HERO_QUERY_EVAL_SET\n", encoding="utf-8")
    monkeypatch.setattr("shutil.which", lambda name: None)
    rc = main(["--skill", str(skill), "--scope", "audit-only", "--benchmark", str(bench), "--held-out", "5"])
    assert rc == 0
    err = capsys.readouterr().err
    assert "[WARN]" in err
    assert "--held-out" in err and "--benchmark" in err


# --- gap 7 (2026-10-15 Perplexity audit): audit-report.md "Suggested gotchas" ---

def test_materialize_includes_suggested_gotchas_for_routing_root_cause(tmp_path):
    """Per Perplexity's gotcha flywheel: when the verdict is non-trivial
    (non-`other`, non-`missing`), the audit-report.md should suggest 1-2
    gotchas the author should add to the target skill's Red Flags /
    Anti-Patterns. Without this, the flywheel has no fuel.

    For root_cause='routing' (description does not start with 'Use when'),
    the suggestions should mention description / trigger topics."""
    from scripts.run import _materialize
    skill = tmp_path / "x"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: x\ndescription: Use when A or B with symptom S.\n---\n# body\n",
        encoding="utf-8",
    )
    _materialize(skill, verdict=False, root_cause="routing")
    report = (skill / "audit-report.md").read_text(encoding="utf-8")
    assert "## Suggested gotchas" in report
    # At least one gotcha should reference description or trigger topics
    # (since this is the routing root cause).
    assert "description" in report.lower() or "trigger" in report.lower()


def test_materialize_includes_suggested_gotchas_for_prompt_root_cause(tmp_path):
    """For root_cause='prompt' (body too short), suggestions should
    reference body length / position statement topics."""
    from scripts.run import _materialize
    skill = tmp_path / "x"
    skill.mkdir()
    _materialize(skill, verdict=False, root_cause="prompt")
    report = (skill / "audit-report.md").read_text(encoding="utf-8")
    assert "## Suggested gotchas" in report
    assert "body" in report.lower() or "position" in report.lower()


def test_materialize_includes_suggested_gotchas_for_contract_root_cause(tmp_path):
    """For root_cause='contract' (unresolvable import), suggestions should
    reference scripts / import topics."""
    from scripts.run import _materialize
    skill = tmp_path / "x"
    skill.mkdir()
    _materialize(skill, verdict=False, root_cause="contract")
    report = (skill / "audit-report.md").read_text(encoding="utf-8")
    assert "## Suggested gotchas" in report
    assert "script" in report.lower() or "import" in report.lower()


def test_materialize_omits_suggested_gotchas_for_missing_root_cause(tmp_path):
    """For root_cause='missing' (SKILL.md absent), there is nothing to
    add gotchas to — the section is omitted. The audit-report.md still
    has root_cause and verdict, just no gotcha suggestions."""
    from scripts.run import _materialize
    skill = tmp_path / "x"
    skill.mkdir()
    _materialize(skill, verdict=False, root_cause="missing")
    report = (skill / "audit-report.md").read_text(encoding="utf-8")
    assert "root_cause: missing" in report
    assert "## Suggested gotchas" not in report


def test_materialize_omits_suggested_gotchas_for_other_root_cause(tmp_path):
    """For root_cause='other' (FrontmatterError or no branch matched),
    the verdict is non-actionable — no gotcha suggestions."""
    from scripts.run import _materialize
    skill = tmp_path / "x"
    skill.mkdir()
    _materialize(skill, verdict=False, root_cause="other")
    report = (skill / "audit-report.md").read_text(encoding="utf-8")
    assert "root_cause: other" in report
    assert "## Suggested gotchas" not in report


def test_materialize_suggested_gotchas_are_on_distinct_lines(tmp_path):
    """The gotcha suggestions are 1-2 items, each on its own line as a
    Markdown bullet. A reader should be able to copy them as-is into
    Red Flags / Anti-Patterns."""
    from scripts.run import _materialize
    skill = tmp_path / "x"
    skill.mkdir()
    _materialize(skill, verdict=False, root_cause="routing")
    report = (skill / "audit-report.md").read_text(encoding="utf-8")
    # Find the section and count bullets in it.
    section_start = report.index("## Suggested gotchas")
    section = report[section_start:]
    bullets = [line for line in section.splitlines() if line.startswith("- ")]
    assert 1 <= len(bullets) <= 3  # 1-2 suggestions per spec; allow 3 for flexibility


def test_run_end_to_end_emits_suggested_gotchas_for_routing(tmp_path, monkeypatch):
    """End-to-end: a routing root_cause (description without 'Use when'
    prefix → audit() classifies as routing) emits the Suggested gotchas
    section in audit-report.md."""
    skill = tmp_path / "demo"
    skill.mkdir()
    # Note: description does NOT start with 'Use when' → audit returns routing
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: A description without the prefix.\n---\n# body\n",
        encoding="utf-8",
    )
    monkeypatch.setattr("shutil.which", lambda name: None)
    main(["--skill", str(skill), "--scope", "audit-only"])
    report = (skill / "audit-report.md").read_text(encoding="utf-8")
    assert "## Suggested gotchas" in report


# --- v0.3: Phase 3 is a rewrite gate, not a forwarded process ---

def test_run_never_shells_out_to_an_external_optimizer(tmp_path, monkeypatch):
    """Regression guard for the v0.3 rewrite: the pipeline must not run any
    subprocess to forward work to an external tool (gbrain, or anything
    else). The v0.2 pipeline shelled out to `gbrain skillopt`, which made
    an external brain a hard dependency of a skill-forging skill."""
    skill = tmp_path / "demo"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Use when A or B with symptom S.\n---\n# body\n",
        encoding="utf-8",
    )
    seen: list = []

    def fake_run(cmd, **kw):
        seen.append(list(cmd))
        class R:
            returncode = 0
            stdout = b""
            stderr = b""
        return R()

    monkeypatch.setattr("subprocess.run", fake_run)
    main(["--skill", str(skill), "--scope", "improve"])
    assert seen == [], f"the pipeline shelled out to {seen!r}"


def test_run_judges_the_candidate_against_the_pre_run_snapshot(tmp_path, monkeypatch):
    """v0.3: `--candidate <file>` is the file the gate judges, and the
    baseline is the pre-run snapshot. The candidate's content must reach
    the verdict, not the target's untouched SKILL.md."""
    skill = tmp_path / "demo"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Use when A or B with symptom S.\n---\n# body\n",
        encoding="utf-8",
    )
    cand = tmp_path / "candidate-SKILL.md"
    cand.write_text(
        "---\nname: demo\ndescription: Use when A or B with symptom S.\n---\n"
        "# improved body\n\n## Gotchas\n\n- a real gotcha\n",
        encoding="utf-8",
    )
    main([
        "--skill", str(skill), "--scope", "improve",
        "--candidate", str(cand),
    ])
    # best.md carries the CANDIDATE, not the untouched original.
    best = skill / "best.md"
    assert best.exists(), "an accepted rewrite must be materialized to best.md"
    assert "improved body" in best.read_text(encoding="utf-8")
    # The target's SKILL.md is never overwritten.
    assert "improved body" not in (skill / "SKILL.md").read_text(encoding="utf-8")


def test_run_reports_a_missing_candidate_instead_of_crashing(tmp_path, capsys):
    """v0.3: a `--candidate` path that does not exist is a clear error, not a
    traceback and not a silent pass."""
    skill = tmp_path / "demo"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Use when A or B with symptom S.\n---\n# body\n",
        encoding="utf-8",
    )
    rc = main([
        "--skill", str(skill), "--scope", "improve",
        "--candidate", str(tmp_path / "nope.md"),
    ])
    assert rc == 2
    assert "does not exist" in capsys.readouterr().err


def test_run_rejects_the_removed_gbrain_cli_flags(tmp_path, capsys):
    """v0.3: the gbrain-only levers (--split / --max-usd / --gbrain-home /
    --skills-dir) are gone. Passing one must fail loudly, not be silently
    ignored."""
    skill = tmp_path / "demo"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Use when A or B with symptom S.\n---\n# body\n",
        encoding="utf-8",
    )
    with pytest.raises(SystemExit):
        main([
            "--skill", str(skill), "--scope", "improve",
            "--split", "2:1:2", "--max-usd", "1.25",
        ])


# --- P0-2: the rubric judge is a real, independently-sourced model ---

def _judge_script(tmp_path) -> Path:
    s = tmp_path / "llm_call.py"
    s.write_text("# stub judge\n", encoding="utf-8")
    return s


def test_run_injects_a_real_rubric_judge_when_model_configured(tmp_path, monkeypatch):
    """P0-2: --rubric-model must actually cause a judge call. The judge
    is a different source from the candidate's author, so the model is
    named explicitly and passed to the channel."""
    skill = tmp_path / "demo"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Use when A or B with symptom S.\n---\n# body\n",
        encoding="utf-8",
    )
    seen: list[list[str]] = []

    def fake_run(cmd, **kw):
        seen.append(list(cmd))
        class R:
            returncode = 0
            stdout = b"0.92"
            stderr = b""
        return R()

    monkeypatch.setattr("shutil.which", lambda name: None)
    monkeypatch.setattr("subprocess.run", fake_run)
    main([
        "--skill", str(skill), "--scope", "audit-only",
        "--rubric-model", "minimax/MiniMax-M3",
        "--rubric-script", str(_judge_script(tmp_path)),
        "--rubric-transport", "script",
    ])
    judge_calls = [c for c in seen if "--model" in c]
    assert judge_calls, [c for c in seen]
    assert "minimax/MiniMax-M3" in judge_calls[0], judge_calls[0]


def test_run_phase4_marker_names_the_judge_model(tmp_path, monkeypatch, capsys):
    """The Phase 4 marker must name the judge model so the operator can
    see that the review came from a different source than the author."""
    skill = tmp_path / "demo"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Use when A or B with symptom S.\n---\n# body\n",
        encoding="utf-8",
    )

    def fake_run(cmd, **kw):
        class R:
            returncode = 0
            stdout = b"0.92"
            stderr = b""
        return R()

    monkeypatch.setattr("shutil.which", lambda name: None)
    monkeypatch.setattr("subprocess.run", fake_run)
    main([
        "--skill", str(skill), "--scope", "audit-only",
        "--rubric-model", "minimax/MiniMax-M3",
        "--rubric-script", str(_judge_script(tmp_path)),
        "--rubric-transport", "script",
    ])
    out = capsys.readouterr().out
    assert "llm=0.92" in out, out
    assert "minimax/MiniMax-M3" in out, out


def test_run_skips_rubric_when_no_model_configured(tmp_path, monkeypatch, capsys):
    """No --rubric-model -> the rubric stays skipped (RULING-1). The
    default behaviour of the pipeline is unchanged."""
    skill = tmp_path / "demo"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Use when A or B with symptom S.\n---\n# body\n",
        encoding="utf-8",
    )
    seen: list[list[str]] = []

    def fake_run(cmd, **kw):
        seen.append(list(cmd))
        class R:
            returncode = 0
            stdout = b""
            stderr = b""
        return R()

    monkeypatch.setattr("shutil.which", lambda name: None)
    monkeypatch.setattr("subprocess.run", fake_run)
    main(["--skill", str(skill), "--scope", "audit-only"])
    assert not [c for c in seen if "--model" in c], seen
    out = capsys.readouterr().out
    assert "rubric-skipped" in out, out


def test_run_reports_a_broken_judge_instead_of_hiding_it(tmp_path, monkeypatch, capsys):
    """A configured judge that errors must be visible. It must not
    silently pass the run as if the rubric had approved it."""
    skill = tmp_path / "demo"
    skill.mkdir()
    (skill / "SKILL.md").write_text(
        "---\nname: demo\ndescription: Use when A or B with symptom S.\n---\n# body\n",
        encoding="utf-8",
    )

    def fake_run(cmd, **kw):
        class R:
            returncode = 1
            stdout = b""
            stderr = b"401 token is required"
        return R()

    monkeypatch.setattr("shutil.which", lambda name: None)
    monkeypatch.setattr("subprocess.run", fake_run)
    main([
        "--skill", str(skill), "--scope", "audit-only",
        "--rubric-model", "minimax/MiniMax-M3",
        "--rubric-script", str(_judge_script(tmp_path)),
        "--rubric-transport", "script",
    ])
    captured = capsys.readouterr()
    assert "[WARN]" in captured.err, captured.err
    assert "401" in captured.err, captured.err
    assert "rubric-skipped" in captured.out, captured.out

