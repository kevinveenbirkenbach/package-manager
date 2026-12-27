from __future__ import annotations

import os
import shutil
import unittest
from unittest.mock import patch

from pkgmgr.actions.repository.guards.unsaved import unsaved_work
from pkgmgr.cli.context import CLIContext
from tests.support.cli import run_cli
from tests.support.git_sandbox import (
    git,
    isolated_root,
    origin_and_repo,
    removed_submodule,
)


def write(directory: str, name: str, text: str = "") -> None:
    path = os.path.join(directory, name)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as fh:
        fh.write(text)


class DeleteCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        self.base = os.path.join(self.root, "base")
        self.repos: list[dict] = []
        self.ctx = CLIContext(
            config_merged={},
            repositories_base_dir=self.base,
            all_repositories=self.repos,
            binaries_dir=os.path.join(self.root, "bin"),
            user_config_path=os.path.join(self.root, "config.yaml"),
        )

    def _configured(self, name: str, **settings: str) -> str:
        self.repos.append(
            {
                "provider": "github.com",
                "account": "me",
                "repository": name,
                **settings,
            }
        )
        return os.path.join(self.base, "github.com", "me", name)

    def _pushed(self, name: str, **settings: str) -> str:
        path = self._configured(name, **settings)
        os.makedirs(os.path.join(self.root, name))
        os.renames(origin_and_repo(os.path.join(self.root, name))[1], path)
        return path

    def _commit(self, repo: str, name: str) -> None:
        write(repo, name)
        git(repo, "add", name)
        git(repo, "commit", "-m", name)

    def _delete(self, *argv: str) -> tuple[int, str, str]:
        return self._answered("y\n", *argv)

    def _answered(self, typed: str, *argv: str) -> tuple[int, str, str]:
        return run_cli(["delete", *argv], self.ctx, typed)

    def _assert_refused(self, path: str, reason: str) -> None:
        code, out, err = self._delete("demo")
        self.assertEqual((code, os.path.lexists(path)), (1, True))
        self.assertIn(path, err)
        self.assertIn(reason, err)
        self.assertNotIn("[y/N]", out)


class TestDelete(DeleteCase):
    def test_a_pushed_working_copy_goes_after_a_yes(self) -> None:
        path = self._pushed("demo")
        for typed in ("n\n", ""):
            with self.subTest(typed=typed):
                self.assertEqual(self._answered(typed, "demo")[0], 1)
                self.assertTrue(os.path.isdir(path))
        code, out, _ = self._delete("demo")
        self.assertEqual((code, os.path.lexists(path)), (0, False))
        self.assertIn(path, out.partition("[y/N]")[0])

    def test_the_next_repository_is_asked_about_after_a_no(self) -> None:
        kept, free = self._pushed("kept"), self._pushed("free")
        self.assertEqual(self._answered("n\ny\n", "kept", "free")[0], 1)
        self.assertEqual((os.path.exists(kept), os.path.exists(free)), (True, False))

    def test_the_configured_directory_goes_and_no_other_clone(self) -> None:
        older = self._pushed("demo", directory="~/work/demo")
        configured = os.path.expanduser("~/work/demo")
        shutil.copytree(older, configured)
        code, _, _ = self._delete("demo")
        self.assertEqual(code, 0)
        self.assertFalse(os.path.exists(configured))
        self.assertTrue(os.path.isdir(older))

    def test_a_failure_ends_in_exit_code_1_after_every_repository(self) -> None:
        stuck, free = self._pushed("stuck"), self._pushed("free")
        rmtree = shutil.rmtree

        def fail_on_stuck(path: str) -> None:
            if os.path.basename(path) == "stuck":
                raise OSError("device busy")
            rmtree(path)

        with patch("shutil.rmtree", fail_on_stuck):
            code, _, err = self._answered("y\ny\n", "stuck", "free")
        self.assertEqual((code, os.path.exists(free)), (1, False))
        self.assertIn(stuck, err)
        self.assertIn("device busy", err)

    def test_list_prints_what_would_go_and_asks_nothing(self) -> None:
        clean, unsaved = self._pushed("clean"), self._pushed("unsaved")
        write(unsaved, "notes.txt")
        self._configured("absent")
        code, out, _ = self._answered("", "--all", "--list")
        self.assertEqual(code, 0)
        self.assertIn(clean, out)
        self.assertNotIn(unsaved, out)
        self.assertNotIn("absent", out)
        self.assertTrue(os.path.isdir(clean))

    def test_help_says_that_the_directory_goes_and_offers_no_auto_confirm(self) -> None:
        listed = run_cli(["--help"], self.ctx)[1].splitlines()
        line = next(line for line in listed if line.split()[:1] == ["delete"])
        self.assertIn("directory", line)
        self.assertNotIn("link", line)
        detail = " ".join(run_cli(["delete", "--help"], self.ctx)[1].split())
        self.assertNotIn("yes |", detail)
        self.assertIn("git history", detail)


