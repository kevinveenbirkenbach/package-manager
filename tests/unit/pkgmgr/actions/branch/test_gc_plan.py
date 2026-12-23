from __future__ import annotations

import io
import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.branch import gc, gc_forge
from pkgmgr.actions.branch.default_ref import NO_TREE_DEFAULT, _remote_default
from pkgmgr.actions.branch.gc_forge import ForgeFacts
from pkgmgr.actions.branch.sweep import plan as gc_plan
from pkgmgr.actions.branch.sweep import probes
from pkgmgr.core.credentials.types import NoCredentialsError
from pkgmgr.core.git.queries import GitBaseBranchNotFoundError
from tests.integration.test_branch_gc import GcFixture
from tests.support.git_sandbox import git, isolated_root

GITHUB_URL = "https://github.com/example/demo.git"


class TestBranchGcPlan(GcFixture, unittest.TestCase):
    def test_classifies_every_branch(self) -> None:
        items = self._items(self._plan(host_ns=True, cwds={}))

        self.assertEqual(items["main"].state, "protected")
        self.assertEqual(items["merged"].state, "merged-clean")
        self.assertEqual(items["merged"].merged_by, "ancestor")
        self.assertEqual(
            items["merged"].actions,
            ["worktree", "local-branch", "remote-branch:origin"],
        )
        self.assertTrue(items["merged"].eligible)
        self.assertEqual(items["squashed"].merged_by, "pr#7")
        self.assertTrue(items["squashed"].eligible)
        self.assertEqual(items["fresh"].state, "unmerged")
        self.assertEqual(items["fresh"].reason, "no own commits")
        self.assertEqual(items["wip"].state, "unmerged")
        self.assertEqual(items["wip"].skip, "open-pr #3")
        self.assertEqual(items["dirty"].state, "dirty")

    def test_merged_into_counts_commits_in_an_integration_line(self) -> None:
        self._integration_line()
        before = self._items(self._plan(host_ns=True, cwds={}))
        self.assertEqual(before["feat"].state, "unmerged")
        self.assertIsNone(before["feat"].merged_into)

        refs = ("line", "origin/line", "refs/heads/line", "refs/remotes/origin/line")
        for ref in refs:
            with self.subTest(ref=ref):
                items = self._items(
                    self._plan(host_ns=True, cwds={}, merged_into=[ref])
                )
                self.assertEqual(items["feat"].state, "merged-clean")
                self.assertEqual(items["feat"].merged_by, f"line:{ref}")
                self.assertEqual(items["feat"].merged_into, ref)
                self.assertTrue(items["feat"].eligible)
                self.assertEqual(items["line"].state, "protected")
                self.assertEqual(items["start"].state, "unmerged")
                self.assertEqual(items["merged"].merged_into, "origin/main")

    def test_unknown_merged_into_ref_is_a_warning(self) -> None:
        plan = self._plan(host_ns=True, cwds={}, merged_into=["no-such-line"])

        self.assertIn("merged-into ref no-such-line not found", plan.warnings)
        self.assertEqual(self._items(plan)["merged"].state, "merged-clean")

    def test_sizes_and_min_age(self) -> None:
        items = self._items(self._plan(host_ns=True, cwds={}, sizes=True))
        self.assertGreater(items["merged"].size_bytes, 0)
        self.assertIsNone(items["squashed"].size_bytes)
        self.assertIn("size ", gc._line(items["merged"]))

        young = self._items(self._plan(host_ns=True, cwds={}, min_age=1000))
        self.assertEqual(young["merged"].skip, "younger than 1000 h")
        self.assertFalse(young["merged"].eligible)
        old = self._items(self._plan(host_ns=True, cwds={}, min_age=0))
        self.assertIsNone(old["merged"].skip)

    def test_busy_worktree_is_skipped(self) -> None:
        cwds = {4242: os.path.join(self.merged_wt, "sub")}
        items = self._items(self._plan(host_ns=True, cwds=cwds))

        self.assertTrue(items["merged"].skip.startswith("process: pid 4242"))
        self.assertFalse(items["merged"].eligible)

    def test_lock_with_live_pid_is_skipped(self) -> None:
        self._lock(f"claude agent x (pid {os.getpid()} on host)")
        items = self._items(self._plan(host_ns=True, cwds={}))

        self.assertEqual(items["locked"].skip, f"lock: pid {os.getpid()} alive")

    def test_lock_with_dead_pid_is_overridden(self) -> None:
        self._lock("claude agent x (pid 999999999 on host)")
        items = self._items(self._plan(host_ns=True, cwds={}))

        self.assertIsNone(items["locked"].skip)
        self.assertTrue(items["locked"].eligible)

    def test_lock_outside_host_namespace_is_unknown(self) -> None:
        self._lock("claude agent x (pid 999999999 on host)")
        items = self._items(self._plan(host_ns=False, cwds={}))

        self.assertEqual(items["locked"].skip, "lock: liveness unknown")

    def test_lock_without_pid_is_respected(self) -> None:
        self._lock("manual hold")
        items = self._items(self._plan(host_ns=True, cwds={}))

        self.assertEqual(items["locked"].skip, "lock: manual hold")

    def test_forge_unavailable_skips_everything(self) -> None:
        self.forge = ForgeFacts(unavailable="no GitHub token")
        items = self._items(self._plan(host_ns=True, cwds={}))

        self.assertEqual(items["merged"].skip, "forge unavailable")
        self.assertIsNone(items["squashed"].merged_by)

    def _github_without_token(self) -> None:
        git(self.repo, "branch", "local-done", "merged")
        git(self.repo, "checkout", "-b", "local-wip", "main")
        self._commit("local-wip")
        git(self.repo, "checkout", "main")
        git(self.repo, "branch", "--track", "tracked", "origin/merged")
        git(self.repo, "push", "origin", "merged:refs/heads/remote-done")
        git(self.repo, "remote", "set-url", "origin", GITHUB_URL)

    def _cleanup_without_token(self, apply: bool) -> tuple[int, dict]:
        out = io.StringIO()
        with (
            patch.dict(os.environ, {"GIT_ALLOW_PROTOCOL": "file"}),
            patch.object(gc, "host_pid_namespace", return_value=True),
            patch.object(probes, "list_compose_containers", return_value=[]),
            patch.object(probes, "_process_cwds", return_value={}),
            patch.object(probes, "_docker", return_value=""),
            patch.object(gc_plan, "_fetch", return_value=([], False)),
            patch.object(gc_forge, "TokenResolver") as resolver,
            patch.object(gc_forge, "HttpClient") as http,
            redirect_stdout(out),
            redirect_stderr(io.StringIO()),
        ):
            resolver.return_value.get_token.side_effect = NoCredentialsError("none")
            code = gc.cleanup(
                [self.repo],
                scope="branch",
                apply=apply,
                as_json=True,
                include=[],
                exclude=[],
                merged_into=[],
                sizes=False,
                min_age=None,
                hooks={},
            )
        resolver.return_value.get_token.assert_called_once()
        http.assert_not_called()
        return code, json.loads(out.getvalue())["repos"][0]

    def test_local_only_merged_branch_needs_no_forge(self) -> None:
        self._github_without_token()
        code, plan = self._cleanup_without_token(apply=False)
        items = {i["branch"]: i for i in plan["items"] if i["branch"]}

        self.assertEqual(code, 0)
        self.assertIn("forge unavailable: no GitHub token (none)", plan["warnings"])
        self.assertIsNone(items["local-done"]["skip"])
        self.assertEqual(items["local-done"]["merged_by"], "ancestor")
        self.assertEqual(items["local-done"]["actions"], ["local-branch"])
        self.assertEqual(items["remote-done"]["state"], "merged-clean")
        self.assertEqual(items["tracked"]["state"], "merged-clean")
        self.assertEqual(items["local-wip"]["state"], "unmerged")
        for name in ("merged", "remote-done", "tracked", "local-wip", "squashed"):
            with self.subTest(branch=name):
                self.assertEqual(items[name]["skip"], "forge unavailable")

    def test_apply_without_token_deletes_only_the_local_only_merged_branch(
        self,
    ) -> None:
        self._github_without_token()
        before = set(git(self.repo, "for-each-ref", "--format=%(refname)").split())
        code, plan = self._cleanup_without_token(apply=True)
        after = set(git(self.repo, "for-each-ref", "--format=%(refname)").split())

        self.assertEqual(code, 0)
        self.assertEqual(
            [(i["branch"], i["result"]) for i in plan["items"] if i["result"]],
            [("local-done", "done")],
        )
        self.assertEqual(before - after, {"refs/heads/local-done"})
        self.assertEqual(after - before, set())
        self.assertEqual(
            git(self.origin, "branch", "--list", "remote-done"), "remote-done"
        )

    def test_stale_metadata_is_listed_not_pruned(self) -> None:
        stub = os.path.join(self.repo, ".git", "worktrees", "stub")
        os.makedirs(stub)
        open(os.path.join(stub, "commondir"), "w").close()
        plan = self._plan(host_ns=True, cwds={})

        stale = [i for i in plan.items if i.state == "stale"]
        self.assertEqual([i.worktree for i in stale], [stub])
        self.assertTrue(os.path.isdir(stub))


