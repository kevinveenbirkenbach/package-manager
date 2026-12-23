from __future__ import annotations

import os
import unittest
from dataclasses import replace
from unittest.mock import call, patch

from pkgmgr.actions.branch import gc
from pkgmgr.actions.branch.sweep import probes
from tests.integration.branch.test_branch_gc_losses import LossFixture
from tests.support.git_sandbox import git, isolated_root


def stack(folder: str, state: str) -> gc.Container:
    """
    Args:
        folder: the directory the stack was started in; Docker Compose names the
            stack after it.
        state: the state of its one container.
    """
    return gc.Container(os.path.basename(folder), folder, "img", state)


def stopped(folder: str) -> gc.Container:
    return stack(folder, "exited")


class TestStacks(LossFixture, unittest.TestCase):
    def _emptied(self, branch: str, *stacks: gc.Container, scope: str) -> list[str]:
        """
        Args:
            branch: the branch of a worktree with a stopped stack.
            stacks: the containers of the host.
            scope: the cleanup's scope.

        Returns:
            The projects whose volumes the plan removes, after checking that
            it takes every stack down.
        """
        plan = self._plan(host_ns=True, cwds={}, scope=scope, containers=[*stacks])
        actions = self._items(plan)[branch].actions
        for project in {one.project for one in stacks}:
            self.assertIn(f"compose-down:{project}", actions)
        return [a.split(":")[1] for a in actions if a.startswith("volumes:")]

    def test_a_stack_that_is_not_stopped_keeps_its_worktree(self) -> None:
        for state in ("running", "paused", "restarting", ""):
            with self.subTest(state=state):
                item = self._merged(containers=[stack(self.merged_wt, state)])
                self.assertIn("wt-merged", item.skip or "")
                self.assertFalse(item.eligible)

    def test_volumes_go_only_with_a_merged_branch(self) -> None:
        pushed = self._pushed_worktree("pushed", None)
        cases = {"merged": (self.merged_wt, ["-v"]), "pushed": (pushed, [])}
        for name, (tree, volumes) in cases.items():
            with self.subTest(branch=name):
                project = f"wt-{name}"
                self._containers([stopped(tree)])
                plan = self._plan(host_ns=True, cwds={}, containers=[stopped(tree)])
                item = self._items(plan)[name]
                with patch.object(probes, "_docker", return_value="") as docker:
                    self._execute(plan, item)

                self.assertEqual(item.result, "done")
                self.assertEqual(f"volumes:{project}" in item.actions, bool(volumes))
                down = ["compose", "-p", project, "down", *volumes, "--remove-orphans"]
                self.assertIn(call(down), docker.call_args_list)

    def test_volumes_another_checkout_may_own_stay(self) -> None:
        trees = {"merged": self.merged_wt, "dirty": self.dirty_wt}
        for scope, name in (
            ("worktree", "merged"),
            ("all", "merged"),
            ("purge", "dirty"),
        ):
            tree = trees[name]
            own = os.path.basename(tree)
            folder = os.path.join(tree, "app")
            cases = {
                "started in a subfolder": [stopped(folder)],
                "a name the compose file fixes": [
                    replace(stopped(tree), project="shop")
                ],
                "a second start in a subfolder": [
                    stopped(tree),
                    replace(stopped(folder), project=own),
                ],
            }
            for case, stacks in cases.items():
                with self.subTest(scope=scope, case=case):
                    self.assertEqual(self._emptied(name, *stacks, scope=scope), [])
            with self.subTest(scope=scope, case="its own stack"):
                emptied = self._emptied(name, stopped(tree), scope=scope)
                self.assertEqual(emptied, [own])

    def test_volumes_of_a_checkout_with_the_same_folder_name_stay(self) -> None:
        twin = os.path.join(self.root, "elsewhere", "Wt-Merged")
        git(self.repo, "worktree", "add", "-b", "twin", twin, "main")
        like_main = os.path.join(self.root, "elsewhere", "repo")
        git(self.repo, "branch", "spare", "merged")
        git(self.repo, "worktree", "add", like_main, "spare")

        for branch, tree in (("merged", self.merged_wt), ("spare", like_main)):
            with self.subTest(branch=branch):
                self.assertEqual(self._emptied(branch, stopped(tree), scope="all"), [])

    def test_the_plan_says_what_happens_to_the_volumes(self) -> None:
        self._pushed_worktree("pushed", None)
        said = {}
        for name in ("merged", "pushed"):
            tree = os.path.join(self.root, f"wt-{name}")
            plan = self._plan(host_ns=True, cwds={}, containers=[stopped(tree)])
            said[name] = gc._line(self._items(plan)[name])

        self.assertIn("stack wt-merged with its volumes", said["merged"])
        self.assertIn("stack wt-pushed without its volumes", said["pushed"])

    def test_a_stack_started_after_the_plan_keeps_the_worktree(self) -> None:
        plan = self._plan(host_ns=True, cwds={})
        item = self._items(plan)["merged"]
        self._containers([stack(self.merged_wt, "running")])

        self._execute(plan, item)

        self.assertTrue(item.result.startswith("skipped"), item.result)
        self.assertTrue(os.path.isdir(self.merged_wt))


class TestContainerListing(unittest.TestCase):
    def test_a_stack_started_through_a_link_belongs_to_the_folder_behind_it(
        self,
    ) -> None:
        root = isolated_root(self, {})
        os.makedirs(os.path.join(root, "tree", "app"))
        os.symlink(os.path.join(root, "tree"), os.path.join(root, "link"))
        listed = f"app\t{root}/link/app\timg\trunning\n"

        with patch.object(probes, "_docker", return_value=listed):
            containers = probes.list_compose_containers()

        self.assertEqual(
            containers, [stack(os.path.join(root, "tree", "app"), "running")]
        )


if __name__ == "__main__":
    unittest.main()
