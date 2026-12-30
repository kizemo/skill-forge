"""Classify whether a skill is a HOST-MANAGED install vs. a local working copy.

**v0.3 (2026-12-30): the gbrain dependency is GONE.**

v0.2 answered this question by reading `~/.gbrain/install.json` — gbrain's
marketplace registry. That was a proxy for the property we actually care
about: *"is this skill owned by a host that installs skills, or by a person
who is editing it?"* Asking gbrain meant the safety property silently
disappeared on any host without gbrain (fail-open), and it made the whole
package depend on a brain it had no other reason to touch.

The v0.3 question is answered from the filesystem instead:

  - The skill's resolved path lives under a KNOWN HOST SKILL ROOT
    (the MiniMax Code skills dir, the Claude skills dir, a plugin
    marketplace dir, or whatever `SKILL_FORGE_HOST_SKILL_ROOTS` names) —
    a host installed it and may overwrite it on update.
  - OR the skill dir carries a `.skill-forge-managed` marker — the
    explicit opt-in for any other host.

Everything else is a local working copy: skill-forge may propose changes
to it, and Phase 5 writes best.md for the human to merge.

Fail-open by design: an unrecognised install is treated as NOT managed,
because the whole point of the marker/root check is to be a heuristic.
The destructive half of the safety story does not depend on this answer —
Phase 5 never overwrites SKILL.md; it writes best.md (local) or
proposed.md (managed). See scripts/run.py::_materialize.

Pure module: no subprocess, no network, no global mutation, and it NEVER
raises — callers need no try/except around `is_managed()`.
"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any

__all__ = [
    "MANAGED_MARKER",
    "HOST_SKILL_ROOTS",
    "host_skill_roots",
    "is_managed",
]

# The explicit opt-in marker. A skill directory containing this file is
# treated as host-managed regardless of where it lives.
MANAGED_MARKER = ".skill-forge-managed"


def _default_host_roots() -> list[Path]:
    """The skill roots of the hosts this package has been deployed to.

    Each entry is a directory that CONTAINS skill directories (i.e. the
    parent of a skill dir, not the skill dir itself). Paths that do not
    exist are returned anyway — `is_managed` compares resolved paths, and
    a non-existent root simply never matches.

    **The home directory is not always `Path.home()`.** A MiniMax Code
    install can live on a different volume from the user profile (this
    host: `D:\\Users\\Duanyi\\.minimax` while `Path.home()` is
    `C:\\Users\\Duanyi`), so the native data dir is discovered from the
    runtime's own environment variables as well.
    """
    roots: list[Path] = []
    home = Path.home()

    # The MiniMax Code runtime's own data dir. `__MAVIS_PARENT_DATA_DIR` and
    # `MINIMAX_DATA_DIR` are what the runtime sets; fall back to the
    # well-known locations relative to the home dir.
    data_dirs: list[Path] = []
    for var in ("__MAVIS_PARENT_DATA_DIR", "MINIMAX_DATA_DIR"):
        raw = os.environ.get(var)
        if raw:
            data_dirs.append(Path(raw))
    data_dirs.append(home / ".minimax")
    data_dirs.append(home / "minimax")
    # A sibling of the home dir: `<drive>:\Users\<name>\.minimax`.
    try:
        parent = home.parent
        if parent.is_dir():
            data_dirs.append(parent / ".minimax")
            data_dirs.append(parent / "minimax")
    except OSError:
        pass

    for data_dir in data_dirs:
        roots.append(data_dir / "skills")

    roots.extend([
        home / ".claude" / "skills",
        home / ".claude" / "plugins" / "marketplaces",
        home / ".codex" / "skills",
    ])
    return roots


# The directory names a host uses for its own data dir. A skill sitting at
# `<data-dir>/skills/<name>` under one of them is host-managed, whatever
# drive it lives on.
HOST_DIR_NAMES = frozenset({
    ".minimax", "minimax",
    ".claude", "claude",
    ".codex", "codex",
    ".gemini", "gemini",
    ".cursor", "cursor",
})

# How far up the tree to look for a host data dir. A skill is normally at
# `<data-dir>/skills/<name>`, so two levels covers it with margin.
_HOST_DIR_DEPTH = 3


def _has_host_ancestor(skill_dir: Path) -> bool:
    """True iff the path is `<host-data-dir>/skills/<skill>` under a known
    host data dir name.

    This is the check that survives a data dir on a different drive from
    the user profile: it asks about the PATH, not about `Path.home()`.

    The `skills` segment is required on purpose. Matching a bare ancestor
    name alone classified every ordinary project folder named `claude`,
    `codex` or `minimax` as host-managed (false positive: Phase 5 would
    write `proposed.md` instead of `best.md`).
    """
    try:
        current = skill_dir.resolve()
    except (OSError, ValueError, RuntimeError):
        return False
    for _ in range(_HOST_DIR_DEPTH):
        parent = current.parent
        if parent == current:
            break
        if (
            parent.name.lower() in HOST_DIR_NAMES
            and current.name.lower() == "skills"
        ):
            return True
        current = parent
    return False


def host_skill_roots() -> list[Path]:
    """The host skill roots, plus any the operator added.

    `SKILL_FORGE_HOST_SKILL_ROOTS` is an os.pathsep-separated list of
    directories. It is the extension point for a host this package has
    never heard of — without editing code.
    """
    roots = list(_default_host_roots())
    extra = os.environ.get("SKILL_FORGE_HOST_SKILL_ROOTS", "")
    for part in extra.split(os.pathsep):
        part = part.strip()
        if part:
            roots.append(Path(part))
    return roots


def _resolved(path: Path) -> Path | None:
    """Resolve a path, or None when it cannot be resolved. Never raises."""
    try:
        return path.resolve()
    except (OSError, ValueError, RuntimeError):
        return None


def _under(child: Path, parent: Path) -> bool:
    """True iff `child` is `parent` itself or lives underneath it."""
    try:
        child.relative_to(parent)
        return True
    except ValueError:
        return False


def is_managed(skill_dir: Path) -> bool:
    """Return True iff skill_dir looks host-managed.

    Three signals, any one sufficient:
      1. a `.skill-forge-managed` marker inside the skill dir;
      2. the resolved skill dir lives under a known host skill root;
      3. the path is `<host-data-dir>/skills/<skill>` for a known host
         data dir name (`.minimax`, `.claude`, `.codex`, …).

    Signal 3 exists because the host data dir is not always under
    `Path.home()`: a MiniMax Code install can live on another drive
    entirely, which makes a home-derived root list miss it.

    Never raises. Unrecognised installs are treated as NOT managed — the
    marker exists for those cases.
    """
    skill_dir = Path(skill_dir)
    try:
        if (skill_dir / MANAGED_MARKER).exists():
            return True
    except OSError:
        pass
    target = _resolved(skill_dir)
    if target is None:
        return False
    if _has_host_ancestor(target):
        return True
    for root in host_skill_roots():
        resolved_root = _resolved(root)
        if resolved_root is None:
            continue
        if _under(target, resolved_root):
            return True
    return False
