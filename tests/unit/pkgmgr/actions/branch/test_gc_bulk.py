from __future__ import annotations

import io
import json
import os
import subprocess
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import asdict
from unittest.mock import patch

from pkgmgr.actions.branch import gc, tree
from pkgmgr.actions.branch.gc_forge import ForgeFacts
from pkgmgr.actions.branch.sweep import execute as gc_execute
from pkgmgr.actions.branch.sweep import probes, scan
from pkgmgr.core.git.errors import GitRunError
from tests.support.git_sandbox import (
    GITLINK,
    Commit,
    add_history,
    git,
    git_calls,
    isolated_root,
)
from tests.support.time_limit import merge_check_times_out

SINGLE = 10**9
SCOPES = ("all", "branch", "worktree", "local", "purge")
ASKED = ("merge-base", "log")


def kinds(index: int) -> list[Commit]:
    """
    Args:
        index: tells the branches of one call from those of another.

    Returns:
        The commits of a merged, a squashed and an open branch and of the
        default that takes them, which starts at `main<index>`.
    """
    base, at = f"main{index}", 10 * index
    return [
        Commit(f"merged{index}", [base], {f"m{index}": "1\n"}, at + 1),
        Commit(f"squashed{index}", [base], {f"s{index}": "1\n"}, at + 2),
        Commit(f"open{index}", [base], {f"o{index}": "1\n"}, at + 3),
        Commit(f"join{index}", [base, f"merged{index}"], {f"m{index}": "1\n"}, at + 4),
        Commit(f"main{index + 1}", [f"join{index}"], {f"s{index}": "1\n"}, at + 5),
    ]


class BulkFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})

    def _repo(self, name: str, commits: list[Commit], default: str) -> dict[str, str]:
        """
        Args:
            name: the directory of the new repository below the root.
            commits: its commits; each gets a branch of its name.
            default: the commit of main, here and on origin.

        Returns:
            The id of each commit by its name.
        """
        self.repo = os.path.join(self.root, name)
        git(self.root, "init", "-q", "-b", "main", self.repo)
        ids = add_history(self.repo, commits)
        for branch, sha in ids.items():
            git(self.repo, "update-ref", f"refs/heads/{branch}", sha)
        git(self.repo, "reset", "-q", "--hard", ids[default])
        git(self.repo, "remote", "add", "origin", os.path.join(self.root, "none"))
        git(self.repo, "update-ref", "refs/remotes/origin/main", ids[default])
        return ids

    def _rounds(self, name: str, count: int) -> dict[str, str]:
        start = Commit("main0", [], {"start": "1\n"}, 0)
        commits = [start, *(c for index in range(count) for c in kinds(index))]
        return self._repo(name, commits, f"main{count}")

    def _plan(self, scope: str, lines: list[str], bulk_from: int) -> list[dict]:
        options = gc.PlanOptions(
            merged_into=lines,
            sizes=False,
            min_age=None,
            scope=scope,
            activity=True,
            hooks={},
            fetch=False,
            forge_source=lambda _urls: ForgeFacts(),
        )
        with patch.object(scan, "BULK_FROM", bulk_from):
            repo = gc.plan_repo(self.repo, [], False, options)
        return [asdict(item) for item in repo.items]

    def _assert_same_plan(self, lines: list[str]) -> dict[str, dict]:
        no_way_back = patch.object(scan, "_in_bulk", lambda _tips, read, _one: read())
        for scope in SCOPES:
            with self.subTest(scope=scope, lines=lines):
                with no_way_back:
                    bulk = self._plan(scope, lines, 1)
                self.assertEqual(bulk, self._plan(scope, lines, SINGLE))
        return {item["branch"]: item for item in self._plan("all", lines, 1)}


class TestProcesses(BulkFixture):
    def _processes(self, count: int) -> dict[str, int]:
        self._rounds(f"rounds{count}", count)
        with git_calls() as calls:
            self._plan("all", [], scan.BULK_FROM)
        names = [args[0] for args, _ in calls]
        own_repo = {name for name in names if name.startswith("--git-dir=")}
        return {name: names.count(name) for name in {*names, *ASKED} - own_repo}

    def test_only_a_branch_found_by_patch_id_starts_a_process_of_its_own(self) -> None:
        few, many = self._processes(4), self._processes(12)

        self.assertEqual(few.pop("cherry"), 4)
        self.assertEqual(many.pop("cherry"), 12)
        self.assertEqual(many, few)
        self.assertEqual((many["merge-base"], many["log"]), (0, 0))

    def test_few_branches_are_asked_one_by_one(self) -> None:
        self._rounds("one", 1)
        with git_calls() as calls:
            self._plan("all", [], scan.BULK_FROM)

        self.assertIn("merge-base", [args[0] for args, _ in calls])

    def test_a_long_history_is_asked_one_by_one(self) -> None:
        self._rounds("long", 4)
        whole = self._plan("all", [], 1)
        for module in (probes, scan):
            limit = patch.object(module, "COMMITS_PER_TIP", 0)
            with self.subTest(module.__name__), limit, git_calls() as calls:
                self.assertEqual(self._plan("all", [], 1), whole)
            self.assertIn("merge-base", [args[0] for args, _ in calls])

    def test_the_upstream_default_is_asked_once_for_all_branches(self) -> None:
        ids = self._rounds("fork", 4)
        git(self.repo, "update-ref", "refs/remotes/upstream/main", ids["join2"])
        items = [{"local_sha": sha} for sha in ids.values()]
        with git_calls() as calls:
            tree._upstream_merged(self.repo, ["upstream"], items)
        with patch.object(scan, "BULK_FROM", SINGLE):
            single = [{"local_sha": sha} for sha in ids.values()]
            tree._upstream_merged(self.repo, ["upstream"], single)

        names = [args[0] for args, _ in calls]
        self.assertEqual((names.count("rev-list"), names.count("merge-base")), (1, 0))
        self.assertEqual(items, single)
        self.assertEqual({item["upstream_merged"] for item in items}, {True, False})


