from __future__ import annotations

import os
import shutil
import unittest
from unittest.mock import patch

from tests.integration.cli.unsaved._case import EXCLUDE, UnsavedCase
from tests.integration.repository.test_repository_delete import write
from tests.support.cli import run_cli
from tests.support.git_sandbox import git, removed_submodule

KINDS = {
    "edited": ("init.txt is changed", "files", ["init.txt"]),
    "added": ("notes.txt is new", "files", ["notes.txt"]),
    "branch": ("not pushed: feature/idea", "commits", ["feature/idea"]),
    "ref": ("not pushed: wip/idea", "commits", ["wip/idea"]),
    "case": ("INIT.TXT is new", "files", ["INIT.TXT"]),
    "wanted": ("THESIS.MD is new", "files", ["THESIS.MD"]),
    "twin": ("ignored: .env looks like a secret", "ignored", [".env"]),
    "stash": ("stashed changes", "stash", []),
    "note": ("not pushed: notes/commits", "commits", ["notes/commits"]),
    "env": ("ignored: .env looks like a secret", "ignored", [".env"]),
    "rebase": ("rebase in progress", "operation", ["rebase"]),
    "merge": ("notes merge in progress", "operation", ["notes merge"]),
}


class TestWhatItFinds(UnsavedCase):
    def _each_kind(self) -> None:
        paths = {name: self._pushed(name) for name in KINDS}
        write(paths["edited"], "init.txt", "edited")
        write(paths["added"], "notes.txt")
        git(paths["branch"], "checkout", "-b", "feature/idea")
        self._commit(paths["branch"], "idea.txt")
        git(paths["branch"], "checkout", "main")
        git(paths["ref"], "checkout", "--detach")
        self._commit(paths["ref"], "idea.txt")
        git(paths["ref"], "update-ref", "refs/wip/idea", "HEAD")
        git(paths["ref"], "checkout", "main")
        self._ignoring_case(paths["case"], paths["wanted"], paths["twin"])
        write(paths["stash"], "init.txt", "edited")
        git(paths["stash"], "stash", "push")
        git(paths["note"], "notes", "add", "-m", "reviewed")
        write(paths["env"], EXCLUDE, ".env\n")
        write(paths["env"], ".env")
        self._stopped_rebase(paths["rebase"])
        head = git(paths["merge"], "rev-parse", "HEAD")
        write(paths["merge"], ".git/NOTES_MERGE_PARTIAL", f"{head}\n")

    def _ignoring_case(self, case: str, wanted: str, twin: str) -> None:
        self._commit(twin, ".ENV")
        git(twin, "push", "origin", "main")
        for path in (case, wanted, twin):
            git(path, "config", "core.ignorecase", "true")
        write(case, "INIT.TXT")
        write(wanted, EXCLUDE, "*\n!*.md\n")
        write(wanted, "THESIS.MD")
        write(twin, EXCLUDE, ".env\n")
        write(twin, ".env")

    def test_each_kind_of_unsaved_work_is_named(self) -> None:
        self._each_kind()

        code, lines = self._unsaved()

        self.assertEqual(code, 3)
        said = dict(line.split(None, 1) for line in lines[: lines.index("")])
        self.assertEqual(said, {name: text for name, (text, _, _) in KINDS.items()})
        losses = {
            name: entry["places"][0]["losses"] for name, entry in self._json().items()
        }
        expected = {
            name: [{"kind": kind, "names": names}]
            for name, (_, kind, names) in KINDS.items()
        }
        self.assertEqual(losses, expected)

    def test_ignored_entries_are_looked_at(self) -> None:
        write(self._pushed("kept", ignore=True), "notes.txt")
        for argv in ((), ("--all",), ("--string", "kept"), ("kept",)):
            with self.subTest(argv=argv):
                self.assertEqual(self._unsaved(*argv)[0], 3)
                self.assertEqual(self._states(*argv), {"kept": "unsaved"})

    def test_unsaved_and_delete_judge_alike(self) -> None:
        self._each_kind()
        self._more_work()
        self._no_work_but_refused()
        self._pushed("clean")
        no_repository = self._configured("folder")
        write(no_repository, "notes.txt")

        with patch(
            "pkgmgr.actions.branch.sweep.holds.losses.mount_points",
            return_value=[os.path.join(self.base, "github.com/me/mounted/data")],
        ):
            _, out, err = run_cli(["delete", "--all", "--list"], self.ctx)
            states = self._states()

        names = {repo["repository"] for repo in self.repos}
        refused = {name for name in names if f"/{name}' of {name}." in err}
        named = {name for name, state in states.items() if state != "clean"}
        self.assertEqual(
            refused - named, {"linked", "gone", "sub", "mounted", "past", "large"}
        )
        self.assertEqual(named - refused, set())
        self.assertEqual(names - refused, {"clean", "copied"})
        self.assertIn("me/clean", out)

    def _more_work(self) -> None:
        inner = self._pushed("inner")
        write(inner, EXCLUDE, "clones/\n")
        shutil.copytree(self._pushed("copied"), os.path.join(inner, "clones", "copy"))
        loose = self._pushed("loose")
        git(loose, "checkout", "--detach")
        self._commit(loose, "loose.txt")
        write(self._pushed("damaged"), ".git/refs/heads/idea")

    def _no_work_but_refused(self) -> None:
        self._linked(self._pushed("linked"), ".worktrees/two", "-b", "two")
        gone = self._linked(self._pushed("gone"), ".worktrees/two", "-b", "two")
        shutil.rmtree(gone)
        self._submodule(self._pushed("sub"))
        self._pushed("mounted")
        write(self._pushed("large"), ".git/lfs/objects/ab/cd/abcd")
        removed_submodule(
            self._pushed("past"), os.path.join(self.root, "past", "origin.git")
        )

    def test_a_secret_in_a_new_folder_is_named_once(self) -> None:
        path = self._pushed("demo")
        write(path, EXCLUDE, ".env\n*.key\n")
        write(path, "a/b/c/.env")
        write(path, "z/server.key")
        loss = {"kind": "ignored", "names": ["a/b/c/.env", "z/server.key"]}
        self.assertEqual(self._json()["demo"]["places"][0]["losses"], [loss])


