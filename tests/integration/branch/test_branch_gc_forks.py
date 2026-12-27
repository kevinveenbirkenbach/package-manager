from __future__ import annotations

import json
import os
import unittest
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.actions.branch import gc, gc_forge, tree
from pkgmgr.actions.branch.gc_forge import ForgeFacts
from pkgmgr.actions.branch.sweep import plan
from pkgmgr.core.remote_provisioning.http.client import HttpResponse
from tests.integration.test_branch_gc import GcFixture
from tests.support.git_sandbox import git

OURS, THEIRS = "me/tool", "team/tool"
MERGED_AT = "2026-12-01T00:00:00Z"


class FakeGithub:
    """
    Attributes:
        parents: a repository -> the one it is a fork of.
        merged: head sha of pull request 7, which is merged in THEIRS.
    """

    def __init__(self, parents: dict[str, str], merged: str) -> None:
        self.parents = parents
        self.merged = merged

    def _pulls(self) -> list[dict]:
        head = {"sha": self.merged, "ref": "squashed"}
        base = {"ref": "main"}
        return [{"number": 7, "merged_at": MERGED_AT, "head": head, "base": base}]

    def _repository(self, name: str) -> dict:
        if name not in self.parents:
            return {"full_name": name}
        parent = {"full_name": self.parents[name]}
        return {"full_name": name, "parent": parent, "source": parent}

    def request_json(self, _method: str, url: str, headers: dict) -> HttpResponse:
        path = url.removeprefix(f"{gc_forge.GITHUB_API}/repos/")
        answer: object = []
        if path.count("/") == 1:
            answer = self._repository(path)
        elif path.startswith(f"{THEIRS}/pulls?"):
            answer = self._pulls()
        return HttpResponse(status=200, text=json.dumps(answer))


class TestMergesOfAnotherRepository(GcFixture, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        other = os.path.join(self.root, "other.git")
        git(self.root, "clone", "--bare", self.origin, other)
        git(self.repo, "remote", "add", "other", other)

    def _cleanup(self, parents: dict[str, str], origin: str) -> str:
        """
        Args:
            parents: what FakeGithub knows of forks.
            origin: the address of origin that the forge is asked about.

        Returns:
            What the cleanup of the branch squashed printed.
        """
        addresses = {
            "origin": origin,
            "other": f"https://github.com/{THEIRS}.git",
        }
        github = FakeGithub(parents, self.squashed_sha)
        fetch = gc_forge.fetch_forge_facts
        token = SimpleNamespace(token="t0ken")
        said = StringIO()
        with (
            self._host({}),
            patch.object(gc_forge.TokenResolver, "get_token", return_value=token),
            patch.object(gc_forge, "HttpClient", return_value=github),
            patch.object(plan, "fetch_forge_facts", lambda _urls: fetch(addresses)),
            redirect_stdout(said),
            redirect_stderr(said),
        ):
            gc.cleanup(
                [self.repo],
                scope="branch",
                apply=True,
                as_json=False,
                include=["squashed"],
                exclude=[],
                merged_into=[],
                sizes=False,
                min_age=None,
                hooks={},
            )
            self.tree_facts = tree.forge_facts(addresses, "t0ken", None)[0]
        return said.getvalue()

    def _left(self) -> list[bool]:
        places = (self.repo, self.origin)
        return [bool(git(place, "branch", "--list", "squashed")) for place in places]

    def test_a_merge_in_a_repository_that_is_no_parent_is_no_proof(self) -> None:
        for origin in (f"git@github.com:{OURS}.git", "https://git.example.org/me/tool"):
            with self.subTest(origin=origin):
                said = self._cleanup({}, origin)

                self.assertEqual(self._left(), [True, True], said)
                self.assertIn(f"{THEIRS}#7", said)
                self.assertEqual(self.tree_facts.merged_heads, {})

    def test_a_merge_in_the_parent_of_origin_is_proof(self) -> None:
        said = self._cleanup({OURS: THEIRS}, f"git@github.com:{OURS}.git")

        self.assertEqual(self._left(), [False, False], said)
        self.assertEqual(self.tree_facts.merged_heads, {self.squashed_sha: {"main": 7}})

    def test_the_head_of_another_remote_is_not_the_default_of_origin(self) -> None:
        git(self.repo, "remote", "set-head", "origin", "--delete")
        git(self.repo, "config", "remote.origin.followRemoteHEAD", "never")
        git(self.repo, "push", "other", "squashed:main", "--force")
        git(self.repo, "fetch", "other")
        git(self.repo, "remote", "set-head", "other", "main")

        plan_of_all = self._plan(host_ns=True, cwds={})

        self.assertEqual(plan_of_all.default, "origin/main")

    def test_a_ref_that_is_not_exactly_one_branch_refuses_the_repository(self) -> None:
        git(self.repo, "branch", "line", "main")
        git(self.repo, "tag", "line", "squashed")
        git(self.repo, "tag", "v1", "squashed")
        for ref in ("line", "v1", "squashed~0", self.squashed_sha):
            for scope in ("branch", "all"):
                with self.subTest(ref=ref, scope=scope):
                    code, said = self._merged_into(scope, ref)
                    self.assertEqual((code, self._left()), (2, [True, True]), said)
                    self.assertIn(ref, said)

        code, said = self._merged_into("branch", "refs/heads/squashed")
        self.assertEqual(code, 0, said)

    def _merged_into(self, scope: str, ref: str) -> tuple[int, str]:
        """
        Args:
            scope: what the cleanup looks at.
            ref: the line that counts beside the default branch.

        Returns:
            The exit code and what the cleanup of the branch squashed printed.
        """
        self.forge = ForgeFacts(merged_heads={}, open_heads={})
        said = StringIO()
        with self._host({}), redirect_stdout(said), redirect_stderr(said):
            code = gc.cleanup(
                [self.repo],
                scope=scope,
                apply=True,
                as_json=False,
                include=["squashed"],
                exclude=[],
                merged_into=[ref],
                sizes=False,
                min_age=None,
                hooks={},
            )
        return code, said.getvalue()

    def test_facts_that_were_kept_are_the_same_as_new_ones(self) -> None:
        self._cleanup({OURS: THEIRS}, f"git@github.com:{OURS}.git")
        first = self.tree_facts
        with patch.object(gc_forge, "HttpClient", side_effect=AssertionError):
            again, label = tree.forge_facts(
                {
                    "origin": f"git@github.com:{OURS}.git",
                    "other": f"https://github.com/{THEIRS}.git",
                },
                None,
                "no token",
            )
        self.assertEqual((again, label), (first, "cached"))


if __name__ == "__main__":
    unittest.main()
