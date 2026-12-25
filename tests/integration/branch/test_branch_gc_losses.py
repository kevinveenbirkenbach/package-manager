from __future__ import annotations

import io
import os
import shutil
import unittest
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.branch import gc
from pkgmgr.actions.branch.sweep.holds import losses
from pkgmgr.actions.worktree.hooks import DISPOSABLE, FINI_HOOK
from tests.integration.worktree.test_worktree import WorktreeFixture
from tests.support.git_sandbox import git, removed_submodule

TREE_SCOPES = ("worktree", "all")


class LossFixture(WorktreeFixture):
    def _write(self, *parts: str, text: str = "") -> str:
        path = os.path.join(*parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(text)
        return path

    def _ignore(self, *patterns: str) -> None:
        exclude = os.path.join(self.repo, ".git", "info", "exclude")
        with open(exclude, "a", encoding="utf-8") as fh:
            fh.writelines(f"{pattern}\n" for pattern in patterns)

    def _merged(self, **options) -> gc.Item:
        return self._items(self._plan(host_ns=True, cwds={}, **options))["merged"]

    def _purge(
        self, name: str, answer: str, meanwhile: Callable[[], object] | None = None
    ) -> str:
        said = io.StringIO()

        def reply(_prompt: str) -> str:
            if meanwhile:
                meanwhile()
            return answer

        with (
            self._host({}),
            patch("builtins.input", side_effect=reply),
            redirect_stdout(said),
            redirect_stderr(io.StringIO()),
        ):
            self.exit_code = gc.branch_purge(
                [self.repo],
                include=[name],
                exclude=[],
                merged_into=[],
                sizes=False,
                min_age=None,
                hooks={},
            )
        return said.getvalue()


class TestStoppedMerges(LossFixture, unittest.TestCase):
    def test_a_merge_that_stopped_keeps_the_worktree(self) -> None:
        git_dir = git(self.merged_wt, "rev-parse", "--absolute-git-dir")
        head = git(self.merged_wt, "rev-parse", "HEAD")
        for name, words in (
            ("MERGE_AUTOSTASH", "merge in progress"),
            ("NOTES_MERGE_PARTIAL", "notes merge in progress"),
        ):
            with self.subTest(name):
                mark = self._write(git_dir, name, text=f"{head}\n")
                self.assertIn(words, self._merged().skip or "")
                os.unlink(mark)
        self.assertTrue(self._merged().eligible)


class TestIgnoredFiles(LossFixture, unittest.TestCase):
    def _lock_data_directory(self) -> None:
        locked = os.path.dirname(self._write(self.merged_wt, "data", "pg", "base"))
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o700)

    def test_what_nothing_brings_back_keeps_the_worktree(self) -> None:
        self._ignore(".env", ".state/", "data/", "bare/")
        tree = self.merged_wt
        cases = {
            ".env": lambda: self._write(tree, ".env"),
            ".state/clone": lambda: git(tree, "init", "--quiet", ".state/clone"),
            "bare": lambda: git(tree, "init", "--quiet", "--bare", "bare"),
            "data/tor/hs_secret_key": lambda: self._write(
                tree, "data", "tor", "hs_secret_key"
            ),
        }
        for path, create in cases.items():
            create()
            for scope in TREE_SCOPES:
                with self.subTest(path=path, scope=scope):
                    item = self._merged(scope=scope)
                    self.assertIn(path, item.skip or "")
                    self.assertFalse(item.eligible)
            top = os.path.join(tree, path.split("/")[0])
            remove = shutil.rmtree if os.path.isdir(top) else os.unlink
            remove(top)

        self.assertTrue(self._merged().eligible)

    @unittest.skipIf(os.geteuid() == 0, "root reads a mode 0 directory")
    def test_an_unreadable_ignored_directory_keeps_the_worktree(self) -> None:
        self._ignore("data/")
        self._lock_data_directory()

        item = self._merged()

        self.assertIn("data/pg", item.skip or "")

    @unittest.skipIf(os.geteuid() == 0, "root reads a mode 0 directory")
    def test_an_unreadable_untracked_directory_keeps_the_worktree(self) -> None:
        os.makedirs(os.path.join(self.merged_wt, "empty"))
        self.assertTrue(self._merged().eligible)

        self._lock_data_directory()

        item = self._merged()

        self.assertFalse(item.eligible)
        self.assertEqual((item.worktree_state, item.untracked), ("changed", 1))

        self._ignore("data/pg/")

        self.assertIn("data/pg", self._merged().skip or "")
        pins = self._pinned(DISPOSABLE, ["data/pg"])
        self.assertTrue(self._merged(hooks=pins).eligible)

    @unittest.skipIf(os.geteuid() == 0, "root reads a mode 0 directory")
    def test_a_pin_fits_a_closed_directory_that_starts_with_a_space(self) -> None:
        self._ignore(" data/")
        locked = os.path.join(self.merged_wt, " data")
        os.mkdir(locked, 0)
        self.addCleanup(os.chmod, locked, 0o700)

        item = self._merged(hooks=self._pinned(DISPOSABLE, [" data"]))

        self.assertTrue(item.eligible, item.skip)

    def test_caches_dependencies_and_links_do_not_keep_it(self) -> None:
        self._ignore("node_modules/", ".venv/", ".cache/", "__pycache__/", "*.pyc")
        self._ignore("build/", "shared.env")
        tree = self.merged_wt
        for parts in (
            ("node_modules", "js-tokens", "index.js"),
            (".venv", "pyvenv.cfg"),
            (".venv", "lib", "token.py"),
            (".cache", "CACHEDIR.TAG"),
            (".cache", "token.json"),
            ("src", "__pycache__", "secrets.py"),
            ("build", "test_no_secrets.cpython-313.pyc"),
        ):
            self._write(tree, *parts)
        os.symlink(self._write(self.root, "shared.env"), f"{tree}/shared.env")
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["merged"]

        self._execute(plan, item)

        self.assertEqual(item.result, "done")
        self.assertFalse(os.path.exists(tree))
        self.assertTrue(os.path.isfile(os.path.join(self.root, "shared.env")))

    def test_a_pinned_path_may_go_and_no_other(self) -> None:
        self._ignore(".env", "app/.env")
        self._write(self.merged_wt, ".env")
        pins = self._pinned(DISPOSABLE, [".env"])

        alone = self._merged(hooks=pins)
        self._write(self.merged_wt, "app", ".env")
        beside = self._merged(hooks=pins)

        self.assertTrue(alone.eligible, alone.skip)
        self.assertIn("app/.env", beside.skip or "")

    def test_a_pinned_path_below_an_ignored_directory_may_go(self) -> None:
        self._ignore("data/")
        self._write(self.merged_wt, "data", "app", ".env")
        self._write(self.merged_wt, "data", ".ssh", "config")
        both = self._pinned(DISPOSABLE, ["data/app/.env", "data/.ssh"])

        self.assertTrue(self._merged(hooks=both).eligible)
        for pin, stays in (("data/app/.env", ".ssh"), ("data/.ssh", "data/app/.env")):
            with self.subTest(pin=pin):
                item = self._merged(hooks=self._pinned(DISPOSABLE, [pin]))
                self.assertIn(stays, item.skip or "")

    def test_a_secret_written_after_the_plan_keeps_the_worktree(self) -> None:
        self._ignore(".env")
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["merged"]
        self._write(self.merged_wt, ".env")

        self._execute(plan, item)

        self.assertTrue(item.result.startswith("skipped"), item.result)
        self.assertTrue(os.path.isfile(os.path.join(self.merged_wt, ".env")))

    def test_a_purge_names_the_loss_and_leaves_the_choice(self) -> None:
        self._ignore(".env")
        self._write(self.dirty_wt, ".env")

        said = self._purge("dirty", "n")
        self.assertIn(".env", said)
        self.assertTrue(os.path.isdir(self.dirty_wt))

        self._purge("dirty", "y")
        self.assertFalse(os.path.exists(self.dirty_wt))

    def test_control_characters_of_a_file_name_are_printed_escaped(self) -> None:
        self._ignore("data/")
        self._write(self.dirty_wt, "data", "\x1b[2J", ".env")

        said = self._purge("dirty", "n")

        self.assertIn("\\x1b[2J", said)
        self.assertNotIn("\x1b", said)

    def test_a_mount_below_the_worktree_keeps_it_even_in_a_purge(self) -> None:
        points = [os.path.join(tree, "m") for tree in (self.merged_wt, self.dirty_wt)]
        table = self._write(
            self.root,
            "mountinfo",
            text="".join(f"36 35 98:0 / {p} rw - ext4 /dev/x rw\n" for p in points),
        )
        with (
            patch.object(losses, "MOUNTINFO", table),
            patch.object(losses, "ignored", wraps=losses.ignored) as walk,
        ):
            item = self._merged()
            self._purge("dirty", "y")

        self.assertIn(points[0], item.skip or "")
        self.assertTrue(os.path.isdir(self.dirty_wt))
        walked = {call.args[0] for call in walk.call_args_list}
        self.assertFalse(walked & {self.merged_wt, self.dirty_wt})


