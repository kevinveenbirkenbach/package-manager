from __future__ import annotations

import unittest
from types import SimpleNamespace


class TestResolveRepositoryPath(unittest.TestCase):
    def test_explicit_directory_key_wins(self) -> None:
        from pkgmgr.cli.tools.paths import resolve_repository_path

        ctx = SimpleNamespace(repositories_base_dir="/base", repositories_dir="/base2")
        repo = {"directory": "/explicit/repo"}

        self.assertEqual(resolve_repository_path(repo, ctx), "/explicit/repo")

    def test_path_like_keys_other_than_directory_are_ignored(self) -> None:
        from pkgmgr.cli.tools.paths import resolve_repository_path

        ctx = SimpleNamespace(repositories_base_dir="/base", repositories_dir=None)
        repo = {
            "provider": "github.com",
            "account": "acme",
            "repository": "demo",
            "path": "/custom",
            "workspace": "/ws",
            "workspace_dir": "/wsd",
        }

        self.assertEqual(
            resolve_repository_path(repo, ctx), "/base/github.com/acme/demo"
        )

    def test_fallback_prefers_repositories_base_dir(self) -> None:
        from pkgmgr.cli.tools.paths import resolve_repository_path

        ctx = SimpleNamespace(repositories_base_dir="/base", repositories_dir="/base2")
        repo = {"provider": "github.com", "account": "acme", "repository": "demo"}

        self.assertEqual(
            resolve_repository_path(repo, ctx), "/base/github.com/acme/demo"
        )

    def test_raises_if_no_base_dir_in_context(self) -> None:
        from pkgmgr.cli.tools.paths import resolve_repository_path

        ctx = SimpleNamespace(repositories_base_dir=None, repositories_dir=None)
        repo = {"provider": "github.com", "account": "acme", "repository": "demo"}

        with self.assertRaises(RuntimeError) as cm:
            resolve_repository_path(repo, ctx)

        self.assertIn("Cannot resolve repositories base directory", str(cm.exception))