class TestSamePlan(BulkFixture):
    def test_every_way_a_branch_can_relate_to_the_default(self) -> None:
        self._repo(
            "ways",
            [
                Commit("root", [], {"a": "1\n"}, 0),
                Commit("orphan", [], {"b": "1\n"}, 1),
                Commit("topic/two", ["root"], {"c": "1\n"}, 2),
                Commit("topic/two-more", ["topic/two"], {"d": "1\n"}, 3),
                Commit("half", ["topic/two"], {"half": "1\n"}, 4),
                Commit("same-path", ["root"], {"c": "2\n"}, 4),
                Commit("spaces", ["root"], {"c": " 1 \n"}, 4),
                Commit("path-space", ["root"], {"x y": "1\n"}, 4),
                Commit("nothing", ["root"], {}, 4),
                Commit("with-merge", ["half", "same-path"], {"d": "1\n"}, 5),
                Commit("other", ["root"], {"d": "1\n"}, 4),
                Commit("own-merge", ["topic/two", "other"], {"own": "1\n"}, 5),
                Commit("line", ["root"], {"e": "1\n"}, 5),
                Commit("in-line", ["line"], {"f": "1\n"}, 6),
                Commit("line-end", ["line", "in-line"], {"f": "1\n"}, 7),
                Commit("trunk", ["root"], {"c": "1\n"}, 8),
                Commit("trunk-end", ["trunk"], {"d": "1\n"}, 9),
                Commit("no-space", ["trunk-end"], {"xy": "1\n"}, 10),
                Commit("empty-end", ["no-space"], {}, 11),
            ],
            "empty-end",
        )
        git(self.repo, "update-ref", "refs/remotes/origin/half", "line-end")
        git(self.repo, "config", "branch.half.remote", "origin")
        git(self.repo, "config", "branch.half.merge", "refs/heads/half")
        git(self.repo, "config", "branch.spaces.remote", "origin")
        git(self.repo, "config", "branch.spaces.merge", "refs/heads/deleted")
        detached = os.path.join(self.root, "detached")
        git(self.repo, "worktree", "add", "-q", "--detach", detached, "with-merge")

        items = self._assert_same_plan([])
        self._assert_same_plan(["line-end"])

        found = {name for name, item in items.items() if item["merged_by"] == "patch"}
        self.assertLessEqual(
            {"topic/two", "topic/two-more", "spaces", "path-space"}, found
        )
        self.assertFalse({"half", "same-path", "with-merge", "own-merge"} & found)

    def test_dates_that_run_backwards(self) -> None:
        old = [
            Commit(f"slow{i}", [f"slow{i - 1}" if i else "fork"], {f"w{i}": "1\n"}, i)
            for i in range(12)
        ]
        self._repo(
            "clocks",
            [
                Commit("root", [], {"a": "1\n"}, 500),
                Commit("fork", ["root"], {"a": "2\n"}, 900),
                *old,
                Commit("end", ["slow11"], {"z": "1\n"}, 901),
                Commit("late", ["fork"], {"y": "1\n"}, 902),
            ],
            "end",
        )
        self._assert_same_plan([])

    def test_a_rebase_in_one_second_onto_commits_from_the_future(self) -> None:
        def _chain(name: str, count: int, start: list[str], *at: int) -> list[Commit]:
            above = [start, *([f"{name}{i}"] for i in range(count))]
            return [
                Commit(f"{name}{i}", above[i], {f"{name}{i}": "1\n"}, at[i % len(at)])
                for i in range(count)
            ]

        self._repo(
            "seconds",
            [
                *_chain("ahead", 10, [], *range(5, 15)),
                *_chain("rebased", 9, ["ahead9"], 0),
                Commit("topic", ["rebased0"], {"topic": "1\n"}, 1),
                Commit("open", ["rebased0"], {"open": "1\n"}, 1),
                Commit("end", ["rebased8"], {"topic": "1\n"}, 2),
            ],
            "end",
        )
        self._assert_same_plan([])

    def test_a_submodule_the_config_ignores(self) -> None:
        one, two = f"{GITLINK}{'1' * 40}", f"{GITLINK}{'2' * 40}"
        modules = '[submodule "lib"]\npath = lib\nurl = ./lib\n'
        start = {"a": "1\n", "lib": one, ".gitmodules": modules}
        self._repo(
            "modules",
            [
                Commit("root", [], start, 0),
                Commit("both", ["root"], {"a": "2\n", "lib": two}, 1),
                Commit("end", ["root"], {"a": "2\n"}, 2),
            ],
            "end",
        )
        git(self.repo, "config", "diff.ignoreSubmodules", "all")
        git(self.repo, "config", "submodule.lib.ignore", "all")

        self.assertEqual(self._assert_same_plan([])["both"]["merged_by"], "patch")

    def test_a_remote_ref_that_is_no_commit(self) -> None:
        ids = self._rounds("tags", 3)
        git(self.repo, "tag", "-a", "-m", "t", "note", ids["open1"])
        note = git(self.repo, "rev-parse", "refs/tags/note")
        git(self.repo, "update-ref", "refs/remotes/origin/note", note)

        self.assertIsNone(self._assert_same_plan([])["open1"]["merged_by"])

    def test_a_failed_bulk_read(self) -> None:
        self._rounds("failing", 4)
        whole = self._plan("all", [], SINGLE)
        for name in ("read_history", "changed_paths"):
            failing = patch.object(scan, name, side_effect=GitRunError("timed out"))
            with self.subTest(name), failing:
                self.assertEqual(self._plan("all", [], 1), whole)

    def test_a_failed_cherry_keeps_only_its_branch(self) -> None:
        ids = self._rounds("cherry", 4)
        with merge_check_times_out(ids["squashed2"]):
            items = {i["branch"]: i for i in self._plan("all", [], 1)}

        self.assertIn("git cherry timed out after 60 s", items["squashed2"]["skip"])
        self.assertEqual(items["squashed2"]["actions"], [])
        self.assertEqual(items["squashed1"]["merged_by"], "patch")

    def test_no_ref_can_be_named_like_the_key_of_all_remotes(self) -> None:
        check = ["git", "check-ref-format", probes.ANY_REMOTE]
        self.assertNotEqual(subprocess.run(check, check=False).returncode, 0)


