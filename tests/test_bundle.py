"""Managed-install classification (is_managed) — v0.3, no gbrain.

v0.2 asked gbrain's marketplace registry (`~/.gbrain/install.json`)
whether a skill was bundled. That made the safety property vanish on
any host without gbrain, and it coupled the package to a brain it had
no other reason to touch.

v0.3 asks the filesystem instead: a skill is managed when it carries
the `.skill-forge-managed` marker, or when it lives under a known host
skill root.
"""
import json
from pathlib import Path
from scripts._lib.bundle import MANAGED_MARKER, is_managed


def test_marker_makes_a_skill_managed(tmp_path):
    skill = tmp_path / "my-skill"
    skill.mkdir()
    assert is_managed(skill) is False
    (skill / MANAGED_MARKER).write_text("", encoding="utf-8")
    assert is_managed(skill) is True


def test_skill_under_a_host_root_is_managed(tmp_path, monkeypatch):
    host_root = tmp_path / "host-skills"
    skill = host_root / "installed-skill"
    skill.mkdir(parents=True)
    monkeypatch.setenv("SKILL_FORGE_HOST_SKILL_ROOTS", str(host_root))
    assert is_managed(skill) is True


def test_a_decoy_with_the_same_basename_elsewhere_is_not_managed(tmp_path, monkeypatch):
    host_root = tmp_path / "host-skills"
    (host_root / "my-skill").mkdir(parents=True)
    decoy = tmp_path / "work" / "my-skill"
    decoy.mkdir(parents=True)
    monkeypatch.setenv("SKILL_FORGE_HOST_SKILL_ROOTS", str(host_root))
    assert is_managed(decoy) is False


def test_local_working_copy_is_not_managed(tmp_path, monkeypatch):
    work = tmp_path / "work"
    skill = work / "my-skill"
    skill.mkdir(parents=True)
    monkeypatch.setenv("SKILL_FORGE_HOST_SKILL_ROOTS", str(tmp_path / "host-skills"))
    assert is_managed(skill) is False


def test_is_managed_does_not_raise_on_a_missing_dir(tmp_path):
    assert is_managed(tmp_path / "does-not-exist") is False


def test_host_data_dir_skills_child_is_managed(tmp_path, monkeypatch):
    """`<data-dir>/skills/<name>` (e.g. a MiniMax Code data dir on another
    drive) is host-managed even when it is not under Path.home()."""
    skill = tmp_path / ".minimax" / "skills" / "installed-skill"
    skill.mkdir(parents=True)
    monkeypatch.setenv("SKILL_FORGE_HOST_SKILL_ROOTS", str(tmp_path / "empty-roots"))
    assert is_managed(skill) is True


def test_ordinary_project_dir_named_like_a_host_is_not_managed(tmp_path, monkeypatch):
    """A project folder that merely shares a host name (`claude`, `minimax`,
    `codex`, `cursor`) is a local working copy — only the
    `<data-dir>/skills/<name>` layout counts as managed."""
    monkeypatch.setenv("SKILL_FORGE_HOST_SKILL_ROOTS", str(tmp_path / "empty-roots"))
    for host_name in ("claude", "minimax", "codex", "cursor"):
        skill = tmp_path / host_name / "my-project" / "my-skill"
        skill.mkdir(parents=True)
        assert is_managed(skill) is False, host_name
    direct = tmp_path / "minimax" / "my-skill"
    direct.mkdir(parents=True)
    assert is_managed(direct) is False


def test_host_data_dir_but_not_under_skills_is_not_managed(tmp_path, monkeypatch):
    skill = tmp_path / ".claude" / "scratch" / "my-skill"
    skill.mkdir(parents=True)
    monkeypatch.setenv("SKILL_FORGE_HOST_SKILL_ROOTS", str(tmp_path / "empty-roots"))
    assert is_managed(skill) is False


def test_is_managed_never_reads_a_gbrain_registry(tmp_path, monkeypatch):
    """Regression guard: the v0.2 implementation read
    ~/.gbrain/install.json. Nothing in the managed-install decision may
    depend on gbrain any more."""
    gbrain_home = tmp_path / ".gbrain"
    gbrain_home.mkdir()
    (gbrain_home / "install.json").write_text(
        json.dumps({"my-skill": str((tmp_path / "my-skill").resolve())}),
        encoding="utf-8",
    )
    skill = tmp_path / "my-skill"
    skill.mkdir()
    monkeypatch.setenv("SKILL_FORGE_HOST_SKILL_ROOTS", str(tmp_path / "empty-roots"))
    # The gbrain registry lists it, but it is not under a host root and has
    # no marker — so it is NOT managed. The registry is irrelevant.
    assert is_managed(skill) is False
