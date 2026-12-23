from __future__ import annotations

import io
import json
import os
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch

import yaml

from pkgmgr.actions.branch.sweep import probes
from pkgmgr.actions.worktree import up
from pkgmgr.cli.commands.worktree import handle_gc, handle_worktree
from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser
from pkgmgr.core.config.load import load_config
from tests.integration.worktree.test_worktree import WorktreeFixture
from tests.support.git_sandbox import git


class TestLoadedConfigCli(WorktreeFixture, unittest.TestCase):
    HOOKS = ("worktree-init", "worktree-fini")

    def setUp(self) -> None:
        super().setUp()
        self.addCleanup(os.chdir, os.getcwd())
        self.markers = {h: os.path.join(self.root, f"{h}-ran") for h in self.HOOKS}

    def _ctx(self, directory: str, pinned: bool) -> CLIContext:
        location = up.worktree_location(self.origin)
        provider, _, rest = location.partition("/")
        account, _, repository = rest.rpartition("/")
        config: dict = {
            "directories": {"worktrees": os.path.join(self.root, "wts")},
            "repositories": [
                {
                    "provider": provider,
                    "account": account,
                    "repository": repository,
                    "directory": directory,
                }
            ],
        }
        if pinned:
            config["worktree_hooks"] = {
                location: {h: ["touch", m] for h, m in self.markers.items()}
            }
        config_dir = os.path.join(self.root, "config")
        os.makedirs(config_dir, exist_ok=True)
        user_config = os.path.join(config_dir, "config.yaml")
        with open(user_config, "w") as fh:
            yaml.safe_dump(config, fh)
        merged = load_config(user_config)
        return CLIContext(
            config_merged=merged,
            repositories_base_dir=os.path.join(self.root, "repos"),
            all_repositories=merged["repositories"],
            binaries_dir=os.path.join(self.root, "bin"),
            user_config_path=user_config,
        )

    def _run(self, argv: list[str], ctx: CLIContext) -> tuple[int, str]:
        os.chdir(self.repo)
        out = io.StringIO()
        with (
            self._host({}),
            patch.object(probes, "_docker", return_value=""),
            patch("pkgmgr.cli.commands.branch.refresh_tree"),
            patch("pkgmgr.cli.commands.worktree.refresh_tree"),
            redirect_stdout(out),
            self.assertRaises(SystemExit) as exit_ctx,
        ):
            dispatch_command(create_parser("test").parse_args(argv), ctx)
        return exit_ctx.exception.code, out.getvalue()

    def test_gc_dry_run_with_config_lacking_worktree_hooks(self) -> None:
        code, out = self._run(["gc", "--json"], self._ctx(self.repo, pinned=False))

        self.assertEqual(code, 0)
        self.assertEqual(json.loads(out)["repos"][0]["repo"], self.repo)

    def test_origin_url_of_a_managed_repository_selects_no_pin(self) -> None:
        managed = os.path.join(self.root, "managed")
        git(self.root, "clone", "--quiet", self.repo, managed)
        ctx = self._ctx(managed, pinned=True)

        code, out = self._run(["worktree", "up", "feature/a", "--json"], ctx)
        self.assertEqual((code, json.loads(out)["hook"]), (0, "none"))
        self.assertEqual(self._run(["gc", "--apply", "--branch", "merged"], ctx)[0], 0)

        self.assertFalse(os.path.exists(self.markers["worktree-init"]))
        self.assertFalse(os.path.exists(self.markers["worktree-fini"]))
        self.assertFalse(os.path.exists(self.merged_wt))

    def test_pinned_directory_borrowing_another_git_dir_runs_no_pin(self) -> None:
        borrower = os.path.join(self.root, "borrower")
        git(self.root, "init", "--quiet", "-b", "main", borrower)
        with open(os.path.join(borrower, ".git", "commondir"), "w") as fh:
            fh.write(os.path.join(self.repo, ".git") + "\n")
        ctx = self._ctx(borrower, pinned=True)

        code, out = self._run(
            ["gc", "--all", "--apply", "--json", "--branch", "merged"], ctx
        )

        warnings = json.loads(out)["repos"][0]["warnings"]
        self.assertEqual(code, 0)
        self.assertTrue(any("pinned hooks skipped" in w for w in warnings))
        self.assertFalse(os.path.exists(self.markers["worktree-fini"]))

    def test_managed_repository_runs_its_pins(self) -> None:
        ctx = self._ctx(self.repo, pinned=True)

        code, out = self._run(["worktree", "up", "feature/b", "--json"], ctx)
        self.assertEqual((code, json.loads(out)["hook"]), (0, "worktree-init"))
        self.assertEqual(self._run(["gc", "--apply", "--branch", "merged"], ctx)[0], 0)

        self.assertTrue(os.path.exists(self.markers["worktree-init"]))
        self.assertTrue(os.path.exists(self.markers["worktree-fini"]))
        self.assertFalse(os.path.exists(self.merged_wt))


