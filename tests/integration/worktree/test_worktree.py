from __future__ import annotations

import io
import json
import os
import shlex
import shutil
import sys
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.branch import gc
from pkgmgr.actions.branch.sweep import probes
from pkgmgr.actions.worktree import hooks
from tests.integration.test_branch_gc import GcFixture, git


class WorktreeFixture(GcFixture):
    def _pushed_worktree(self, name: str, makefile: str | None) -> str:
        git(self.repo, "checkout", "-b", name, "main")
        if makefile is None:
            self._commit(name)
        else:
            with open(os.path.join(self.repo, "Makefile"), "w") as fh:
                fh.write(makefile)
            git(self.repo, "add", "Makefile")
            git(self.repo, "commit", "-m", f"{name} makefile")
        git(self.repo, "push", "origin", name)
        git(self.repo, "checkout", "main")
        path = os.path.join(self.root, f"wt-{name}")
        git(self.repo, "worktree", "add", path, name)
        return path

    def _execute(self, plan: gc.Repo, item: gc.Item) -> None:
        with patch.object(probes, "_process_cwds", return_value={}):
            gc.execute(plan, item)

    def _pinned(self, hook: str, argv: list[str]) -> dict:
        return {os.path.realpath(self.repo): {hook: argv}}


class TestCleanupScopes(WorktreeFixture, unittest.TestCase):
    def test_worktree_scope_removes_pushed_worktree_and_keeps_branch(self) -> None:
        path = self._pushed_worktree("pushed", None)
        plan = self._plan(host_ns=True, cwds={}, scope="worktree")
        items = self._items(plan)

        self.assertNotIn("squashed", items)
        item = items["pushed"]
        self.assertEqual(item.state, "unmerged")
        self.assertEqual(item.unpushed, 0)
        self.assertEqual(item.actions, ["worktree"])
        self.assertEqual(gc._label(item), "REMOVE")
        self._execute(plan, item)

        self.assertEqual(item.result, "done")
        self.assertFalse(os.path.exists(path))
        self.assertNotEqual(git(self.repo, "branch", "--list", "pushed"), "")
        self.assertNotEqual(git(self.origin, "branch", "--list", "pushed"), "")

    def test_worktree_scope_keeps_unpushed_worktree(self) -> None:
        path = self._pushed_worktree("ahead", None)
        with open(os.path.join(path, "more.txt"), "w") as fh:
            fh.write("more")
        git(path, "add", "more.txt")
        git(path, "commit", "-m", "more")
        item = self._items(self._plan(host_ns=True, cwds={}, scope="worktree"))["ahead"]

        self.assertEqual(item.unpushed, 1)
        self.assertEqual(item.actions, [])
        self.assertFalse(item.eligible)

    def test_branch_scope_skips_checked_out_and_takes_free_branches(self) -> None:
        items = self._items(self._plan(host_ns=True, cwds={}, scope="branch"))

        self.assertTrue(items["merged"].skip.startswith("checked out in worktree"))
        self.assertEqual(items["merged"].actions, [])
        self.assertEqual(gc._label(items["merged"]), "SKIP")
        self.assertEqual(
            items["squashed"].actions, ["local-branch", "remote-branch:origin"]
        )
        self.assertTrue(items["squashed"].eligible)

    def test_patch_equivalent_branch_counts_as_merged(self) -> None:
        git(self.repo, "checkout", "-b", "picked", "main")
        self._commit("picked")
        git(self.repo, "push", "origin", "picked")
        sha = git(self.repo, "rev-parse", "HEAD")
        git(self.repo, "checkout", "main")
        self._commit("main-moved")
        git(self.repo, "cherry-pick", sha)
        git(self.repo, "push", "origin", "main")
        item = self._items(self._plan(host_ns=True, cwds={}))["picked"]

        self.assertEqual(item.merged_by, "patch")
        self.assertEqual(item.state, "merged-clean")

    def test_dotdot_behind_a_symlink_never_reaches_another_checkout(self) -> None:
        victim = os.path.join(self.root, "victim")
        os.makedirs(victim)
        git(victim, "init", "--quiet", "-b", "main")
        git(victim, "commit", "--quiet", "--allow-empty", "-m", "unpushed work")
        git(self.repo, "branch", "evil", "main")
        hop = os.path.join(self.repo, "A")
        os.makedirs(os.path.join(hop, "victim"))
        os.symlink(victim, os.path.join(hop, "L"))
        meta = os.path.join(self.repo, ".git", "worktrees", "evil")
        os.makedirs(meta)
        files = {
            os.path.join(hop, "victim", ".git"): f"gitdir: {meta}\n",
            os.path.join(meta, "gitdir"): os.path.join(
                hop, "L", "..", "victim", ".git"
            ),
            os.path.join(meta, "HEAD"): "ref: refs/heads/evil\n",
            os.path.join(meta, "commondir"): "../..\n",
        }
        for name, text in files.items():
            with open(name, "w") as fh:
                fh.write(text + ("" if text.endswith("\n") else "\n"))
        plan = self._plan(host_ns=True, cwds={}, scope="worktree")
        item = self._items(plan)["evil"]

        self._execute(plan, item)

        self.assertNotIn("worktree", item.actions)
        self.assertTrue(os.path.isdir(os.path.join(victim, ".git")))

    def test_pinned_fini_hook_runs_before_removal(self) -> None:
        marker = os.path.join(self.root, "fini-ran")
        path = self._pushed_worktree("hooked", None)
        pins = self._fini_pins(["touch", marker])
        plan = self._plan(host_ns=True, cwds={}, scope="worktree", hooks=pins)
        item = self._items(plan)["hooked"]

        self.assertEqual(item.actions, ["hook:worktree-fini", "worktree"])
        self._execute(plan, item)

        self.assertEqual(item.result, "done")
        self.assertTrue(os.path.exists(marker))
        self.assertFalse(os.path.exists(path))

    def _fini_pins(self, argv: list[str]) -> dict:
        return self._pinned("worktree-fini", argv)

    def _cleanup_merged_forged_to(self, target: str) -> dict:
        meta = os.path.join(self.repo, ".git", "worktrees", "wt-merged")
        with open(os.path.join(meta, "gitdir"), "w") as fh:
            fh.write(os.path.join(target, ".git") + "\n")
        pins = self._fini_pins(["touch", "{path}/fini-ran"])
        out = io.StringIO()
        with self._host({}), redirect_stdout(out), redirect_stderr(io.StringIO()):
            gc.cleanup(
                [self.repo],
                scope="worktree",
                apply=True,
                as_json=True,
                include=["merged"],
                exclude=[],
                merged_into=[],
                sizes=False,
                min_age=None,
                hooks=pins,
            )
        return json.loads(out.getvalue())["repos"][0]["items"][0]

    def test_forged_gitdir_runs_nothing_in_another_checkout(self) -> None:
        other = os.path.join(self.root, "other")
        git(self.root, "clone", "--quiet", self.repo, other)

        item = self._cleanup_merged_forged_to(other)

        self.assertFalse(os.path.exists(os.path.join(other, "fini-ran")))
        self.assertEqual(item["worktree"], other)
        self.assertEqual(item["skip"], gc.NOT_LINKED)
        self.assertEqual(item["actions"], [])
        self.assertTrue(os.path.isdir(os.path.join(other, ".git")))

    def test_gitdir_forged_to_a_sibling_worktree_runs_nothing_there(self) -> None:
        sibling = self._pushed_worktree("sibling", None)

        item = self._cleanup_merged_forged_to(sibling)

        self.assertFalse(os.path.exists(os.path.join(sibling, "fini-ran")))
        self.assertEqual(item["worktree"], sibling)
        self.assertEqual(item["skip"], gc.NOT_LINKED)
        self.assertEqual(item["actions"], [])
        self.assertTrue(os.path.isdir(sibling))

    def test_fini_hook_commit_keeps_worktree_and_branch(self) -> None:
        commit = [
            "git",
            "-c",
            "user.name=t",
            "-c",
            "user.email=t@example.org",
            "-c",
            "commit.gpgsign=false",
            "commit",
            "--quiet",
            "--allow-empty",
            "-m",
            "hook",
        ]
        plan = self._plan(host_ns=True, cwds={}, hooks=self._fini_pins(commit))
        item = self._items(plan)["merged"]
        self.assertIn("local-branch", item.actions)

        self._execute(plan, item)

        self.assertEqual(
            item.result, "skipped: changed during worktree-fini (HEAD moved)"
        )
        self.assertTrue(os.path.isdir(self.merged_wt))
        self.assertNotEqual(git(self.repo, "rev-parse", "merged"), item.local_sha)

    def test_fini_hook_symbolic_ref_keeps_worktree_and_branch(self) -> None:
        alias = ["git", "symbolic-ref", "refs/heads/alias", "refs/heads/merged"]
        plan = self._plan(host_ns=True, cwds={}, hooks=self._fini_pins(alias))
        item = self._items(plan)["merged"]
        self.assertIn("local-branch", item.actions)

        self._execute(plan, item)

        self.assertEqual(
            item.result,
            "skipped: changed during worktree-fini "
            "(target of symbolic ref refs/heads/alias)",
        )
        self.assertTrue(os.path.isdir(self.merged_wt))
        self.assertEqual(git(self.repo, "rev-parse", "merged"), item.local_sha)

    def test_fini_hook_timeout_kills_its_process_group(self) -> None:
        self._pushed_worktree("spawner", None)
        marker = os.path.join(self.root, "grandchild-ran")
        script = f"(sleep 1; touch {shlex.quote(marker)}) & sleep 30"
        pins = self._fini_pins(["sh", "-c", script])
        plan = self._plan(host_ns=True, cwds={}, scope="worktree", hooks=pins)
        item = self._items(plan)["spawner"]

        with patch.object(hooks, "HOOK_TIMEOUT", 0.3):
            self._execute(plan, item)
        time.sleep(1.5)

        self.assertEqual(item.result, "failed: worktree-fini timed out after 0.3 s")
        self.assertFalse(os.path.exists(marker))

    def test_fini_hook_timeout_fails_without_removal(self) -> None:
        path = self._pushed_worktree("slow", None)
        sleep = [sys.executable, "-c", "import time; time.sleep(30)"]
        pins = self._fini_pins(sleep)
        plan = self._plan(host_ns=True, cwds={}, scope="worktree", hooks=pins)
        item = self._items(plan)["slow"]

        with patch.object(hooks, "HOOK_TIMEOUT", 0.5):
            self._execute(plan, item)

        self.assertEqual(item.result, "failed: worktree-fini timed out after 0.5 s")
        self.assertTrue(os.path.isdir(path))

    def test_fini_hook_output_keeps_the_worktree(self) -> None:
        with open(os.path.join(self.repo, ".git", "info", "exclude"), "a") as fh:
            fh.write(".env\n")
        for branch, written, reason in (
            ("dumps", "dump.sql", "dirty: 1 paths"),
            ("leaves", ".env", "ignored .env looks like a secret"),
        ):
            with self.subTest(written=written):
                path = self._pushed_worktree(branch, None)
                pins = self._fini_pins(["touch", f"{{path}}/{written}"])
                plan = self._plan(host_ns=True, cwds={}, scope="worktree", hooks=pins)
                item = self._items(plan)[branch]

                self._execute(plan, item)

                self.assertEqual(
                    item.result, f"skipped: changed during worktree-fini ({reason})"
                )
                self.assertTrue(os.path.isfile(os.path.join(path, written)))

    @unittest.skipUnless(shutil.which("make"), "make is not available")
    def test_makefile_hooks_never_run_unpinned(self) -> None:
        marker = os.path.join(self.root, "fini-ran")
        planted = f"worktree-fini:\n\ttouch {marker}\n"
        path = self._pushed_worktree("planted", makefile=planted)
        with open(os.path.join(self.repo, ".git", "info", "exclude"), "a") as fh:
            fh.write("GNUmakefile\n")
        with open(os.path.join(path, "GNUmakefile"), "w") as fh:
            fh.write(planted)
        plan = self._plan(host_ns=True, cwds={}, scope="worktree")
        item = self._items(plan)["planted"]

        self.assertEqual(item.actions, ["worktree"])
        self._execute(plan, item)

        self.assertEqual(item.result, "done")
        self.assertFalse(os.path.exists(marker))

    def test_activity_is_recorded_on_request(self) -> None:
        quiet = self._items(self._plan(host_ns=True, cwds={}))
        loud = self._items(self._plan(host_ns=True, cwds={}, activity=True))

        self.assertIsNone(quiet["merged"].last_activity)
        self.assertLessEqual(loud["merged"].last_activity, time.time())


if __name__ == "__main__":
    unittest.main()
