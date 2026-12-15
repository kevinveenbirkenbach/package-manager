from __future__ import annotations

import os
import unittest

from pkgmgr.actions.release.git_ops import ensure_clean_and_synced
from pkgmgr.core.git.commands import GitFfToUpstreamError, ff_to_upstream
from tests.support.git_sandbox import git, isolated_root, origin_and_repo


class TestFfToUpstream(unittest.TestCase):
    def setUp(self) -> None:
        root = isolated_root(self, {})
        self.origin, self.repo = origin_and_repo(root)
        self.peer = os.path.join(root, "peer")
        git(root, "clone", "-q", self.origin, self.peer)

    def _advance_origin(self, name: str) -> str:
        with open(os.path.join(self.peer, name), "w") as fh:
            fh.write(name)
        git(self.peer, "add", name)
        git(self.peer, "commit", "-m", name)
        git(self.peer, "push", "-q", "origin", "main")
        return git(self.peer, "rev-parse", "HEAD")

    def test_doubled_fetch_head_still_fast_forwards(self) -> None:
        ahead = self._advance_origin("ahead.txt")
        git(self.repo, "fetch", "-q", "origin")
        fetch_head = os.path.join(self.repo, ".git", "FETCH_HEAD")
        with open(fetch_head) as fh:
            listed = fh.read()
        with open(fetch_head, "w") as fh:
            fh.write(listed + listed)

        ff_to_upstream(cwd=self.repo, preview=False)

        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), ahead)

    def test_diverged_branch_is_refused(self) -> None:
        self._advance_origin("ahead.txt")
        git(self.repo, "fetch", "-q", "origin")
        with open(os.path.join(self.repo, "local.txt"), "w") as fh:
            fh.write("local")
        git(self.repo, "add", "local.txt")
        git(self.repo, "commit", "-m", "local")
        local = git(self.repo, "rev-parse", "HEAD")

        with self.assertRaises(GitFfToUpstreamError):
            ff_to_upstream(cwd=self.repo, preview=False)

        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), local)

    def test_release_sync_fetches_an_upstream_that_is_not_origin(self) -> None:
        git(self.repo, "remote", "add", "upstream", self.origin)
        git(self.repo, "fetch", "-q", "upstream")
        git(self.repo, "branch", "-q", "-u", "upstream/main")
        ahead = self._advance_origin("ahead.txt")
        os.chdir(self.repo)

        ensure_clean_and_synced(preview=False)

        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), ahead)

    def test_release_sync_runs_when_a_tag_shares_the_branch_name(self) -> None:
        git(self.repo, "tag", "main")
        ahead = self._advance_origin("ahead.txt")
        os.chdir(self.repo)

        ensure_clean_and_synced(preview=False)

        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), ahead)


if __name__ == "__main__":
    unittest.main()