class TestUnseenWork(LossFixture, unittest.TestCase):
    def test_the_history_of_a_removed_submodule_keeps_the_worktree(self) -> None:
        modules = removed_submodule(self.merged_wt, self.origin)
        self.assertEqual(git(self.merged_wt, "status", "--porcelain"), "")

        for scope in TREE_SCOPES:
            with self.subTest(scope=scope):
                item = self._merged(scope=scope)
                self.assertIn(modules, item.skip or "")
                self.assertFalse(item.eligible)

    def test_a_purge_names_the_history_of_a_removed_submodule(self) -> None:
        self._ignore(".env")
        self._write(self.dirty_wt, ".env")
        modules = removed_submodule(self.dirty_wt, self.origin)

        said = self._purge("dirty", "n")

        self.assertIn(modules, said)
        self.assertIn(".env", said)

    def test_an_edit_git_status_hides_keeps_the_worktree(self) -> None:
        for flag in ("skip-worktree", "assume-unchanged"):
            with self.subTest(flag=flag):
                git(self.merged_wt, "update-index", f"--{flag}", "init.txt")
                self._write(self.merged_wt, "init.txt", text=flag)
                self.assertEqual(git(self.merged_wt, "status", "--porcelain"), "")

                item = self._merged()

                self.assertEqual(item.state, "dirty")
                self.assertFalse(item.eligible)
                git(self.merged_wt, "update-index", f"--no-{flag}", "init.txt")

    def test_a_file_a_sparse_checkout_left_out_is_no_edit(self) -> None:
        git(self.merged_wt, "sparse-checkout", "set", "--no-cone", "/merged.txt")
        self.assertFalse(os.path.exists(os.path.join(self.merged_wt, "init.txt")))

        item = self._merged()

        self.assertTrue(item.eligible, item.skip or item.reason)

    def test_work_added_while_the_purge_prompt_waits_is_kept(self) -> None:
        detached = os.path.join(self.root, "wt-detached")
        git(self.repo, "worktree", "add", "--detach", detached, "wip")

        def edit() -> None:
            self._write(self.dirty_wt, "scratch.txt", text="written meanwhile")

        def commit() -> None:
            self._write(detached, "more.txt")
            git(detached, "add", "more.txt")
            git(detached, "commit", "-m", "more")

        for tree, work in ((self.dirty_wt, edit), (detached, commit)):
            with self.subTest(work=work.__name__):
                said = self._purge(tree, "y", work)
                self.assertIn("skipped", said)
                self.assertTrue(os.path.isdir(tree))

    def test_a_hook_the_worktree_defines_but_nobody_pinned_is_named(self) -> None:
        self._pushed_worktree("hooked", f"{FINI_HOOK}:\n\ttrue\n")
        pins = self._pinned(FINI_HOOK, ["true"])

        loose = self._plan(host_ns=True, cwds={}).warnings
        pinned = self._plan(host_ns=True, cwds={}, hooks=pins).warnings

        self.assertTrue([line for line in loose if FINI_HOOK in line], loose)
        self.assertEqual(pinned, [])


class TestStoppedOperations(LossFixture, unittest.TestCase):
    def test_a_stopped_rebase_keeps_the_worktree_with_its_autostash(self) -> None:
        self._write(self.merged_wt, "init.txt", text="edited, never committed")
        editor = {"GIT_SEQUENCE_EDITOR": "sh -c 'echo break > \"$1\"' --"}
        with patch.dict(os.environ, editor):
            git(self.merged_wt, "rebase", "-i", "--autostash", "origin/main")
        self.assertEqual(git(self.merged_wt, "status", "--porcelain"), "")
        self.assertEqual(git(self.merged_wt, "stash", "list"), "")

        for scope in TREE_SCOPES:
            with self.subTest(scope=scope):
                plan = self._plan(host_ns=True, cwds={}, scope=scope)
                item = next(i for i in plan.items if i.worktree == self.merged_wt)
                self.assertIn("rebase", item.skip or "")
                self.assertFalse(item.eligible)


if __name__ == "__main__":
    unittest.main()
