"""Offline tests for paths.py. Never touches the network."""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).parent))

import paths  # noqa: E402


def _make_repo(root: Path) -> Path:
    """A directory that looks like a git repository root."""
    (root / ".git").mkdir(parents=True)
    return root


class TestFindGitRoot(unittest.TestCase):
    def test_a_directory_with_git_is_its_own_root(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp) / "repo")
            self.assertEqual(paths.find_git_root(repo), repo.resolve())

    def test_the_nearest_ancestor_wins(self):
        with tempfile.TemporaryDirectory() as tmp:
            outer = _make_repo(Path(tmp) / "outer")
            inner = outer / "skill" / "scripts"
            inner.mkdir(parents=True)
            self.assertEqual(paths.find_git_root(inner), outer.resolve())

    def test_no_ancestor_with_git_returns_none(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertIsNone(paths.find_git_root(Path(tmp) / "nowhere"))

    def test_a_git_file_is_also_a_root(self):
        """A worktree's `.git` is a file that points elsewhere, not a directory."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = Path(tmp) / "repo"
            repo.mkdir()
            (repo / ".git").write_text("gitdir: /somewhere/else\n", encoding="utf-8")
            self.assertEqual(paths.find_git_root(repo), repo.resolve())

    def test_a_directory_that_cannot_be_traversed_is_skipped(self):
        """An unreadable ancestor holds no `.git` for us, and does not raise.

        `Path.exists()` re-raises an OSError whose errno is outside
        (ENOENT, ENOTDIR, EBADF, ELOOP), so a directory that cannot be
        traversed - a protected folder, say - would escape as a
        PermissionError instead of reporting "not there".
        """
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp) / "repo")
            locked = repo / "locked"
            locked.mkdir()
            target = locked / "x"
            target.mkdir()
            mode = locked.stat().st_mode & 0o777
            os.chmod(locked, 0o000)
            try:
                try:
                    (target / ".git").exists()
                except OSError:
                    pass
                else:
                    self.skipTest(
                        "this environment cannot provoke a permission error"
                    )
                found = paths.find_git_root(target)
            finally:
                os.chmod(locked, mode)
            # The unreadable directory is skipped and the search carries on
            # upwards, to the repository above it.
            self.assertEqual(found, repo.resolve())

    def test_a_start_that_cannot_be_resolved_is_no_answer(self):
        """A symlink loop makes `Path.resolve()` raise: no answer, no crash.

        A skill installed through a symlink that points at itself cannot be
        resolved at all, so the lookup has nothing to start from.
        """
        with tempfile.TemporaryDirectory() as tmp:
            loop = Path(tmp) / "loop"
            try:
                loop.symlink_to(loop)
            except (OSError, NotImplementedError):
                self.skipTest("this platform cannot create a symlink")
            try:
                Path(loop).resolve()
            except (RuntimeError, OSError):
                # `RuntimeError: Symlink loop from ...` on Python 3.9.
                pass
            else:
                self.skipTest("this platform does not report a symlink loop")
            self.assertIsNone(paths.find_git_root(loop))


class TestSkillDir(unittest.TestCase):
    def test_the_skill_directory_is_derived_from_this_file(self):
        """The location comes from `__file__`, never from a hardcoded path."""
        self.assertEqual(paths.skill_dir(), Path(paths.__file__).resolve().parent.parent)

    def test_the_skill_directory_holds_the_skill_file(self):
        self.assertTrue((paths.skill_dir() / "SKILL.md").exists())


class TestRepoRoot(unittest.TestCase):
    def test_the_environment_variable_wins_over_everything(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            (skill / "config.json").write_text(
                json.dumps({"repo_root": str(Path(tmp) / "from-config")}),
                encoding="utf-8",
            )
            with mock.patch.dict(os.environ, {paths.ENV_REPO_ROOT: str(Path(tmp) / "from-env")}):
                root = paths.repo_root(skill_dir=skill, cwd=Path(tmp))
            self.assertEqual(root, (Path(tmp) / "from-env").resolve())

    def test_a_blank_environment_variable_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            with mock.patch.dict(os.environ, {paths.ENV_REPO_ROOT: "   "}):
                root = paths.repo_root(skill_dir=skill, cwd=Path(tmp))
            self.assertIsNone(root)

    def test_the_config_file_is_used_when_there_is_no_environment_variable(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            target = Path(tmp) / "repo"
            (skill / "config.json").write_text(
                json.dumps({"repo_root": str(target)}), encoding="utf-8"
            )
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(paths.ENV_REPO_ROOT, None)
                root = paths.repo_root(skill_dir=skill, cwd=Path(tmp))
            self.assertEqual(root, target.resolve())

    def test_a_git_ancestor_of_the_skill_directory_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp) / "repo")
            skill = repo / "id-hr-regulation-tracker"
            skill.mkdir()
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(paths.ENV_REPO_ROOT, None)
                root = paths.repo_root(skill_dir=skill, cwd=Path(tmp))
            self.assertEqual(root, repo.resolve())

    def test_a_git_ancestor_of_the_working_directory_is_found(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp) / "repo")
            skill = Path(tmp) / "skill"
            skill.mkdir()
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(paths.ENV_REPO_ROOT, None)
                root = paths.repo_root(skill_dir=skill, cwd=repo / "sub")
            self.assertEqual(root, repo.resolve())

    def test_no_repository_anywhere_returns_none(self):
        """The skill installed as a copy outside any repository."""
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(paths.ENV_REPO_ROOT, None)
                root = paths.repo_root(skill_dir=skill, cwd=Path(tmp))
            self.assertIsNone(root)

    def test_a_malformed_config_file_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            (skill / "config.json").write_text("{not json", encoding="utf-8")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(paths.ENV_REPO_ROOT, None)
                root = paths.repo_root(skill_dir=skill, cwd=Path(tmp))
            self.assertIsNone(root)

    def test_a_config_file_without_a_string_root_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            (skill / "config.json").write_text(json.dumps({"repo_root": 42}), encoding="utf-8")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(paths.ENV_REPO_ROOT, None)
                root = paths.repo_root(skill_dir=skill, cwd=Path(tmp))
            self.assertIsNone(root)

    def test_a_config_file_that_is_not_an_object_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            (skill / "config.json").write_text(json.dumps(["repo_root"]), encoding="utf-8")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(paths.ENV_REPO_ROOT, None)
                root = paths.repo_root(skill_dir=skill, cwd=Path(tmp))
            self.assertIsNone(root)

    def test_a_config_file_without_a_repo_root_key_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            (skill / "config.json").write_text(json.dumps({"other": "value"}), encoding="utf-8")
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(paths.ENV_REPO_ROOT, None)
                root = paths.repo_root(skill_dir=skill, cwd=Path(tmp))
            self.assertIsNone(root)

    def test_an_override_for_a_user_that_does_not_exist_is_ignored(self):
        """`~name` for an unknown user cannot be expanded: no answer, no crash."""
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            with mock.patch.dict(os.environ, {paths.ENV_REPO_ROOT: "~nosuchuser1234/x"}):
                root = paths.repo_root(skill_dir=skill, cwd=Path(tmp))
            self.assertIsNone(root)

    def test_a_config_root_for_a_user_that_does_not_exist_is_ignored(self):
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            (skill / "config.json").write_text(
                json.dumps({"repo_root": "~nosuchuser1234/x"}), encoding="utf-8"
            )
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(paths.ENV_REPO_ROOT, None)
                root = paths.repo_root(skill_dir=skill, cwd=Path(tmp))
            self.assertIsNone(root)

    def test_a_config_root_with_a_null_byte_is_ignored(self):
        """A config value that is not a usable path: no answer, no crash.

        `Path.resolve()` raises `ValueError: embedded null byte` for such a
        value; the config value is skipped and the search carries on.
        """
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            (skill / "config.json").write_text(
                json.dumps({"repo_root": "a\u0000b"}), encoding="utf-8"
            )
            with mock.patch.dict(os.environ, {}, clear=False):
                os.environ.pop(paths.ENV_REPO_ROOT, None)
                root = paths.repo_root(skill_dir=skill, cwd=Path(tmp))
            self.assertIsNone(root)

    def test_a_working_directory_that_cannot_be_read_is_not_an_anchor(self):
        """A working directory that cannot be read is no answer, not a crash."""
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            gone = FileNotFoundError(2, "No such file or directory")
            with mock.patch.object(Path, "cwd", side_effect=gone):
                root = paths.repo_root(skill_dir=skill, cwd=None)
            self.assertIsNone(root)

    def test_a_deleted_working_directory_leaves_no_anchor(self):
        """The real thing: a directory removed underneath the running process."""
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            removed = Path(tmp) / "removed"
            removed.mkdir()
            previous = os.getcwd()
            try:
                os.chdir(removed)
                try:
                    os.rmdir(removed)
                except OSError:
                    self.skipTest("this platform does not allow removing the working directory")
                root = paths.repo_root(skill_dir=skill, cwd=None)
            finally:
                os.chdir(previous)
            self.assertIsNone(root)

    def test_an_unreadable_skill_directory_does_not_break_the_lookup(self):
        """The skill directory itself may be unreadable; the lookup still works."""
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp) / "repo")
            locked = repo / "locked"
            locked.mkdir()
            target = locked / "x"
            target.mkdir()
            mode = locked.stat().st_mode & 0o777
            os.chmod(locked, 0o000)
            try:
                try:
                    (target / ".git").exists()
                except OSError:
                    pass
                else:
                    self.skipTest(
                        "this environment cannot provoke a permission error"
                    )
                with mock.patch.dict(os.environ, {}, clear=False):
                    os.environ.pop(paths.ENV_REPO_ROOT, None)
                    root = paths.repo_root(skill_dir=target, cwd=target)
            finally:
                os.chmod(locked, mode)
            self.assertEqual(root, repo.resolve())


class TestCli(unittest.TestCase):
    def test_the_root_is_printed_when_there_is_one(self):
        with tempfile.TemporaryDirectory() as tmp:
            repo = _make_repo(Path(tmp) / "repo")
            stdout = io.StringIO()
            with mock.patch.dict(os.environ, {paths.ENV_REPO_ROOT: str(repo)}):
                with contextlib.redirect_stdout(stdout):
                    self.assertEqual(paths.main(["repo-root"]), 0)
            self.assertEqual(stdout.getvalue(), f"{repo.resolve()}\n")

    def test_the_command_exits_one_when_there_is_no_repository(self):
        """No repository anywhere: nothing on stdout, one line on stderr, exit 1."""
        with tempfile.TemporaryDirectory() as tmp:
            skill = Path(tmp) / "skill"
            skill.mkdir()
            stdout = io.StringIO()
            stderr = io.StringIO()
            previous = os.getcwd()
            try:
                os.chdir(tmp)
                with mock.patch.object(paths, "SKILL_DIR", skill):
                    with mock.patch.dict(os.environ, {}, clear=False):
                        os.environ.pop(paths.ENV_REPO_ROOT, None)
                        with contextlib.redirect_stdout(stdout):
                            with contextlib.redirect_stderr(stderr):
                                self.assertEqual(paths.main(["repo-root"]), 1)
            finally:
                os.chdir(previous)
            self.assertEqual(stdout.getvalue(), "")
            self.assertEqual(stderr.getvalue().splitlines(), ["no repository found"])

    def test_an_unknown_argument_is_a_usage_error(self):
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            with contextlib.redirect_stderr(stderr):
                self.assertEqual(paths.main(["not-a-command"]), 2)
        self.assertEqual(stdout.getvalue(), "")
        self.assertEqual(len(stderr.getvalue().splitlines()), 1)