class TestDeletion(BulkFixture):
    def _clean(self) -> dict[str, dict]:
        out = io.StringIO()
        with (
            patch.object(scan, "BULK_FROM", 1),
            patch.object(gc, "host_pid_namespace", return_value=True),
            patch.object(probes, "_process_cwds", return_value={}),
            redirect_stdout(out),
            redirect_stderr(io.StringIO()),
        ):
            gc.cleanup(
                [self.repo],
                scope="local",
                apply=True,
                as_json=True,
                include=[],
                exclude=[],
                merged_into=[],
                sizes=False,
                min_age=None,
                hooks={},
            )
        items = json.loads(out.getvalue())["repos"][0]["items"]
        return {item["branch"]: item for item in items if item["result"]}

    def test_git_is_asked_again_for_each_branch(self) -> None:
        self._rounds("asked", 4)
        with git_calls() as calls:
            done = self._clean()

        asked = [args[-2] for args, _ in calls if args[0] == "merge-base"]
        self.assertEqual(set(done), {f"merged{index}" for index in range(4)})
        self.assertEqual({item["result"] for item in done.values()}, {"done"})
        self.assertLessEqual({item["local_sha"] for item in done.values()}, set(asked))

    def test_a_default_moved_back_after_the_plan_saves_the_branches(self) -> None:
        ids = self._rounds("moved", 4)
        rebuild = gc_execute._rebuild

        def _move_back(*args: object) -> object:
            git(self.repo, "update-ref", "refs/remotes/origin/main", ids["main0"])
            return rebuild(*args)

        with patch.object(gc_execute, "_rebuild", side_effect=_move_back):
            done = self._clean()

        self.assertIn("merged3", done)
        for item in done.values():
            self.assertTrue(item["result"].startswith("skipped: changed since plan"))
        self.assertEqual(git(self.repo, "rev-parse", "merged3"), ids["merged3"])

    def test_no_git_process_of_scope_local_sees_the_callers_git_variables(self) -> None:
        self._rounds("strict", 4)
        with patch.dict(os.environ, {"GIT_FROM_CALLER": "1"}), git_calls() as calls:
            self._clean()

        seen = {args[0] for args, env in calls if not env or "GIT_FROM_CALLER" in env}
        self.assertIn("cherry", {args[0] for args, _ in calls})
        self.assertEqual(seen, set())


if __name__ == "__main__":
    unittest.main()
