from __future__ import annotations

import os
import unittest

from pkgmgr.actions.update.overlap import earlier_ones
from tests.support.cli import repositories_of
from tests.support.git_sandbox import AUTHOR, git, isolated_root, origin_and_repo


class OverlapTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, AUTHOR)

    def _earlier(self, *repos: dict[str, str]) -> list[set[int]]:
        return earlier_ones([*repos], os.path.join(self.root, "base"), [*repos])

    def test_repositories_with_nothing_in_common_wait_for_none(self) -> None:
        repos = repositories_of("alice", "one", "one-more", "two")
        self.assertEqual(self._earlier(*repos), [set(), set(), set()])

    def test_the_same_folder_and_one_inside_the_other_are_shared(self) -> None:
        outer = os.path.join(self.root, "outer")
        os.makedirs(outer)
        os.symlink(outer, os.path.join(self.root, "link"))
        for directory in ("outer", "link", "outer/inner"):
            with self.subTest(directory):
                a, b, c = repositories_of("alice", "a", "b", "c")
                a["directory"] = outer
                c["directory"] = os.path.join(self.root, directory)
                self.assertEqual(self._earlier(a, b, c), [set(), set(), {0}])
                self.assertEqual(self._earlier(c, b, a), [set(), set(), {0}])

    def test_worktrees_of_one_repository_share_its_git_folder(self) -> None:
        _, repo = origin_and_repo(self.root)
        trees = [os.path.join(self.root, name) for name in ("tree-a", "tree-b")]
        for tree in trees:
            git(repo, "worktree", "add", "--detach", tree)
        a, b, c = repositories_of("alice", "a", "b", "c")
        for entry, folder in ((a, trees[0]), (b, trees[1]), (c, repo)):
            entry["directory"] = folder
        self.assertEqual(self._earlier(a, b, c), [set(), {0}, {0, 1}])

    def test_a_link_to_the_git_folder_shares_it(self) -> None:
        _, repo = origin_and_repo(self.root)
        linked = os.path.join(self.root, "linked")
        os.makedirs(linked)
        os.symlink(os.path.join(repo, ".git"), os.path.join(linked, ".git"))
        a, b = repositories_of("alice", "a", "b")
        a["directory"], b["directory"] = repo, linked
        self.assertEqual(self._earlier(a, b), [set(), {0}])

    def test_folders_of_one_repository_share_its_git_folder(self) -> None:
        _, repo = origin_and_repo(self.root)
        a, b, c = repositories_of("alice", "a", "b", "c")
        for entry, folder in ((a, "a"), (b, "b"), (c, "")):
            entry["directory"] = os.path.join(repo, folder)
            os.makedirs(entry["directory"], exist_ok=True)
        self.assertEqual(self._earlier(a, b, c), [set(), {0}, {0, 1}])

    def test_two_that_can_have_the_same_command_are_shared(self) -> None:
        one = repositories_of("alice", "tool")[0]
        for name, alias in (("tool", None), ("other", "tool")):
            with self.subTest(name, alias=alias):
                two = {**repositories_of("bob", name)[0], "alias": alias}
                self.assertEqual(self._earlier(one, two), [set(), {0}])

    def test_an_entry_without_a_usable_folder_waits_for_none(self) -> None:
        nameless = {"provider": "github.com", "account": "alice"}
        broken = {"repository": "broken", "directory": f"{self.root}/nul\0"}
        self.assertEqual(self._earlier({}, nameless, broken), [set(), set(), set()])


if __name__ == "__main__":
    unittest.main()