class TestWorktreeCli(unittest.TestCase):
    def test_branch_gc_is_gone(self) -> None:
        with self.assertRaises(SystemExit):
            create_parser("test").parse_args(["branch", "gc"])

    def test_up_forwards_to_worktree_up(self) -> None:
        args = create_parser("test").parse_args(
            [
                "worktree",
                "up",
                "feature/x",
                "--base",
                "origin/main",
                "--path",
                "/srv/wt/x",
                "--json",
            ]
        )
        pins = {"worktree-init": ["true"]}
        ctx = SimpleNamespace(
            repositories_base_dir="/srv",
            config_merged={
                "directories": {"worktrees": "~/wt"},
                "repositories": [
                    {"provider": "host", "account": "o", "repository": "r"}
                ],
                "worktree_hooks": {"host/o/r": pins, "host/o/unmanaged": pins},
            },
        )
        with (
            patch("pkgmgr.cli.commands.worktree.worktree_up", return_value=0) as run_up,
            patch("pkgmgr.cli.commands.worktree.refresh_tree") as refresh,
            self.assertRaises(SystemExit) as exit_ctx,
        ):
            handle_worktree(args, ctx)

        self.assertEqual(exit_ctx.exception.code, 0)
        run_up.assert_called_once_with(
            ".",
            "feature/x",
            base="origin/main",
            worktrees_dir="~/wt",
            path="/srv/wt/x",
            hooks={os.path.realpath("/srv/host/o/r"): pins},
            as_json=True,
            pull=None,
            push=None,
        )
        refresh.assert_called_once()

    def test_cleanup_and_gc_pick_their_scope(self) -> None:
        for argv, handler, scope in (
            (["worktree", "cleanup", "--apply"], handle_worktree, "worktree"),
            (["gc", "--apply"], handle_gc, "all"),
        ):
            with self.subTest(scope=scope):
                args = create_parser("test").parse_args(argv)
                ctx = SimpleNamespace(
                    config_merged={"worktree_hooks": {}, "repositories": []}
                )
                with (
                    patch(
                        "pkgmgr.cli.commands.branch.main_repo_root", return_value="/r"
                    ),
                    patch(
                        "pkgmgr.cli.commands.branch.cleanup", return_value=0
                    ) as run_cleanup,
                    patch("pkgmgr.cli.commands.branch.refresh_tree") as refresh,
                    self.assertRaises(SystemExit),
                ):
                    handler(args, ctx)
                self.assertEqual(run_cleanup.call_args.kwargs["scope"], scope)
                self.assertTrue(run_cleanup.call_args.kwargs["apply"])
                self.assertEqual(run_cleanup.call_args.kwargs["hooks"], {})
                refresh.assert_called_once_with(["/r"], ctx)

    def test_orphans_requires_explicit_limits(self) -> None:
        with self.assertRaises(SystemExit):
            create_parser("test").parse_args(["worktree", "orphans"])
        args = create_parser("test").parse_args(
            ["worktree", "orphans", "--stale-days", "7", "--top", "5"]
        )
        self.assertEqual((args.stale_days, args.top), (7, 5))


if __name__ == "__main__":
    unittest.main()