class TestDeleteRefusal(DeleteCase):
    def setUp(self) -> None:
        super().setUp()
        self.path = self._pushed("demo")

    def test_changed_and_untracked_files(self) -> None:
        write(self.path, "notes.txt")
        self._assert_refused(self.path, "notes.txt")
        os.remove(os.path.join(self.path, "notes.txt"))
        write(self.path, "init.txt", "edited")
        self._assert_refused(self.path, "init.txt")

    def test_a_stash(self) -> None:
        write(self.path, "init.txt", "edited")
        git(self.path, "stash", "push")
        self._assert_refused(self.path, "stash")

    def test_commits_on_no_remote(self) -> None:
        git(self.path, "checkout", "-b", "topic")
        self._commit(self.path, "topic.txt")
        git(self.path, "checkout", "main")
        self._assert_refused(self.path, "topic")
        git(self.path, "push", "origin", "topic")
        git(self.path, "checkout", "--detach")
        self._commit(self.path, "loose.txt")
        self._assert_refused(self.path, "detached HEAD")

    def test_git_notes(self) -> None:
        git(self.path, "notes", "add", "-m", "reviewed")
        self._assert_refused(self.path, "notes/commits")

    def test_a_linked_worktree(self) -> None:
        linked = os.path.join(self.root, "linked")
        git(self.path, "worktree", "add", "--detach", linked)
        self._assert_refused(self.path, linked)

    def test_a_clone_inside_it(self) -> None:
        write(self.path, ".git/info/exclude", ".worktrees/\n")
        inner = os.path.join(self.path, ".worktrees", "clone", "inner")
        git(self.root, "clone", os.path.join(self.root, "demo", "origin.git"), inner)
        self._assert_refused(self.path, ".worktrees/clone/inner is a git checkout")

    def test_an_ignored_secret(self) -> None:
        write(self.path, ".git/info/exclude", ".env\ncache/\n")
        write(self.path, "cache/result.txt")
        write(self.path, ".env")
        self._assert_refused(self.path, ".env looks like a secret")
        os.remove(os.path.join(self.path, ".env"))
        self.assertEqual(self._delete("demo")[0], 0)
        self.assertFalse(os.path.exists(self.path))

    def test_a_mounted_directory(self) -> None:
        mount = os.path.join(self.path, "data")
        with patch(
            "pkgmgr.actions.branch.sweep.holds.losses.mount_points",
            return_value=[mount],
        ):
            self._assert_refused(self.path, mount)

    def test_a_submodule(self) -> None:
        head = git(self.path, "rev-parse", "HEAD")
        git(self.path, "update-index", "--add", "--cacheinfo", f"160000,{head},sub")
        git(self.path, "commit", "-m", "sub")
        git(self.path, "push", "origin", "main")
        self._assert_refused(self.path, "submodules")

    def test_the_history_of_a_removed_submodule(self) -> None:
        origin = os.path.join(self.root, "demo", "origin.git")
        self._assert_refused(self.path, removed_submodule(self.path, origin))

    def test_a_stopped_operation(self) -> None:
        self._commit(self.path, "main.txt")
        git(self.path, "checkout", "-b", "topic", "HEAD~1")
        self._commit(self.path, "topic.txt")
        git(self.path, "checkout", "main")
        git(self.path, "push", "origin", "main", "topic")
        ready = shutil.copytree(self.path, os.path.join(self.root, "ready"))
        stop_at_once = ("-c", "sequence.editor=sed -i 1ibreak")
        for name, start in (
            ("merge", ("merge", "--no-commit", "-s", "ours", "topic")),
            ("rebase", (*stop_at_once, "rebase", "-i", "HEAD~1")),
            ("bisect", ("bisect", "start")),
        ):
            with self.subTest(name):
                shutil.rmtree(self.path, ignore_errors=True)
                shutil.copytree(ready, self.path)
                git(self.path, *start)
                self._assert_refused(self.path, name)

    def test_work_that_lands_while_the_question_waits(self) -> None:
        def answer(_question: str) -> str:
            write(self.path, "notes.txt")
            return "y"

        with patch("builtins.input", answer):
            code, _, err = self._delete("demo")
        self.assertEqual((code, os.path.isdir(self.path)), (1, True))
        self.assertIn("notes.txt", err)


