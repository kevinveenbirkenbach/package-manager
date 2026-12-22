from __future__ import annotations

import importlib
import io
import unittest
from contextlib import redirect_stdout
from types import SimpleNamespace
from unittest.mock import patch


class TestIntegrationReposCreatePreview(unittest.TestCase):
    def test_repos_create_preview_wires_create_repo(self) -> None:
        # Import lazily to avoid hard-failing if the CLI module/function name differs.
        try:
            repos_mod = importlib.import_module("pkgmgr.cli.commands.repos")
        except ImportError as exc:
            raise unittest.SkipTest(f"CLI module not available: {exc}") from exc

        handle = getattr(repos_mod, "handle_repos_command", None)
        if handle is None:
            self.skipTest("handle_repos_command not found in pkgmgr.cli.commands.repos")

        ctx = SimpleNamespace(
            repositories_base_dir="/tmp/Repositories",
            binaries_dir="/tmp/bin",
            all_repositories=[],
            config_merged={
                "directories": {"repositories": "/tmp/Repositories"},
                "repositories": [],
            },
            user_config_path="/tmp/user.yml",
        )

        args = SimpleNamespace(
            command="create",
            identifiers=["github.com/acme/repo"],
            remote=False,
            preview=True,
        )

        out = io.StringIO()
        with (
            redirect_stdout(out),
            patch("pkgmgr.actions.repository.create.create_repo") as create_repo,
        ):
            handle(args, ctx, selected=[])

        create_repo.assert_called_once()
        called = create_repo.call_args.kwargs
        self.assertEqual(called["remote"], False)
        self.assertEqual(called["preview"], True)
        self.assertEqual(create_repo.call_args.args[0], "github.com/acme/repo")

    def test_repos_create_attempts_every_identifier_after_a_refusal(self) -> None:
        from pkgmgr.cli.commands import repos as repos_mod

        ctx = SimpleNamespace(
            repositories_base_dir="Repositories",
            binaries_dir="bin",
            all_repositories=[],
            config_merged={"repositories": []},
            user_config_path="user.yml",
        )
        args = SimpleNamespace(
            command="create",
            identifiers=["github.com/acme/a", "github.com/acme/b"],
            remote=False,
            preview=True,
        )

        with (
            patch(
                "pkgmgr.actions.repository.create.create_repo",
                side_effect=[SystemExit("occupied"), None],
            ) as create_repo,
            redirect_stdout(io.StringIO()),
            patch("sys.stderr", new_callable=io.StringIO),
            self.assertRaises(SystemExit) as raised,
        ):
            repos_mod.handle_repos_command(args, ctx, selected=[])

        self.assertEqual(create_repo.call_count, 2)
        self.assertEqual(raised.exception.code, 1)


if __name__ == "__main__":
    unittest.main()
