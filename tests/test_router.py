"""Phase 3 routing — v0.3: no gbrain, no subprocess, no external brain.

The v0.2 router shelled out to `gbrain skillopt`. These tests pin the
v0.3 contract instead:

  - route() NEVER runs a subprocess and NEVER looks for an external tool;
  - the lane depends on the SCOPE and on whether the install is managed,
    not on what happens to be installed on the host;
  - a managed install is never rewritten in place (Phase 5 writes
    proposed.md for it, best.md for everything else).
"""
from pathlib import Path
from scripts.audit import AuditReport
from scripts.router import route


def _no_subprocess(monkeypatch):
    """Make any subprocess.run call in route() a hard failure."""
    def boom(cmd, **kw):
        raise AssertionError(f"route() must not run a subprocess; saw {cmd!r}")
    monkeypatch.setattr("subprocess.run", boom)
    monkeypatch.setattr("shutil.which", lambda name: (_ for _ in ()).throw(
        AssertionError(f"route() must not probe PATH for {name!r}")
    ))


def test_route_improve_takes_the_rewrite_lane(tmp_path, monkeypatch):
    _no_subprocess(monkeypatch)
    skill = tmp_path / "x"
    skill.mkdir()
    r = route(skill, "improve", AuditReport("prompt", 0.8, [], "improve"))
    assert r.forwarded_to == "rewrite"
    assert r.degraded is False
    assert r.exit_code == 0


def test_route_audit_only_is_diagnose_only(tmp_path, monkeypatch):
    _no_subprocess(monkeypatch)
    skill = tmp_path / "y"
    skill.mkdir()
    r = route(skill, "audit-only", AuditReport("prompt", 0.8, [], "improve"))
    assert r.forwarded_to == "diagnose-only"
    assert r.degraded is True
    assert r.reason == "audit-only-scope"


def test_route_retire_skips_rewrite(tmp_path, monkeypatch):
    _no_subprocess(monkeypatch)
    skill = tmp_path / "z"
    skill.mkdir()
    r = route(skill, "retire", AuditReport("other", 0.5, [], "retire"))
    assert r.forwarded_to == "diagnose-only"
    assert r.degraded is True
    assert r.reason == "retire-scope"


def test_route_create_points_at_the_author_lane(tmp_path, monkeypatch):
    """v0.3: creating is the authoring lane (`--scope create --spec`), not a
    forwarded script. The vendored skill-creator script is gone; the
    in-repo author is better anyway."""
    _no_subprocess(monkeypatch)
    skill = tmp_path / "new"
    skill.mkdir()
    r = route(skill, "create", AuditReport("missing", 1.0, [], "create"))
    assert r.forwarded_to == "diagnose-only"
    assert r.reason == "create-uses-author-lane"
    assert "--scope create --spec" in r.stdout


def test_route_managed_install_is_never_rewritten(tmp_path, monkeypatch):
    """A host-managed install must not be rewritten in place. The lane is
    diagnose-only with a machine-readable reason, and no subprocess runs."""
    _no_subprocess(monkeypatch)
    skill = tmp_path / "managed-skill"
    skill.mkdir()
    (skill / ".skill-forge-managed").write_text("", encoding="utf-8")
    r = route(skill, "improve", AuditReport("prompt", 0.8, [], "improve"))
    assert r.forwarded_to == "diagnose-only"
    assert r.degraded is True
    assert r.reason == "managed-install-safety"
    assert r.exit_code == 0


def test_route_improve_with_explicit_candidate_mentions_it(tmp_path, monkeypatch):
    _no_subprocess(monkeypatch)
    skill = tmp_path / "x"
    skill.mkdir()
    cand = tmp_path / "candidate.md"
    cand.write_text("---\nname: x\n---\n", encoding="utf-8")
    r = route(skill, "improve", AuditReport("prompt", 0.8, [], "improve"), candidate=cand)
    assert r.forwarded_to == "rewrite"
    assert str(cand) in r.stdout


def test_route_unknown_scope_degrades(tmp_path, monkeypatch):
    _no_subprocess(monkeypatch)
    skill = tmp_path / "x"
    skill.mkdir()
    r = route(skill, "bogus", AuditReport("other", 0.4, [], "audit-only"))
    assert r.forwarded_to == "diagnose-only"
    assert r.degraded is True
    assert r.reason == "unknown-scope"
