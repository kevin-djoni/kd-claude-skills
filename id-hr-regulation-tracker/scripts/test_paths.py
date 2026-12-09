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
