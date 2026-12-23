from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pkgmgr.actions.gc.risk.sources import store_items as store_module
from pkgmgr.actions.gc.risk.sources.store_items import (
    KEPT_CLONE,
    borrowers,
    clones,
    delete_store,
    store_items,
)
from tests.support.git_sandbox import (
    git,
    isolated_root,
    origin_and_repo,
    removed_submodule,
)

OLD = 1_577_836_800


def write(path: str, text: str) -> None:
    with open(path, "w") as fh:
        fh.write(text)


class TestStoreItems(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {"GIT_ALLOW_PROTOCOL": "file"})
        _, self.repo = origin_and_repo(self.root)

    def clone(self, *parts: str) -> str:
        path = os.path.join(self.repo, *parts)
        git(self.root, "clone", "--shared", self.repo, path)
        return path

    def plan(self, *others: str) -> dict[str, dict]:
        items, warnings = store_items([self.repo, *others])
        self.assertEqual(warnings, [])
        return {entry["name"]: entry for entry in items}

    def other_root(self) -> str:
        other = os.path.join(self.root, "other")
        git(self.root, "init", "-b", "main", other)
        return other

    def borrow(self, checkout: str) -> None:
        info = os.path.join(checkout, ".git", "objects", "info")
        os.makedirs(info, exist_ok=True)
        write(
            os.path.join(info, "alternates"),
            os.path.join(self.repo, ".git", "objects") + "\n",
        )

    def objects(self, plan: dict[str, dict]) -> dict:
        return plan[os.path.join(self.repo, ".git", "objects")]

    def loose(self) -> str:
        counts = git(self.repo, "count-objects", "-v").splitlines()
        return next(line for line in counts if line.startswith("count: "))

    def assert_skipped(self, entry: dict, result: str) -> None:
        self.assertEqual(entry["risk"], "high")
        forged = {**entry, "risk": "medium", "borrowed_by": []}
        for planned in (entry, forged):
            self.assertTrue(delete_store(planned).startswith(result))

    def assert_never_pruned(self, entry: dict) -> None:
        before = self.loose()
        self.assert_skipped(entry, "skipped: objects")
        self.assertEqual(self.loose(), before)

    def test_borrowed_repo_is_high_and_never_pruned(self) -> None:
        clone = self.clone(".worktrees", "feature", "side")
        entry = self.objects(self.plan())
        self.assertEqual(entry["borrowed_by"], [clone])
        self.assertIn(clone, entry["reason"])
        self.assert_never_pruned(entry)

    def test_objects_borrowed_by_another_root_name_it(self) -> None:
        other = self.other_root()
        self.borrow(other)
        entry = self.objects(self.plan(other))
        self.assertEqual(entry["borrowed_by"], [other])
        self.assert_never_pruned(entry)

    def test_unborrowed_objects_are_high_and_never_pruned(self) -> None:
        entry = self.objects(self.plan())
        self.assertEqual(entry["borrowed_by"], [])
        self.assertGreater(entry["size_bytes"], 0)
        self.assertNotEqual(self.loose(), "count: 0")
        self.assert_never_pruned(entry)

    def test_borrowers_maps_objects_dir_to_clones(self) -> None:
        side = self.clone(".worktrees", "feature", "side")
        state = self.clone(".state", "job")
        objects = os.path.join(self.repo, ".git", "objects")
        self.assertEqual(borrowers([self.repo]), {objects: [state, side]})

    def assert_kept(self, entry: dict, *paths: str) -> None:
        self.assert_skipped(entry, "skipped: a clone is never")
        for path in (entry["path"], *paths):
            self.assertTrue(os.path.lexists(path), path)

    def test_clean_pushed_clone_is_high_for_outside_borrowers(self) -> None:
        clone = self.clone(".state", "job")
        entry = self.plan()[clone]
        self.assertEqual(entry["reason"], KEPT_CLONE)
        self.assert_kept(entry)

    def test_clone_with_ignored_secret_is_high_and_kept(self) -> None:
        clone = self.clone(".state", "job")
        write(os.path.join(clone, ".git", "info", "exclude"), ".env\n")
        secret = os.path.join(clone, ".env")
        write(secret, "PLACEHOLDER=1\n")
        entry = self.plan()[clone]
        self.assertIn("ignored", entry["reason"])
        self.assert_kept(entry, secret)

    def test_clone_with_the_history_of_a_removed_submodule_is_not_called_clean(
        self,
    ) -> None:
        clone = self.clone(".state", "job")
        modules = removed_submodule(clone, os.path.join(self.root, "origin.git"))
        self.assertIn(modules, self.plan()[clone]["reason"])

    def test_clone_with_dirty_linked_worktree_is_kept(self) -> None:
        clone = self.clone(".worktrees", "lane")
        linked = os.path.join(self.root, "lane-linked")
        git(clone, "worktree", "add", "-b", "lane", linked)
        write(os.path.join(linked, "draft.txt"), "x")
        admin = os.path.join(clone, ".git", "worktrees", "lane-linked")
        entry = self.plan()[clone]
        self.assert_kept(entry, admin, os.path.join(linked, "draft.txt"))

    def test_clone_filter_config_is_never_run_by_the_plan(self) -> None:
        clone = self.clone(".state", "job")
        write(os.path.join(clone, ".gitattributes"), "a filter=x\n")
        write(os.path.join(clone, "a"), "a")
        git(clone, "add", "a", ".gitattributes")
        git(clone, "commit", "-m", "filtered")
        marker = os.path.join(self.root, "FILTER_RAN")
        git(clone, "config", "filter.x.clean", f"touch {marker}; cat")
        os.utime(os.path.join(clone, "a"), (OLD, OLD))

        with patch.object(store_module, "local_config", return_value=[], create=True):
            entry = self.plan()[clone]

        self.assertFalse(os.path.exists(marker))
        self.assertIn("unstaged", entry["reason"])
        self.assert_kept(entry)

    def test_symlinked_state_base_is_never_descended(self) -> None:
        outside = os.path.join(self.root, "outside")
        victim = os.path.join(outside, "victim")
        git(self.root, "init", "-b", "main", victim)
        os.symlink(outside, os.path.join(self.repo, ".state"))
        os.symlink(outside, os.path.join(self.repo, ".worktrees"))
        self.assertEqual(clones(self.repo), [])
        self.assertNotIn(victim, self.plan())
        self.assertTrue(os.path.isdir(os.path.join(victim, ".git")))

    def test_objects_with_a_recent_objects_hook_never_run_it(self) -> None:
        marker = os.path.join(self.root, "HOOK_RAN")
        git(self.repo, "config", "gc.recentObjectsHook", f"touch {marker}")
        self.assert_never_pruned(self.objects(self.plan()))
        self.assertFalse(os.path.exists(marker))

    def test_clone_with_untracked_file_is_high(self) -> None:
        clone = self.clone(".worktrees", "feature", "side")
        write(os.path.join(clone, "new.txt"), "x")
        entry = self.plan()[clone]
        self.assertEqual(entry["risk"], "high")
        self.assertIn("untracked", entry["reason"])

    def test_clone_with_unpushed_commit_is_high(self) -> None:
        clone = self.clone(".worktrees", "feature", "side")
        git(clone, "switch", "-c", "local")
        write(os.path.join(clone, "local.txt"), "x")
        git(clone, "add", "local.txt")
        git(clone, "commit", "-m", "local")
        entry = self.plan()[clone]
        self.assertEqual(entry["risk"], "high")
        self.assertIn("1 commits on no remote", entry["reason"])

    def test_clone_borrowed_by_another_clone_is_high(self) -> None:
        first = self.clone(".worktrees", "first")
        second = os.path.join(self.repo, ".worktrees", "second")
        git(self.root, "clone", "--shared", first, second)
        entry = self.plan()[first]
        self.assertEqual(entry["risk"], "high")
        self.assertEqual(entry["borrowed_by"], [second])

    def test_linked_worktree_is_no_clone(self) -> None:
        linked = os.path.join(self.repo, ".worktrees", "linked")
        git(self.repo, "worktree", "add", "-b", "linked", linked)
        self.assertNotIn(linked, self.plan())


if __name__ == "__main__":
    unittest.main()
