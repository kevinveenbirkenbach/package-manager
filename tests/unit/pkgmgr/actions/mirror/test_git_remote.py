from __future__ import annotations

import unittest

from pkgmgr.actions.mirror.git_remote import (
    build_default_ssh_url,
    determine_primary_remote_url,
)
from pkgmgr.actions.mirror.types import RepoMirrorContext


class TestMirrorGitRemote(unittest.TestCase):
    def _ctx(self, *, file=None, config=None) -> RepoMirrorContext:
        return RepoMirrorContext(
            identifier="repo",
            repo_dir="/tmp/repo",
            config_mirrors=config or {},
            file_mirrors=file or {},
        )

    def test_build_default_ssh_url(self) -> None:
        repo = {"provider": "github.com", "account": "alice", "repository": "repo"}
        self.assertEqual(build_default_ssh_url(repo), "git@github.com:alice/repo.git")

    def test_determine_primary_prefers_origin_in_resolved(self) -> None:
        # resolved_mirrors = config + file (file wins), so put origin in file.
        repo = {"provider": "github.com", "account": "alice", "repository": "repo"}
        ctx = self._ctx(file={"origin": "git@github.com:alice/repo.git"})
        self.assertEqual(
            determine_primary_remote_url(repo, ctx), "git@github.com:alice/repo.git"
        )

    def test_determine_primary_falls_back_to_file_order(self) -> None:
        repo = {"provider": "github.com", "account": "alice", "repository": "repo"}
        ctx = self._ctx(file={"first": "git@a:first.git", "second": "git@a:second.git"})
        self.assertEqual(determine_primary_remote_url(repo, ctx), "git@a:first.git")

    def test_determine_primary_falls_back_to_config_order(self) -> None:
        repo = {"provider": "github.com", "account": "alice", "repository": "repo"}
        ctx = self._ctx(config={"cfg1": "git@c:one.git", "cfg2": "git@c:two.git"})
        self.assertEqual(determine_primary_remote_url(repo, ctx), "git@c:one.git")

    def test_determine_primary_fallback_default(self) -> None:
        repo = {"provider": "github.com", "account": "alice", "repository": "repo"}
        ctx = self._ctx()
        self.assertEqual(
            determine_primary_remote_url(repo, ctx), "git@github.com:alice/repo.git"
        )
