"""Where the skill lives, and where the repository is.

The skill runs on three layouts: a clone inside the repository, a copy
installed elsewhere, and a checkout made by a tool. The repository root is
therefore not a constant but a runtime answer, resolved in this order:

1. ``KD_SKILLS_ROOT`` - an explicit override, always honoured.
2. ``config.json`` in the skill directory - ``{"repo_root": "/path/to/repo"}``.
3. The nearest ancestor of the skill directory that holds a ``.git`` entry.
4. The nearest ancestor of the current working directory that holds one.
5. Nothing found - the skill is not in a repository on this device.

Resolution never raises. A missing or malformed configuration file is a
normal state, not an error, so that a bad file cannot stop a collection.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

ENV_REPO_ROOT = "KD_SKILLS_ROOT"
CONFIG_NAME = "config.json"

# The directory that holds SKILL.md, derived from this file's own location
# so the skill works wherever it is installed.
SKILL_DIR = Path(__file__).resolve().parent.parent


def skill_dir() -> Path:
    """The directory that holds this skill's SKILL.md."""
    return SKILL_DIR


def find_git_root(start: Path) -> Path | None:
    """The nearest ancestor of `start` (inclusive) that holds a `.git` entry.

    The entry may be a directory (a clone) or a file (a worktree or a
    submodule, where `.git` points elsewhere). Returns None when no
    ancestor has one.
    """
    current = Path(start).resolve()
    for candidate in (current, *current.parents):
        if (candidate / ".git").exists():
            return candidate
    return None


def _config_root(skill_path: Path) -> Path | None:
    """The repository root named by the skill's config.json, if it names one.

    Anything unreadable, unparseable or not naming a non-blank string is
    treated as no configuration at all.
    """
    try:
        data = json.loads((skill_path / CONFIG_NAME).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    value = data.get("repo_root")
    if not isinstance(value, str) or not value.strip():
        return None
    return Path(value).expanduser().resolve()


def repo_root(skill_dir: Path | None = None, cwd: Path | None = None) -> Path | None:
    """The repository root, or None when there is none.

    `skill_dir` and `cwd` are the two places the search starts; they default
    to the skill directory and the current working directory.
    """
    skill_path = Path(skill_dir) if skill_dir is not None else SKILL_DIR
    work_path = Path(cwd) if cwd is not None else Path.cwd()

    # An explicit override is authoritative. It is returned even when the
    # path does not exist, so that a wrong setting fails loudly at `git -C`
    # instead of being silently ignored.
    override = os.environ.get(ENV_REPO_ROOT)
    if override and override.strip():
        return Path(override).expanduser().resolve()

    configured = _config_root(skill_path)
    if configured is not None:
        return configured

    for anchor in (skill_path, work_path):
        found = find_git_root(anchor)
        if found is not None:
            return found
    return None


def main(argv: list[str]) -> int:
    """`paths.py repo-root` prints the repository root, or fails loudly."""
    if list(argv) != ["repo-root"]:
        print("usage: paths.py repo-root", file=sys.stderr)
        return 2
    root = repo_root()
    if root is None:
        print("no repository found", file=sys.stderr)
        return 1
    print(root)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
