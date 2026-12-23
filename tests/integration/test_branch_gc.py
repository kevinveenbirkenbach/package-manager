from __future__ import annotations

import io
import json
import os
import subprocess
import unittest
from collections.abc import Iterator
from contextlib import contextmanager, redirect_stderr, redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.branch import gc
from pkgmgr.actions.branch.gc_forge import ForgeFacts
from pkgmgr.actions.branch.sweep import execute as gc_execute
from pkgmgr.actions.branch.sweep import plan as gc_plan
from pkgmgr.actions.branch.sweep import probes
from pkgmgr.cli.commands.branch import handle_branch
from pkgmgr.cli.parser import create_parser
from tests.support.git_sandbox import git, isolated_root, origin_and_repo


def docker_available() -> bool:
    try:
        subprocess.run(["docker", "info"], check=True, capture_output=True)
    except (FileNotFoundError, subprocess.CalledProcessError):
        return False
    return True


class GcFixture:
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        self.origin, self.repo = origin_and_repo(self.root)
        self._containers([])

        self._branch_with_commit("merged")
        git(self.repo, "merge", "--no-ff", "-m", "merge merged", "merged")
        git(self.repo, "push", "origin", "main")
        git(self.repo, "branch", "fresh")
        git(self.repo, "push", "origin", "fresh")
        self._branch_with_commit("wip")
        self._branch_with_commit("squashed")
        self._branch_with_commit("locked")
        git(self.repo, "merge", "--no-ff", "-m", "merge locked", "locked")
        git(self.repo, "push", "origin", "main")
        git(self.repo, "remote", "set-head", "origin", "main")

        self.merged_wt = os.path.join(self.root, "wt-merged")
        git(self.repo, "worktree", "add", self.merged_wt, "merged")
        self.dirty_wt = os.path.join(self.root, "wt-dirty")
        git(self.repo, "worktree", "add", "-b", "dirty", self.dirty_wt, "merged")
        with open(os.path.join(self.dirty_wt, "scratch.txt"), "w") as fh:
            fh.write("x")
        self.locked_wt = os.path.join(self.root, "wt-locked")
        git(self.repo, "worktree", "add", self.locked_wt, "locked")

        self.squashed_sha = git(self.repo, "rev-parse", "squashed")
        self.forge = ForgeFacts(
            merged_heads={self.squashed_sha: {"main": 7}}, open_heads={"wip": 3}
        )

    def _containers(self, listed: list[gc.Container] | None) -> None:
        listing = patch.object(probes, "list_compose_containers", return_value=listed)
        listing.start()
        self.addCleanup(listing.stop)

    def _commit(self, name: str) -> None:
        with open(os.path.join(self.repo, f"{name}.txt"), "w") as fh:
            fh.write(name)
        git(self.repo, "add", f"{name}.txt")
        git(self.repo, "commit", "-m", name)

    def _branch_with_commit(self, name: str) -> None:
        git(self.repo, "checkout", "-b", name, "main")
        self._commit(name)
        git(self.repo, "push", "origin", name)
        git(self.repo, "checkout", "main")

    def _lock(self, reason: str) -> None:
        git(self.repo, "worktree", "lock", "--reason", reason, self.locked_wt)

    def _plan(
        self,
        host_ns: bool,
        cwds: dict[int, str],
        merged_into: list[str] | None = None,
        sizes: bool = False,
        min_age: float | None = None,
        scope: str = "all",
        activity: bool = False,
        hooks: dict | None = None,
        containers: list[gc.Container] | None = None,
    ) -> gc.Repo:
        with (
            patch.object(gc_plan, "fetch_forge_facts", return_value=self.forge),
            patch.object(probes, "_process_cwds", return_value=cwds),
        ):
            return gc.plan_repo(
                self.repo,
                containers or [],
                host_ns,
                gc.PlanOptions(
                    merged_into=merged_into or [],
                    sizes=sizes,
                    min_age=min_age,
                    scope=scope,
                    activity=activity,
                    hooks=hooks or {},
                ),
            )

    @contextmanager
    def _host(self, cwds: dict[int, str]) -> Iterator[None]:
        with (
            patch.object(gc, "host_pid_namespace", return_value=True),
            patch.object(gc_plan, "fetch_forge_facts", return_value=self.forge),
            patch.object(probes, "_process_cwds", return_value=cwds),
        ):
            yield

    def _integration_line(self) -> str:
        git(self.repo, "checkout", "-b", "line", "main")
        self._commit("line-base")
        git(self.repo, "checkout", "-b", "feat", "line")
        self._commit("feat")
        git(self.repo, "checkout", "line")
        git(self.repo, "merge", "--no-ff", "-m", "merge feat", "feat")
        git(self.repo, "push", "origin", "line", "feat")
        git(self.repo, "branch", "start", "line")
        git(self.repo, "checkout", "main")
        feat_wt = os.path.join(self.root, "wt-feat")
        git(self.repo, "worktree", "add", feat_wt, "feat")
        return feat_wt

    def _items(self, plan: gc.Repo) -> dict[str, gc.Item]:
        return {item.branch: item for item in plan.items if item.branch}


