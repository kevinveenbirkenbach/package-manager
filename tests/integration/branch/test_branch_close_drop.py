from __future__ import annotations

import os
import shlex
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.branch import close_branch, drop_branch, open_branch
from pkgmgr.actions.branch.tips import delete_at
from pkgmgr.cli.commands.branch import handle_branch
from pkgmgr.core.git.commands import push
from tests.support.git_sandbox import AUTHOR, git, isolated_root, origin_and_repo
from tests.support.programs import patch_in


class BranchFixture:
    def setUp(self) -> None:
        self.root = isolated_root(self, AUTHOR)
        self.origin, self.repo = origin_and_repo(self.root)

    def _commit(self, repo: str, name: str) -> str:
        with open(os.path.join(repo, name), "a", encoding="utf-8") as fh:
            fh.write(name)
        git(repo, "add", name)
        git(repo, "commit", "-m", name)
        return git(repo, "rev-parse", "HEAD")

    def _feature(self, local_only: bool = False) -> str:
        git(self.repo, "checkout", "-b", "feat")
        sha = self._commit(self.repo, "feature.txt")
        if not local_only:
            git(self.repo, "push", "-u", "origin", "feat")
        return sha

    def _teammate_pushes(self) -> str:
        mate = os.path.join(self.root, "mate")
        git(self.root, "clone", "-b", "feat", self.origin, mate)
        sha = self._commit(mate, "teammate.txt")
        git(mate, "push", "origin", "feat")
        return sha

    def _late_commit(self) -> str:
        tree = git(self.repo, "rev-parse", "feat^{tree}")
        late = git(self.repo, "commit-tree", "-p", "feat", "-m", "late", tree)
        git(self.repo, "update-ref", "refs/heads/feat", late)
        return late

    def _refs(self) -> tuple[str, ...]:
        return (
            git(self.repo, "symbolic-ref", "-q", "HEAD"),
            git(self.repo, "for-each-ref", "refs/heads", "refs/tags"),
            git(self.origin, "for-each-ref"),
        )

    def _branches(self, repo: str) -> list[str]:
        return git(
            repo, "for-each-ref", "--format=%(refname:lstrip=2)", "refs/heads"
        ).split()

    def _holds(self, sha: str) -> str:
        return git(self.origin, "for-each-ref", "--contains", sha)

    def _close(self, name: str | None = None) -> None:
        close_branch(name, cwd=self.repo, force=True)

    def _drop(self, name: str | None = None) -> None:
        drop_branch(name, cwd=self.repo, force=True)

    def _both(self):
        for action in (self._close, self._drop):
            with self.subTest(action=action.__name__):
                yield action


class TestClose(BranchFixture, unittest.TestCase):
    def test_the_branch_ends_in_the_base_and_nowhere_else(self) -> None:
        for local_only in (False, True):
            with self.subTest(local_only=local_only):
                sha = self._feature(local_only)

                self._close()

                self.assertEqual(self._branches(self.repo), ["main"])
                self.assertEqual(self._branches(self.origin), ["main"])
                self.assertIn("refs/heads/main", self._holds(sha))
                parents = git(self.repo, "log", "-1", "--format=%P").split()
                self.assertEqual(parents[1:], [sha])

    def test_a_tag_of_the_same_name_is_not_what_gets_merged(self) -> None:
        git(self.repo, "tag", "feat")
        sha = self._feature(local_only=True)
        git(self.repo, "push", "-u", "origin", "refs/heads/feat")

        self._close("feat")

        self.assertIn("refs/heads/main", self._holds(sha))
        self.assertEqual(self._branches(self.origin), ["main"])

    def test_commits_origin_does_not_have_yet_are_merged_as_well(self) -> None:
        self._feature()
        sha = self._commit(self.repo, "unpushed.txt")

        self._close()

        self.assertIn("refs/heads/main", self._holds(sha))
        self.assertEqual(self._branches(self.repo), ["main"])
        self.assertEqual(self._branches(self.origin), ["main"])

    def test_a_commit_made_while_closing_survives(self) -> None:
        self._feature()
        late = []

        def and_then(*args, **kwargs) -> None:
            push(*args, **kwargs)
            late.append(self._late_commit())

        with (
            patch_in(
                "pkgmgr.actions.branch.close_branch", "push", side_effect=and_then
            ),
            self.assertRaisesRegex(RuntimeError, "new commits meanwhile"),
        ):
            self._close()

        self.assertEqual(git(self.repo, "rev-parse", "refs/heads/feat"), late[0])
        self.assertEqual(self._branches(self.origin), ["feat", "main"])

    def test_a_commit_pushed_while_closing_survives(self) -> None:
        self._feature()
        theirs = []

        def and_then(*args, **kwargs) -> None:
            delete_at(*args, **kwargs)
            theirs.append(self._teammate_pushes())

        with (
            patch(
                "pkgmgr.actions.branch.tips.delete_at",
                side_effect=and_then,
            ),
            self.assertRaisesRegex(RuntimeError, "origin"),
        ):
            self._close()

        self.assertIn("refs/heads/feat", self._holds(theirs[0]))