class TestTreeDefault(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        self.options = {
            "merged_into": [],
            "sizes": False,
            "min_age": None,
            "scope": "all",
            "activity": False,
            "hooks": {},
            "fetch": False,
            "forge_source": lambda _urls: ForgeFacts(),
        }
        cwds = patch.object(probes, "_process_cwds", return_value={})
        cwds.start()
        self.addCleanup(cwds.stop)

    def _commit(self, repo: str, name: str) -> None:
        with open(os.path.join(repo, f"{name}.txt"), "w") as fh:
            fh.write(name)
        git(repo, "add", f"{name}.txt")
        git(repo, "commit", "-m", name)

    def _repo(self, branch: str) -> str:
        repo = os.path.join(self.root, "repo")
        git(self.root, "init", "-b", branch, repo)
        self._commit(repo, "init")
        return repo

    def _plan_repo(self, repo: str, scope: str) -> gc.Repo:
        options = gc.PlanOptions(**{**self.options, "scope": scope})
        return gc.plan_repo(repo, [], True, options)

    def _default(self, repo: str) -> str:
        return self._plan_repo(repo, "all").default

    def _clone_without_main(self, upstream: str) -> str:
        clone = os.path.join(self.root, "clone")
        git(self.root, "clone", upstream, clone)
        git(clone, "checkout", "-b", "work")
        git(clone, "branch", "-D", "main")
        git(clone, "remote", "set-head", "origin", "-d")
        return clone

    def _cherry_picked_topic(self) -> gc.Item:
        repo = self._repo("main")
        git(repo, "checkout", "-b", "topic")
        self._commit(repo, "topic")
        git(repo, "checkout", "main")
        self._commit(repo, "other")
        git(repo, "cherry-pick", "topic")
        plan = self._plan_repo(repo, "all")
        return next(item for item in plan.items if item.branch == "topic")

    def test_remote_head_names_a_develop_default(self) -> None:
        origin = os.path.join(self.root, "origin.git")
        git(self.root, "init", "--bare", "-b", "develop", origin)
        repo = self._repo("develop")
        git(repo, "remote", "add", "origin", origin)
        git(repo, "push", "-u", "origin", "develop")
        git(repo, "remote", "set-head", "origin", "develop")
        git(repo, "checkout", "-b", "feature")

        self.assertEqual(self._default(repo), "origin/develop")

    def test_checked_out_branch_never_becomes_the_default(self) -> None:
        repo = self._repo("develop")
        git(repo, "checkout", "-b", "feature-b")
        self._commit(repo, "b")
        git(repo, "checkout", "-b", "feature-a")
        self._commit(repo, "a")

        refused = gc._plan(repo, [], True, self.options)

        self.assertEqual((refused.refused, refused.items), (NO_TREE_DEFAULT, []))

    def test_remote_tracking_default_is_not_shadowed_by_a_local_branch(
        self,
    ) -> None:
        clone = self._clone_without_main(self._repo("main"))
        self._commit(clone, "stale")
        git(clone, "branch", "origin/main")

        self.assertEqual(self._default(clone), "remotes/origin/main")

    def test_remote_master_serves_when_remote_main_is_no_commit(self) -> None:
        upstream = self._repo("main")
        git(upstream, "branch", "master")
        clone = self._clone_without_main(upstream)
        tree = git(clone, "rev-parse", "HEAD^{tree}")
        git(clone, "update-ref", "refs/remotes/origin/main", tree)

        self.assertEqual(self._default(clone), "origin/master")

    def test_ambiguous_default_keeps_its_full_ref_name(self) -> None:
        repo = self._repo("main")
        git(repo, "branch", "refs/heads/main")

        self.assertEqual(self._default(repo), "refs/heads/main")

    def test_shadowed_remote_head_branch_stays_protected(self) -> None:
        upstream = self._repo("develop")
        clone = os.path.join(self.root, "clone")
        git(self.root, "clone", upstream, clone)
        git(clone, "checkout", "-b", "work")
        git(clone, "branch", "-D", "develop")
        git(clone, "branch", "origin/develop")

        plan = self._plan_repo(clone, "purge")

        self.assertEqual(plan.default, "remotes/origin/develop")
        self.assertIn("develop", plan.protected)

    def test_existing_main_outranks_a_checked_out_feature_branch(self) -> None:
        repo = self._repo("main")
        git(repo, "checkout", "-b", "feature")

        self.assertEqual(self._default(repo), "main")

    def test_remote_tracking_main_outranks_a_checked_out_feature_branch(
        self,
    ) -> None:
        upstream = self._repo("main")
        git(upstream, "checkout", "-b", "feature")
        self._commit(upstream, "feature")
        git(upstream, "checkout", "main")
        clone = os.path.join(self.root, "clone")
        git(self.root, "clone", upstream, clone)
        git(clone, "checkout", "-b", "feature", "origin/feature")
        git(clone, "branch", "-D", "main")
        git(clone, "remote", "set-head", "origin", "-d")
        git(clone, "checkout", "-b", "side")
        self._commit(clone, "side")
        git(clone, "checkout", "feature")
        git(clone, "merge", "--no-ff", "--no-edit", "side")

        plan = self._plan_repo(clone, "all")
        side = next(item for item in plan.items if item.branch == "side")

        self.assertEqual(plan.default, "origin/main")
        self.assertEqual((side.state, side.actions), ("unmerged", []))

    def test_refusal_keeps_the_warnings_gathered_before_it(self) -> None:
        repo = self._repo("develop")
        git(repo, "remote", "add", "origin", os.path.join(self.root, "missing"))
        git(repo, "checkout", "--detach")

        refused = gc._plan(repo, [], True, {**self.options, "fetch": True})

        self.assertTrue(refused.warnings[0].startswith("fetch failed: "))
        self.assertEqual(refused.warnings[1:], [refused.refused])

    def test_repository_without_default_is_refused_not_raised(self) -> None:
        repo = self._repo("develop")
        git(repo, "checkout", "--detach")

        with self.assertRaises(GitBaseBranchNotFoundError):
            self._plan_repo(repo, "all")
        refused = gc._plan(repo, [], True, self.options)
        self.assertEqual((refused.refused, refused.items), (NO_TREE_DEFAULT, []))

    def test_main_default_counts_a_cherry_picked_branch_as_merged(self) -> None:
        topic = self._cherry_picked_topic()

        self.assertEqual((topic.state, topic.merged_by), ("merged-clean", "patch"))
        self.assertEqual(topic.actions, ["local-branch"])

    def test_purge_reports_a_repository_without_default(self) -> None:
        repo = self._repo("develop")
        git(repo, "checkout", "--detach")
        err = io.StringIO()
        with (
            patch.object(gc, "host_pid_namespace", return_value=True),
            patch.object(probes, "list_compose_containers", return_value=[]),
            redirect_stdout(io.StringIO()),
            redirect_stderr(err),
        ):
            code = gc.branch_purge(
                [repo],
                include=[],
                exclude=[],
                merged_into=[],
                sizes=False,
                min_age=None,
                hooks={},
            )

        self.assertEqual(code, 2)
        self.assertIn(NO_TREE_DEFAULT, err.getvalue())

    def test_plain_remote_head_is_not_a_default(self) -> None:
        upstream = self._repo("main")
        git(upstream, "checkout", "-b", "side")
        self._commit(upstream, "side")
        git(upstream, "checkout", "-b", "feature", "main")
        git(upstream, "merge", "--no-ff", "--no-edit", "side")
        git(upstream, "checkout", "main")
        clone = os.path.join(self.root, "clone")
        git(self.root, "clone", upstream, clone)
        git(clone, "remote", "set-head", "origin", "-d")
        git(clone, "update-ref", "refs/remotes/origin/HEAD", "origin/feature")

        plan = self._plan_repo(clone, "all")
        side = next(item for item in plan.items if item.branch == "side")

        self.assertEqual(plan.default, "main")
        self.assertEqual(side.state, "unmerged")
        self.assertEqual(_remote_default(clone, ["origin"]), "refs/remotes/origin/main")

    def test_symbolic_remote_main_target_stays_protected(self) -> None:
        upstream = self._repo("main")
        git(upstream, "branch", "trunk")
        clone = self._clone_without_main(upstream)
        main, trunk = "refs/remotes/origin/main", "refs/remotes/origin/trunk"
        git(clone, "update-ref", "-d", main)
        git(clone, "symbolic-ref", main, trunk)

        plan = self._plan_repo(clone, "purge")
        trunk = next(item for item in plan.items if item.branch == "trunk")

        self.assertEqual(plan.default, "origin/trunk")
        self.assertEqual(trunk.state, "protected")

    def _refused_and_healthy(self) -> tuple[str, str]:
        refused = os.path.join(self.root, "refused")
        git(self.root, "init", "-b", "develop", refused)
        self._commit(refused, "init")
        git(refused, "branch", "topic")
        git(refused, "checkout", "--detach")
        healthy = self._repo("main")
        git(healthy, "checkout", "-b", "done")
        self._commit(healthy, "done")
        git(healthy, "checkout", "main")
        return refused, healthy

    def test_purge_include_in_a_refused_repository_keeps_other_repositories(
        self,
    ) -> None:
        refused, healthy = self._refused_and_healthy()
        out, err = io.StringIO(), io.StringIO()
        with (
            patch.object(gc, "host_pid_namespace", return_value=True),
            patch.object(probes, "list_compose_containers", return_value=[]),
            patch("builtins.input", return_value="n") as prompt,
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            code = gc.branch_purge(
                [refused, healthy],
                include=["topic", "done"],
                exclude=[],
                merged_into=[],
                sizes=False,
                min_age=None,
                hooks={},
            )

        self.assertEqual(code, 2)
        self.assertEqual(prompt.call_count, 1)
        self.assertIn("done", out.getvalue())
        self.assertIn(f"Refusing {refused}: {NO_TREE_DEFAULT}", err.getvalue())
        self.assertNotIn("Unknown --branch", err.getvalue())

    def test_a_refused_repository_does_not_hide_a_mistyped_branch(self) -> None:
        refused, healthy = self._refused_and_healthy()
        err = io.StringIO()
        with (
            patch.object(gc, "host_pid_namespace", return_value=True),
            patch.object(probes, "list_compose_containers", return_value=[]),
            patch("builtins.input", return_value="n") as prompt,
            redirect_stdout(io.StringIO()),
            redirect_stderr(err),
        ):
            code = gc.branch_purge(
                [refused, healthy],
                include=["done", "topci"],
                exclude=[],
                merged_into=[],
                sizes=False,
                min_age=None,
                hooks={},
            )

        self.assertEqual(code, 2)
        self.assertEqual(prompt.call_count, 0)
        self.assertIn("Unknown --branch: topci", err.getvalue())


if __name__ == "__main__":
    unittest.main()