class TestBranchGc(GcFixture, unittest.TestCase):
    def test_execute_removes_worktree_and_branches(self) -> None:
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["merged"]
        meta = os.path.join(self.repo, ".git", "worktrees", "wt-merged")

        with patch.object(probes, "_process_cwds", return_value={}):
            gc.execute(plan, item)

        self.assertEqual(item.result, "done")
        self.assertFalse(os.path.exists(self.merged_wt))
        self.assertFalse(os.path.exists(meta))
        self.assertEqual(git(self.repo, "branch", "--list", "merged"), "")
        self.assertEqual(git(self.origin, "branch", "--list", "merged"), "")

    @unittest.skipUnless(docker_available(), "docker is not available")
    def test_execute_removes_foreign_owned_worktree_via_container(self) -> None:
        with open(os.path.join(self.repo, ".git", "info", "exclude"), "a") as fh:
            fh.write("node_modules/\n")
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "-v",
                f"{self.merged_wt}:/w",
                gc.CLEANUP_IMAGE,
                "sh",
                "-c",
                (
                    "mkdir -p /w/node_modules/pkg && touch /w/node_modules/pkg/index.js"
                    " && chown -R 65534:65534 /w/node_modules"
                ),
            ],
            check=True,
            capture_output=True,
        )
        self.assertTrue(gc_execute._foreign_owned(self.merged_wt))
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["merged"]
        meta = os.path.join(self.repo, ".git", "worktrees", "wt-merged")

        with patch.object(probes, "_process_cwds", return_value={}):
            gc.execute(plan, item)

        self.assertEqual(item.result, "done")
        self.assertFalse(os.path.lexists(self.merged_wt))
        self.assertFalse(os.path.exists(meta))
        self.assertEqual(git(self.repo, "branch", "--list", "merged"), "")

    def test_metadata_kept_when_checkout_survives_removal(self) -> None:
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["merged"]
        meta = os.path.join(self.repo, ".git", "worktrees", "wt-merged")

        with (
            patch.object(probes, "_process_cwds", return_value={}),
            patch.object(gc_execute, "_foreign_owned", return_value=True),
            patch.object(probes, "_docker", return_value="") as docker,
        ):
            gc.execute(plan, item)

        docker.assert_called_once_with(
            [
                "run",
                "--rm",
                "-v",
                f"{self.root}:/w",
                gc.CLEANUP_IMAGE,
                "rm",
                "-rf",
                "/w/wt-merged",
            ]
        )
        self.assertTrue(item.result.startswith("failed: worktree"))
        self.assertTrue(os.path.isdir(self.merged_wt))
        self.assertTrue(os.path.isdir(meta))
        self.assertNotEqual(git(self.repo, "branch", "--list", "merged"), "")

    def test_execute_skips_item_changed_since_plan(self) -> None:
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["merged"]
        with open(os.path.join(self.merged_wt, "late.txt"), "w") as fh:
            fh.write("late")

        with patch.object(probes, "_process_cwds", return_value={}):
            gc.execute(plan, item)

        self.assertTrue(item.result.startswith("skipped: changed since plan"))
        self.assertTrue(os.path.isdir(self.merged_wt))

    def test_worktree_path_with_newlines_cannot_forge_a_record(self) -> None:
        forged = os.path.join(self.root, "a\n\nworktree -evil")
        git(self.repo, "worktree", "add", "-b", "forged", forged, "main")

        paths = {tree.path: tree.branch for tree in gc._worktrees(self.repo)}

        self.assertEqual(paths[forged], "forged")
        self.assertNotIn("-evil", paths)

    def test_ref_named_like_an_option_writes_no_file(self) -> None:
        target = os.path.join(self.root, "pwn")
        os.makedirs(target)
        remote = f"--output={target}"
        main = git(self.repo, "rev-parse", "main")
        git(self.repo, "remote", "remove", "origin")
        git(self.repo, "config", f"remote.{remote}.url", self.origin)
        git(self.repo, "update-ref", f"refs/remotes/{remote}/main", main)
        git(
            self.repo,
            "symbolic-ref",
            f"refs/remotes/{remote}/HEAD",
            f"refs/remotes/{remote}/main",
        )

        plan = self._plan(host_ns=True, cwds={})

        self.assertEqual(plan.default, f"{remote}/main")
        self.assertEqual(os.listdir(target), [])

    def test_execute_deletes_branches_named_like_options(self) -> None:
        sha = git(self.repo, "rev-parse", "merged")
        other = os.path.join(self.root, "other.git")
        git(self.root, "init", "--bare", other)
        git(self.repo, "push", other, "merged:refs/heads/-evil")
        git(self.repo, "config", "remote.-r.url", other)
        git(self.repo, "update-ref", "refs/heads/-evil", sha)
        git(self.repo, "update-ref", "refs/remotes/-r/-evil", sha)
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["-evil"]
        self.assertEqual(item.remotes, {"-r": sha})

        with patch.object(probes, "_process_cwds", return_value={}):
            gc.execute(plan, item)

        self.assertEqual(item.result, "done")
        self.assertEqual(git(self.repo, "for-each-ref", "refs/heads/-evil"), "")
        self.assertEqual(git(other, "for-each-ref", "refs/heads/-evil"), "")

    def _fetches(self) -> int:
        with patch.object(probes, "run", wraps=probes.run) as spy:
            self.plan = self._plan(host_ns=True, cwds={})
        return sum("fetch" in call.args[0] for call in spy.call_args_list)

    def test_unsafe_repository_config_skips_fetch_and_remote_deletes(self) -> None:
        self.assertEqual(self._fetches(), 1)
        git(self.repo, "config", "core.sshCommand", "false")

        self.assertEqual(self._fetches(), 0)
        plan = self.plan
        item = self._items(plan)["merged"]

        self.assertIn(
            "fetch and remote branch deletes skipped: the repository config sets "
            "core.sshcommand",
            plan.warnings,
        )
        self.assertIsNone(item.skip)
        self.assertEqual(item.actions, ["worktree", "local-branch"])

        with patch.object(probes, "_process_cwds", return_value={}):
            gc.execute(plan, item)

        self.assertEqual(item.result, "done")
        self.assertFalse(os.path.exists(self.merged_wt))
        self.assertEqual(git(self.origin, "branch", "--list", "merged"), "merged")

    def test_config_set_after_plan_stops_execute(self) -> None:
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["merged"]
        git(self.repo, "config", "credential.helper", "false")

        with patch.object(probes, "_process_cwds", return_value={}):
            gc.execute(plan, item)

        self.assertEqual(
            item.result, "skipped: repository config sets credential.helper"
        )
        self.assertTrue(os.path.isdir(self.merged_wt))
        self.assertEqual(git(self.origin, "branch", "--list", "merged"), "merged")

    def test_compose_project_with_containers_elsewhere_is_skipped(self) -> None:
        inside, elsewhere = (
            gc.Container("proj", os.path.join(place, "app"), "img", "exited")
            for place in (self.merged_wt, self.root)
        )

        alone = self._items(self._plan(host_ns=True, cwds={}, containers=[inside]))
        shared = self._items(
            self._plan(host_ns=True, cwds={}, containers=[inside, elsewhere])
        )

        self.assertIsNone(alone["merged"].skip)
        self.assertIn("compose-down:proj", alone["merged"].actions)
        self.assertEqual(
            shared["merged"].skip,
            "compose project proj also has containers outside the worktree",
        )
        self.assertFalse(shared["merged"].eligible)

    def test_execute_runs_no_repository_hook(self) -> None:
        marker = os.path.join(self.root, "hooked")
        hook = os.path.join(self.repo, ".git", "hooks", "reference-transaction")
        with open(hook, "w") as fh:
            fh.write(f"#!/bin/sh\ntouch {marker}\n")
        os.chmod(hook, 0o700)
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["merged"]

        with patch.object(probes, "_process_cwds", return_value={}):
            gc.execute(plan, item)

        self.assertEqual(item.result, "done")
        self.assertEqual(git(self.origin, "branch", "--list", "merged"), "")
        self.assertFalse(os.path.exists(marker))

    def test_local_branch_delete_runs_no_config_hook(self) -> None:
        marker = os.path.join(self.root, "hooked")
        git(self.repo, "branch", "local-only", "merged")
        git(self.repo, "config", "hook.probe.command", f"touch {marker}")
        git(self.repo, "config", "hook.probe.event", "reference-transaction")
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["local-only"]
        self.assertEqual(item.actions, ["local-branch"])

        with patch.object(probes, "_process_cwds", return_value={}):
            gc.execute(plan, item)

        self.assertEqual(item.result, "done")
        self.assertEqual(git(self.repo, "branch", "--list", "local-only"), "")
        self.assertFalse(os.path.exists(marker))

    def test_cleanup_json_and_refusal(self) -> None:
        out = io.StringIO()
        with self._host({}), redirect_stdout(out):
            code = gc.cleanup(
                [self.repo],
                scope="all",
                apply=False,
                as_json=True,
                include=["merged"],
                exclude=[],
                merged_into=["origin/main"],
                sizes=True,
                min_age=None,
                hooks={},
            )
        data = json.loads(out.getvalue())

        self.assertEqual(code, 0)
        self.assertEqual(data["repos"][0]["merged_into"], ["origin/main"])
        items = data["repos"][0]["items"]
        self.assertEqual([i["branch"] for i in items], ["merged"])
        self.assertEqual(items[0]["merged_into"], "origin/main")
        self.assertGreater(items[0]["size_bytes"], 0)
        with patch.object(gc, "host_pid_namespace", return_value=False):
            self.assertEqual(
                gc.cleanup(
                    [self.repo],
                    scope="all",
                    apply=True,
                    as_json=False,
                    include=[],
                    exclude=[],
                    merged_into=[],
                    sizes=False,
                    min_age=None,
                    hooks={},
                ),
                2,
            )

    def test_cli_forwards_cleanup_flags(self) -> None:
        args = create_parser("test").parse_args(
            [
                "branch",
                "cleanup",
                "--apply",
                "--json",
                "--branch",
                "a",
                "--branch",
                "b",
                "--exclude",
                "c",
                "--merged-into",
                "origin/line",
                "--merged-into",
                "fork/line",
                "--sizes",
                "--min-age=24",
            ]
        )
        pins = {"worktree-fini": ["true"]}
        managed = {
            "provider": "host",
            "account": "o",
            "repository": "r",
            "directory": self.repo,
        }
        ctx = SimpleNamespace(
            config_merged={
                "worktree_hooks": {"host/o/r": pins},
                "repositories": [managed],
            },
            repositories_base_dir=self.root,
        )
        with (
            patch("pkgmgr.cli.commands.branch.main_repo_root", return_value=self.repo),
            patch("pkgmgr.cli.commands.branch.cleanup", return_value=1) as run_gc,
            patch("pkgmgr.cli.commands.branch.refresh_tree") as refresh,
            self.assertRaises(SystemExit) as exit_ctx,
        ):
            handle_branch(args, ctx=ctx)

        self.assertEqual(exit_ctx.exception.code, 1)
        run_gc.assert_called_once_with(
            [self.repo],
            scope="branch",
            apply=True,
            as_json=True,
            include=["a", "b"],
            exclude=["c"],
            merged_into=["origin/line", "fork/line"],
            sizes=True,
            min_age=24.0,
            hooks={os.path.realpath(self.repo): pins},
        )
        refresh.assert_called_once_with([self.repo], ctx)

    def test_purge_never_prompts_an_item_left_without_actions(self) -> None:
        self._branch_with_commit("remote-only")
        git(self.repo, "branch", "-D", "remote-only")
        git(self.repo, "config", "credential.helper", "store")
        with (
            self._host({}),
            patch.object(probes, "_docker", return_value="") as docker,
            patch("builtins.input", return_value="y") as prompt,
            redirect_stdout(io.StringIO()),
            redirect_stderr(io.StringIO()),
        ):
            gc.branch_purge(
                [self.repo],
                include=["remote-only"],
                exclude=[],
                merged_into=[],
                sizes=False,
                min_age=None,
                hooks={},
            )

        self.assertEqual(prompt.call_count, 0)
        docker.assert_not_called()


if __name__ == "__main__":
    unittest.main()