class TestDrop(BranchFixture, unittest.TestCase):
    def test_the_current_branch_can_be_dropped(self) -> None:
        self._feature()

        self._drop()

        self.assertEqual(
            git(self.repo, "symbolic-ref", "-q", "HEAD"), "refs/heads/main"
        )
        self.assertEqual(self._branches(self.repo), ["main"])
        self.assertEqual(self._branches(self.origin), ["main"])

    def test_work_that_was_never_pushed_stays(self) -> None:
        for local_only in (True, False):
            with self.subTest(older_commits_local_only=local_only):
                self._feature(local_only)
                self._commit(self.repo, "unpushed.txt")
                before = self._refs()

                with self.assertRaisesRegex(RuntimeError, "Push or merge it first"):
                    self._drop()

                self.assertEqual(self._refs(), before)
                git(self.repo, "checkout", "main")
                git(self.repo, "branch", "-D", "feat")

    def test_the_offered_command_names_the_branch_and_nothing_else(self) -> None:
        name = "x;touch$IFS'gone'"
        git(self.repo, "checkout", "-b", name)
        self._commit(self.repo, "unpushed.txt")

        with self.assertRaises(RuntimeError) as refused:
            self._drop(name)

        command = str(refused.exception).rpartition(": ")[2]
        self.assertEqual(shlex.split(command), ["git", "branch", "-D", "--", name])

    def test_a_repository_without_origin_loses_the_local_branch_only(self) -> None:
        git(self.repo, "branch", "feat")
        git(self.repo, "remote", "remove", "origin")

        self._drop("feat")

        self.assertEqual(self._branches(self.repo), ["main"])

    def test_the_question_counts_the_commits_that_would_be_lost(self) -> None:
        self._feature()
        self._commit(self.repo, "second.txt")
        git(self.repo, "push", "origin", "feat")

        alone = self._declined_question()
        git(self.repo, "branch", "copy", "feat")
        copied = self._declined_question()

        self.assertIn("2 commits", alone)
        self.assertNotIn("2 commits", copied)

    def _declined_question(self) -> str:
        with (
            patch("builtins.input", return_value="n") as asked,
            self.assertRaises(RuntimeError),
        ):
            drop_branch("feat", cwd=self.repo)
        return asked.call_args.args[0]

    def test_a_commit_that_lands_while_the_question_waits_is_kept(self) -> None:
        self._feature()
        late = []

        def answer(_question: str) -> str:
            late.append(self._late_commit())
            return "y"

        with (
            patch("builtins.input", side_effect=answer),
            self.assertRaisesRegex(RuntimeError, "new commits meanwhile"),
        ):
            drop_branch("feat", cwd=self.repo)

        self.assertEqual(git(self.repo, "rev-parse", "refs/heads/feat"), late[0])
        self.assertEqual(self._branches(self.origin), ["feat", "main"])


