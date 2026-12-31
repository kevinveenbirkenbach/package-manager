from __future__ import annotations

import json
import os
import sys
import unittest
from contextlib import redirect_stdout
from io import StringIO
from types import ModuleType, SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.branch import gc_forge, tree
from tests.integration.branch.on_github.test_branch_gc_owner_tokens import (
    ADDRESSES,
    NO_ANSWERS,
    PULL_INTO_SQUASHED,
    PrivateGithub,
    fails,
)
from tests.integration.branch.test_branch_gc_forks import OURS, THEIRS
from tests.integration.test_branch_gc import GcFixture
from tests.support.git_sandbox import git

OWN_TOKENS = {"me": "t0ken-of-me", "team": "t0ken-of-team"}


def keyring(tokens: dict[str, str]) -> ModuleType:
    """
    Args:
        tokens: each owner with a token of GitHub, `-` for the one of nobody.

    Returns:
        A Secret Service that holds exactly these.
    """

    def search_items(_connection: object, query: dict[str, str]):
        host, _, owner = query["username"].partition("|")
        known = (query["service"], host) == ("pkgmgr:github", "github.com")
        token = tokens.get(owner, "") if known else ""
        item = SimpleNamespace(is_locked=lambda: False, get_secret=token.encode)
        return iter([item] if token else [])

    module = ModuleType("secretstorage")
    module.exceptions = SimpleNamespace(SecretStorageException=RuntimeError)
    module.dbus_init = lambda: SimpleNamespace(close=lambda: None)
    module.search_items = search_items
    return module


class TreeOnGithubTests(GcFixture, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        git(self.repo, "remote", "set-url", "origin", ADDRESSES["origin"])
        git(self.repo, "remote", "add", "upstream", ADDRESSES["upstream"])
        folder = patch.dict(
            os.environ, {"XDG_CACHE_HOME": os.path.join(self.root, "cache")}
        )
        folder.start()
        self.addCleanup(folder.stop)

    def _tree(self, github: PrivateGithub, tokens: dict[str, str]) -> dict:
        said = StringIO()
        with (
            self._host({}),
            patch.object(gc_forge, "HttpClient", return_value=github),
            patch.dict(sys.modules, {"secretstorage": keyring(tokens)}),
            redirect_stdout(said),
        ):
            tree.branch_tree(
                [self.repo],
                fmt="json",
                output=None,
                worktrees_root=os.path.join(self.root, "none"),
                hooks={},
            )
        return json.loads(said.getvalue())

    def test_each_repository_is_asked_with_the_token_of_its_owner(self) -> None:
        for tokens in (OWN_TOKENS, {"-": "t0ken-of-me", "team": "t0ken-of-team"}):
            with self.subTest(tokens=tokens):
                found = self._tree(PrivateGithub(self.squashed_sha), tokens)

                self.assertEqual(found["repos"][0]["forge"], "live")
                self.assertTrue(found["delete_ready"])
                self.assertIsNone(found["delete_reason"])
                self._forget()

    def test_the_token_of_one_owner_never_asks_for_another_one(self) -> None:
        found = self._tree(PrivateGithub(self.squashed_sha), {"me": "t0ken-of-me"})

        missing = "unavailable: no GitHub token in the Secret Service"
        self.assertEqual(found["repos"][0]["forge"], missing)

    def _skipped(self, github: PrivateGithub) -> dict[str, str | None]:
        """
        Returns:
            Why each branch stays in the tree.
        """
        items = self._tree(github, OWN_TOKENS)["repos"][0]["items"]
        return {item["branch"]: item["skip"] for item in items}

    def test_a_silent_github_holds_what_cleanup_holds_then(self) -> None:
        git(self.repo, "branch", "local-done", "merged")
        broken = {f"{THEIRS}/pulls": fails(NO_ANSWERS["broken"])}

        skipped = self._skipped(PrivateGithub(self.squashed_sha, broken))

        self.assertEqual(skipped["local-done"], "forge did not answer")

    def test_the_cache_knows_what_a_pull_request_goes_into(self) -> None:
        github = PrivateGithub(
            self.squashed_sha, {f"{OURS}/pulls": fails(PULL_INTO_SQUASHED)}
        )
        for source in ("live", "cached"):
            with self.subTest(source=source):
                skipped = self._skipped(github)

                self.assertEqual(skipped["squashed"], "open-pr #9 goes into it")

    def _forget(self) -> None:
        for folder, _, names in os.walk(os.environ["XDG_CACHE_HOME"]):
            for name in names:
                os.remove(os.path.join(folder, name))


if __name__ == "__main__":
    unittest.main()