class TestLinkedWorktrees(UnsavedCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self._pushed("demo")

    def test_a_linked_worktree_is_looked_into(self) -> None:
        linked = self._linked(self.path, ".worktrees/two", "-b", "feature/two")
        self._commit(linked, "two.txt")
        write(linked, "init.txt", "edited")

        code, lines = self._unsaved()

        self.assertEqual(code, 3)
        self.assertEqual(
            lines[: lines.index("")],
            [
                "demo  not pushed: feature/two",
                "demo  init.txt is changed",
                "      in the worktree feature/two",
            ],
        )
        places = self._json()["demo"]["places"]
        self.assertEqual([place["directory"] for place in places], [self.path, linked])

    def test_each_kind_that_a_worktree_holds_alone_is_named_there(self) -> None:
        linked = self._linked(self.path, os.path.join(self.root, "two"), "--detach")
        self._commit(linked, "loose.txt")
        write(self.path, EXCLUDE, ".env\n")
        write(linked, ".env")
        git(linked, "bisect", "start")

        _, lines = self._unsaved()

        found = "not pushed: the detached HEAD; ignored: .env looks like a secret"
        self.assertEqual(
            lines[: lines.index("")],
            [f"demo  {found}; bisect in progress", f"      in the worktree {linked}"],
        )

    def test_a_clean_worktree_is_no_loss(self) -> None:
        for place in (".worktrees/a/two", "beside", os.path.join(self.root, "three")):
            self._linked(self.path, place, "-b", os.path.basename(place))
        self.assertEqual(self._unsaved()[0], 0)
        self.assertEqual(self._states(), {"demo": "clean"})

    def test_work_beside_a_worktree_in_an_ignored_folder_is_named(self) -> None:
        self._linked(self.path, ".worktrees/a/two", "-b", "two")
        write(self.path, ".worktrees/b/.env")
        loss = self._json()["demo"]["places"][0]["losses"]
        self.assertEqual(loss, [{"kind": "ignored", "names": [".worktrees/b/.env"]}])

    def test_a_worktree_whose_folder_is_gone_is_not_checked(self) -> None:
        shutil.rmtree(self._linked(self.path, ".worktrees/two", "-b", "two"))
        code, lines = self._unsaved()
        self.assertEqual(code, 0)
        self.assertIn("worktrees whose folder is gone (demo),", lines)
        self.assertEqual(self._json()["demo"]["unchecked"], ["worktrees"])

    def test_commits_only_a_worktree_that_is_gone_had_are_named(self) -> None:
        linked = self._linked(self.path, ".worktrees/two", "--detach")
        self._commit(linked, "loose.txt")
        shutil.rmtree(linked)
        code, lines = self._unsaved()
        self.assertEqual(code, 3)
        self.assertIn("demo  not pushed: the detached HEAD", lines)

    def test_a_worktree_that_belongs_to_another_repository_is_not_read(self) -> None:
        other = self._pushed("other")
        write(other, "private.txt")
        self._linked(self.path, os.path.join(self.root, "two"), "-b", "two")
        write(self.path, ".git/worktrees/two/gitdir", f"{other}/.git\n")

        entry = self._json("demo")["demo"]

        self.assertEqual((entry["state"], entry["places"]), ("unreadable", []))
        self.assertIn(f"{other}: it belongs to the git repository", entry["reason"])

    def test_the_checkouts_of_a_bare_repository_are_looked_into(self) -> None:
        bare = os.path.join(self.root, "demo", "origin.git")
        shutil.rmtree(self.path)
        git(bare, "worktree", "add", self.path, "main")
        self.assertEqual(self._states(), {"demo": "unsaved"})
        self.assertEqual(
            self._json()["demo"]["places"][0]["losses"],
            [{"kind": "commits", "names": ["main"]}],
        )


if __name__ == "__main__":
    unittest.main()