class TestDeleteOnlyWhatWasChecked(DeleteCase):
    def test_a_link_on_the_way_is_resolved_before_the_question(self) -> None:
        path = self._pushed("demo")
        parent, real = os.path.dirname(path), os.path.join(self.root, "disk")
        os.rename(parent, real)
        os.symlink(real, parent)

        code, out, err = self._delete("demo")

        self.assertEqual((code, os.listdir(real)), (0, []), err)
        self.assertIn(os.path.join(real, "demo"), out.partition("[y/N]")[0])

    def test_a_folder_that_changed_places_after_the_check_stays(self) -> None:
        path = self._pushed("demo")
        parent, other = os.path.dirname(path), os.path.join(self.root, "other")
        write(other, "demo/thesis.txt", "only copy")
        checks = []

        def and_then(directory: str) -> list:
            found = unsaved_work(directory)
            checks.append(directory)
            if len(checks) == 2:
                os.rename(parent, f"{parent}.away")
                os.symlink(other, parent)
            return found

        with patch(
            "pkgmgr.actions.repository.delete.unsaved_work", side_effect=and_then
        ):
            code, _, err = self._delete("demo")

        self.assertEqual((code, len(checks)), (1, 2), err)
        self.assertIn("was not deleted", err)
        for kept in (f"{other}/demo/thesis.txt", f"{parent}.away/demo/init.txt"):
            self.assertTrue(os.path.isfile(kept), kept)


class TestDeleteOfWhatOthersNeed(DeleteCase):
    def test_a_repository_that_lends_its_objects_stays(self) -> None:
        path = self._pushed("demo")
        borrower = self._configured("borrower")
        git(self.root, "clone", "--shared", path, borrower)

        self._assert_refused(path, f"borrow its git objects: {borrower}")

        git(borrower, "repack", "-a", "-d")
        os.remove(os.path.join(borrower, ".git", "objects", "info", "alternates"))
        self.assertEqual(self._delete("demo")[0], 0)
        git(borrower, "fsck")

    def test_a_list_of_lenders_that_cannot_be_read_keeps_it(self) -> None:
        path = self._pushed("demo")
        other = self._pushed("other")
        os.mkdir(os.path.join(other, ".git", "objects", "info", "alternates"))

        self._assert_refused(path, "nobody can tell who borrows its git objects")


class TestDeleteUnreadable(DeleteCase):
    def test_a_directory_that_is_no_git_repository(self) -> None:
        path = self._configured("demo")
        write(path, "notes.txt")
        self._assert_refused(path, "git repository")

    def test_a_folder_inside_another_repository(self) -> None:
        path = self._configured("demo")
        write(path, "notes.txt")
        git(self.root, "init", self.base)
        self._assert_refused(path, f"{self.base}\n")

    def test_a_repository_git_cannot_read(self) -> None:
        path = self._configured("demo")
        write(path, ".git", "no gitdir line")
        self._assert_refused(path, ".git")

    def test_a_symbolic_link_to_a_repository(self) -> None:
        elsewhere = self._pushed("elsewhere")
        path = self._configured("demo")
        os.symlink(elsewhere, path)
        self._assert_refused(path, elsewhere)
        self.assertTrue(os.path.exists(os.path.join(elsewhere, "init.txt")))


if __name__ == "__main__":
    unittest.main()
