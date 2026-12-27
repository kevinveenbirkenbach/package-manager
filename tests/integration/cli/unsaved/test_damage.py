from __future__ import annotations

import os
import unittest
from collections.abc import Callable
from dataclasses import replace
from unittest.mock import patch

from pkgmgr.actions.branch.sweep.worktrees import _worktrees
from pkgmgr.actions.repository.guards import checkouts
from tests.integration.cli.unsaved._case import UnsavedCase
from tests.integration.repository.test_repository_delete import write
from tests.support.cli import run_cli
from tests.support.git_sandbox import git


def _closed(place: str) -> Callable[[str], object]:
    listed = os.scandir

    def scandir(folder: str) -> object:
        if str(folder).endswith(f"/demo/{place}"):
            raise PermissionError(13, "Permission denied", folder)
        return listed(folder)

    return scandir


class DamageCase(UnsavedCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self._pushed("demo")

    def _assert_unreadable(self, reason: str) -> None:
        """
        Args:
            reason: what both commands have to say about demo.
        """
        entry = self._json("demo")["demo"]
        self.assertEqual(entry["state"], "unreadable")
        self.assertIn(reason, entry["reason"])
        self.assertEqual(self._unsaved("demo")[0], 1)
        self.assertIn(reason, self._refused("demo"))


class TestWhatGitPassesOver(DamageCase):
    def test_a_branch_whose_file_is_empty(self) -> None:
        git(self.path, "branch", "feature/idea")
        write(self.path, "notes.txt")
        write(self.path, ".git/refs/heads/feature/idea")
        self._assert_unreadable("git cannot read refs/heads/feature/idea")
        places = self._json()["demo"]["places"]
        self.assertEqual(places[0]["losses"][0]["names"], ["notes.txt"])

    def test_a_stash_whose_file_is_empty(self) -> None:
        write(self.path, "init.txt", "edited")
        git(self.path, "stash", "push")
        write(self.path, ".git/refs/stash")
        self._assert_unreadable("git cannot read refs/stash")

    def test_a_branch_whose_commit_is_missing(self) -> None:
        commit = "0123456789" * 4
        write(self.path, ".git/refs/heads/idea", f"{commit}\n")
        self._assert_unreadable(f"cannot be read: fatal: bad object {commit}")

    def test_a_lock_that_was_left_behind_is_no_branch(self) -> None:
        write(self.path, ".git/refs/heads/idea.lock")
        self.assertEqual(self._states(), {"demo": "clean"})

    def test_a_worktree_whose_entry_is_empty(self) -> None:
        linked = self._linked(self.path, os.path.join(self.root, "two"), "-b", "two")
        write(linked, "notes.txt")
        write(self.path, ".git/worktrees/two/gitdir")
        self._assert_unreadable("its worktree two names no folder")
        os.remove(os.path.join(self.path, ".git", "worktrees", "two", "gitdir"))
        self._assert_unreadable("its worktree two names no folder")

    def test_a_worktree_whose_entry_is_no_path(self) -> None:
        linked = self._linked(self.path, os.path.join(self.root, "two"), "-b", "two")
        write(linked, "notes.txt")
        for content in ("\n", "\0" * 40, f"{linked}\0\0"):
            write(self.path, ".git/worktrees/two/gitdir", content)
            for folder in (self.root, self.path):
                with self.subTest(content=content, folder=folder):
                    os.chdir(folder)
                    self._assert_unreadable("its worktree two names no folder")

    def test_a_worktree_whose_full_path_git_does_not_know(self) -> None:
        linked = self._linked(self.path, os.path.join(self.root, "two"), "-b", "two")
        write(linked, "notes.txt")
        listed = [replace(tree, path=f"x/{tree.path}") for tree in _worktrees(linked)]
        with patch(f"{checkouts.__name__}._worktrees", return_value=listed):
            entry = self._json("demo")["demo"]
        self.assertEqual(entry["state"], "unreadable")
        self.assertIn("git does not know the full path", entry["reason"])
        self.assertEqual(entry["unchecked"], [])

    def test_a_file_beside_the_entries_of_worktrees(self) -> None:
        self._linked(self.path, os.path.join(self.root, "two"), "-b", "two")
        write(self.path, ".git/worktrees/.DS_Store", "x")
        self.assertEqual(self._states(), {"demo": "clean"})

    def test_a_branch_or_stash_that_only_its_log_names(self) -> None:
        git(self.path, "branch", "idea")
        write(self.path, "init.txt", "edited")
        git(self.path, "stash", "push")
        git(self.path, "pack-refs", "--all")
        saved = git(self.path, "rev-parse", "main")
        write(self.path, ".git/packed-refs")
        write(self.path, ".git/refs/heads/main", f"{saved}\n")
        self._assert_unreadable("git cannot read refs/heads/idea")
        self._assert_unreadable("git cannot read refs/stash")

    def test_a_branch_that_was_deleted_is_no_damage(self) -> None:
        git(self.path, "branch", "idea")
        git(self.path, "branch", "-D", "idea")
        write(self.path, "init.txt", "edited")
        git(self.path, "stash", "push")
        git(self.path, "stash", "drop")
        self.assertEqual(self._states(), {"demo": "clean"})

    def test_a_name_for_a_branch_that_is_gone(self) -> None:
        git(self.path, "symbolic-ref", "refs/heads/alias", "refs/heads/gone")
        self.assertEqual(self._states(), {"demo": "clean"})

    def test_a_folder_too_deep_to_walk_stops_no_other_repository(self) -> None:
        write(self._pushed("work"), "notes.txt")
        walk = os.walk

        def too_deep(top: str, **options: object) -> object:
            if top.endswith("/demo/.git/refs/heads"):
                raise RecursionError("maximum recursion depth exceeded")
            return walk(top, **options)

        with patch("os.walk", too_deep):
            self._assert_unreadable("maximum recursion depth exceeded")
            self.assertEqual(self._states(), {"demo": "unreadable", "work": "unsaved"})

    def test_a_tracked_folder_that_cannot_be_listed(self) -> None:
        self._commit(self.path, "src/tool/a.txt")
        git(self.path, "push", "origin", "main")
        for place in ("src", "src/tool"):
            with self.subTest(place=place), patch("os.scandir", _closed(place)):
                self._assert_unreadable(f"git cannot list {place}")

    def test_a_history_that_is_not_the_real_one(self) -> None:
        git(self.path, "checkout", "-b", "idea")
        self._commit(self.path, "idea.txt")
        saved, only_here = git(self.path, "rev-parse", "main", "idea").split()
        write(self.path, ".git/info/grafts", "# none\n\n")
        self.assertEqual(self._states(), {"demo": "unsaved"})
        write(self.path, ".git/info/grafts", f"{saved} {only_here}\n{only_here}\n")
        self._assert_unreadable("info/grafts hides its real history")

    def test_a_git_directory_that_borrows_another_one(self) -> None:
        clean = self._pushed("clean")
        write(self.path, "init.txt", "edited")
        git(self.path, "stash", "push")
        write(self.path, ".git/commondir", f"{clean}/.git\n")
        self.assertEqual(self._states("demo"), {"demo": "unreadable"})


class TestRefsOutsideOfTheBranches(DamageCase):
    def test_any_ref_whose_file_is_empty(self) -> None:
        for ref in ("refs/wip/x", "refs/keep", "refs/worktree/x"):
            with self.subTest(ref=ref):
                git(self.path, "update-ref", ref, "HEAD")
                self.assertEqual(self._states(), {"demo": "clean"})
                write(self.path, f".git/{ref}")
                self._assert_unreadable(f"git cannot read {ref}")
                os.remove(os.path.join(self.path, ".git", ref))

    def test_a_note_that_only_its_log_names(self) -> None:
        git(self.path, "notes", "add", "-m", "reviewed")
        git(self.path, "pack-refs", "--all")
        saved = git(self.path, "rev-parse", "main")
        write(self.path, ".git/packed-refs")
        write(self.path, ".git/refs/heads/main", f"{saved}\n")
        self._assert_unreadable("git cannot read refs/notes/commits")

    def test_refs_that_git_removed_are_no_damage(self) -> None:
        git(self.path, "config", "core.logAllRefUpdates", "always")
        for ref in ("refs/wip/x", "refs/worktree/x"):
            git(self.path, "update-ref", ref, "HEAD")
            git(self.path, "update-ref", "-d", ref)
        git(self.path, "bisect", "start", "HEAD")
        git(self.path, "bisect", "reset")
        self.assertEqual(self._states(), {"demo": "clean"})

    def _loose_commit(self) -> str:
        tree = git(self.path, "rev-parse", "HEAD^{tree}")
        return git(self.path, "commit-tree", "-p", "HEAD", "-m", "loose", tree)

    def test_a_ref_that_only_a_worktree_has(self) -> None:
        linked = self._linked(self.path, os.path.join(self.root, "two"), "-b", "two")
        git(linked, "update-ref", "refs/worktree/x", "HEAD")
        write(self.path, ".git/worktrees/two/refs/worktree/y.lock")
        self.assertEqual(self._states(), {"demo": "clean"})

        git(linked, "update-ref", "refs/worktree/x", self._loose_commit())

        self.assertEqual(
            self._json()["demo"]["places"],
            [
                {
                    "directory": linked,
                    "losses": [{"kind": "commits", "names": ["worktree/x"]}],
                }
            ],
        )
        write(self.path, ".git/worktrees/two/refs/worktree/x")
        entry = self._json()["demo"]
        self.assertEqual(entry["state"], "unreadable")
        self.assertIn("git cannot read refs/worktree/x", entry["reason"])

    def test_a_ref_of_the_main_folder_is_seen_from_a_worktree(self) -> None:
        main = os.path.join(self.root, "main")
        os.rename(self.path, main)
        self._linked(main, self.path, "-b", "two")
        git(main, "update-ref", "refs/worktree/x", "HEAD")
        self.assertEqual(self._states(), {"demo": "clean"})
        git(main, "update-ref", "refs/worktree/x", self._loose_commit())
        places = self._json()["demo"]["places"]
        self.assertEqual([place["directory"] for place in places], [main])


class TestRemotesInTheRepository(DamageCase):
    def setUp(self) -> None:
        super().setUp()
        git(self.path, "checkout", "-b", "idea")
        self._commit(self.path, "idea.txt")

    def test_a_remote_that_goes_with_the_repository_saves_nothing(self) -> None:
        inside = os.path.join(self.path, ".git", "copy one.git")
        git(self.root, "init", "--bare", inside)
        for url in (
            inside,
            ".git/copy one.git",
            f"file://{inside.replace(' ', '%20')}",
            ".",
        ):
            with self.subTest(url=url):
                git(self.path, "remote", "add", "copy", url)
                git(self.path, "push", "copy", "idea")
                git(self.path, "fetch", "copy")
                self.assertEqual(self._states(), {"demo": "unsaved"})
                self.assertIn("idea", self._refused("demo"))
                git(self.path, "remote", "remove", "copy")

    def test_a_remote_elsewhere_on_this_computer_counts(self) -> None:
        outside = os.path.join(self.root, "copy.git")
        git(self.root, "init", "--bare", outside)
        git(self.path, "remote", "add", "copy", outside)
        git(self.path, "push", "copy", "idea")
        self.assertEqual(self._states(), {"demo": "clean"})

    def test_an_address_counts_as_git_rewrites_it(self) -> None:
        outside = os.path.join(self.root, "copy.git")
        inside = os.path.join(self.path, ".git", "copy.git")
        for place, state in ((outside, "clean"), (inside, "unsaved")):
            with self.subTest(place=place):
                git(self.root, "init", "--bare", place)
                rule = f"url.{os.path.dirname(place)}/.insteadOf"
                git(self.path, "config", rule, "short/")
                git(self.path, "remote", "add", "copy", "short/copy.git")
                git(self.path, "push", "copy", "idea")
                git(self.path, "fetch", "copy")
                self.assertEqual(self._states(), {"demo": state})
                git(self.path, "remote", "remove", "copy")
                git(self.path, "config", "--unset", rule)

    def test_what_a_remote_left_behind_counts_no_more(self) -> None:
        git(self.path, "push", "origin", "idea")
        self.assertEqual(self._states(), {"demo": "clean"})
        git(self.path, "config", "--remove-section", "remote.origin")
        self.assertEqual(self._states(), {"demo": "unsaved"})


class TestForeignGround(DamageCase):
    def test_a_link_in_the_git_directory_shows_no_other_file(self) -> None:
        secret = os.path.join(self.root, "secret")
        write(self.root, "secret", "hunter2\n")
        self._linked(self.path, os.path.join(self.root, "two"), "--detach")
        entry = "worktrees/two/gitdir"
        for name in ("index", "packed-refs", "shallow", "info/grafts", entry):
            with self.subTest(name=name):
                place = os.path.join(self.path, ".git", name)
                aside = f"{place}.aside"
                if os.path.exists(place):
                    os.rename(place, aside)
                os.symlink(secret, place)
                self._assert_unreadable(f"{name} in its git directory links to")
                for command in (("unsaved",), ("unsaved", "--json")):
                    _, out, err = run_cli([*command], self.ctx)
                    self.assertNotIn("hunter2", out + err)
                os.remove(place)
                if os.path.exists(aside):
                    os.rename(aside, place)

    def test_a_forged_worktree_hides_no_work(self) -> None:
        write(self.path, "src/new.txt")
        write(self.path, "notes.txt")
        for number, place in enumerate(("nope/../src", "nope/../notes.txt")):
            entry = f".git/worktrees/x{number}"
            write(self.path, f"{entry}/gitdir", f"{self.path}/{place}/.git\n")
            write(self.path, f"{entry}/HEAD", "ref: refs/heads/main\n")
            write(self.path, f"{entry}/commondir", "../..\n")
        found = self._json()["demo"]
        self.assertEqual(found["state"], "unsaved")
        names = found["places"][0]["losses"][0]["names"]
        self.assertEqual(names, ["notes.txt", "src/new.txt"])

    def test_one_odd_branch_name_does_not_stop_the_others(self) -> None:
        git(self.path, "checkout", "-b", "idea\u2028x")
        self._commit(self.path, "idea.txt")
        write(self._pushed("work"), "notes.txt")
        self.assertEqual(self._states(), {"demo": "unsaved", "work": "unsaved"})
        self.assertIn("demo  not pushed: idea\\u2028x", self._unsaved()[1])

    def test_a_branch_that_holds_no_commit_is_named(self) -> None:
        git(self.path, "checkout", "--detach")
        self._commit(self.path, "idea.txt")
        git(self.path, "tag", "-a", "-m", "v1", "v1")
        tag = git(self.path, "rev-parse", "v1")
        git(self.path, "checkout", "main")
        write(self.path, ".git/refs/heads/idea", f"{tag}\n")
        self.assertIn("demo  not pushed: idea", self._unsaved()[1])


if __name__ == "__main__":
    unittest.main()