class TestRefusals(BranchFixture, unittest.TestCase):
    def test_commits_only_origin_has_stop_both(self) -> None:
        self._feature()
        self._teammate_pushes()
        before = self._refs()

        for action in self._both():
            with self.assertRaisesRegex(RuntimeError, "origin/feat.*git pull"):
                action("feat")
            self.assertEqual(self._refs(), before)

    def test_the_base_branch_is_never_deleted(self) -> None:
        before = self._refs()

        for action in self._both():
            for name in (None, "main"):
                with self.assertRaisesRegex(RuntimeError, "main"):
                    action(name)
            self.assertEqual(self._refs(), before)

    def test_a_mistyped_base_is_refused_and_never_replaced(self) -> None:
        self._feature()
        git(self.repo, "branch", "-m", "main", "master")
        before = self._refs()

        for action in (open_branch, close_branch, drop_branch):
            with (
                self.subTest(action=action.__name__),
                patch("builtins.input", return_value="y"),
                redirect_stdout(StringIO()),
                self.assertRaisesRegex(RuntimeError, "'relese'"),
            ):
                action("feat", base_branch="relese", cwd=self.repo)
            self.assertEqual(self._refs(), before)

    def test_a_detached_head_needs_a_name(self) -> None:
        git(self.repo, "checkout", "--detach")

        for action in self._both():
            with self.assertRaisesRegex(RuntimeError, "[Nn]ame the branch"):
                action()

    def test_an_unknown_branch_is_named(self) -> None:
        for action in self._both():
            with self.assertRaisesRegex(RuntimeError, "no local branch 'typo'"):
                action("typo")

    def test_a_no_or_a_closed_input_changes_nothing_and_fails(self) -> None:
        self._feature()
        before = self._refs()

        for action in (close_branch, drop_branch):
            for answer in ("n", EOFError):
                with (
                    self.subTest(action=action.__name__, answer=repr(answer)),
                    patch("builtins.input", side_effect=[answer]),
                    redirect_stdout(StringIO()),
                    self.assertRaisesRegex(RuntimeError, "nothing was changed"),
                ):
                    action("feat", cwd=self.repo)
                self.assertEqual(self._refs(), before)


class TestDeletion(BranchFixture, unittest.TestCase):
    def _section(self) -> bool:
        with open(os.path.join(self.repo, ".git", "config")) as fh:
            return '[branch "feat"]' in fh.read()

    def _late_commit_survives(self, action) -> None:
        self._feature()
        late = []

        def and_then(_cwd: str) -> dict[str, str]:
            late.append(self._late_commit())
            return {}

        with (
            patch("pkgmgr.actions.branch.tips._held_branches", side_effect=and_then),
            self.assertRaisesRegex(RuntimeError, "new commits meanwhile"),
        ):
            action()

        self.assertEqual(git(self.repo, "rev-parse", "refs/heads/feat"), late[0])
        self.assertIn("feat", self._branches(self.origin))
        self.assertTrue(self._section())

    def test_close_keeps_a_commit_made_right_before_the_deletion(self) -> None:
        self._late_commit_survives(self._close)

    def test_drop_keeps_a_commit_made_right_before_the_deletion(self) -> None:
        self._late_commit_survives(self._drop)

    def test_the_section_of_the_branch_goes_with_it(self) -> None:
        for action in self._both():
            self._feature()
            self.assertTrue(self._section())

            action()

            self.assertFalse(self._section())

    def test_a_branch_of_another_worktree_stays(self) -> None:
        self._feature()
        git(self.repo, "checkout", "main")
        git(self.repo, "worktree", "add", os.path.join(self.root, "tree"), "feat")

        for action in self._both():
            with self.assertRaisesRegex(RuntimeError, "checked out in"):
                action("feat")
            self.assertIn("feat", self._branches(self.repo))


class TestCommandLine(BranchFixture, unittest.TestCase):
    def test_a_conflict_ends_with_what_git_said(self) -> None:
        self._feature()
        git(self.repo, "checkout", "main")
        with open(os.path.join(self.repo, "feature.txt"), "w") as fh:
            fh.write("something else")
        git(self.repo, "add", "feature.txt")
        git(self.repo, "commit", "-m", "same file")
        git(self.repo, "push", "origin", "main")
        os.chdir(self.repo)
        args = SimpleNamespace(subcommand="close", name="feat", force=True)
        said = StringIO()

        with redirect_stderr(said), self.assertRaises(SystemExit) as stopped:
            handle_branch(args, SimpleNamespace())

        self.assertEqual(stopped.exception.code, 1)
        self.assertIn("CONFLICT", said.getvalue())
        self.assertEqual(self._branches(self.origin), ["feat", "main"])


if __name__ == "__main__":
    unittest.main()
