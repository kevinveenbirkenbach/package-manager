import unittest
from unittest.mock import patch

from pkgmgr.core.repository.dir import get_repo_dir, resolve_repo_dir
from tests.support.git_sandbox import isolated_root


class TestGetRepoDir(unittest.TestCase):
    def test_builds_path_with_expanded_base_dir(self):
        repo = {"provider": "github.com", "account": "alice", "repository": "demo"}
        with patch(
            "pkgmgr.core.repository.dir.os.path.expanduser",
            return_value="/home/u/repos",
        ):
            result = get_repo_dir("~/repos", repo)

        self.assertEqual(result, "/home/u/repos/github.com/alice/demo")

    def test_exits_with_code_3_if_base_dir_is_none(self):
        repo = {"provider": "github.com", "account": "alice", "repository": "demo"}
        with self.assertRaises(SystemExit) as ctx:
            get_repo_dir(None, repo)  # type: ignore[arg-type]

        self.assertEqual(ctx.exception.code, 3)

    def test_exits_with_code_3_if_repo_is_invalid_type(self):
        with self.assertRaises(SystemExit) as ctx:
            get_repo_dir("/repos", None)  # type: ignore[arg-type]

        self.assertEqual(ctx.exception.code, 3)


class TestResolveRepoDir(unittest.TestCase):
    def test_a_relative_path_counts_from_the_current_directory(self):
        root = isolated_root(self, {})
        entry = {"provider": "github.com", "account": "alice", "repository": "demo"}

        for base, directory, expected in (
            ("/repos", ".", root),
            ("/repos", "work/demo", f"{root}/work/demo"),
            ("repos", None, f"{root}/repos/github.com/alice/demo"),
        ):
            with self.subTest(base=base, directory=directory):
                found = resolve_repo_dir(base, {**entry, "directory": directory})

                self.assertEqual(found, expected)
