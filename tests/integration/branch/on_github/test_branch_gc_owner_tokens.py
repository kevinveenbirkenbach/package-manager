from __future__ import annotations

import json
import os
import unittest
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from itertools import cycle, product
from unittest.mock import patch

from pkgmgr.actions.branch import gc, gc_forge
from pkgmgr.actions.branch.sweep import plan
from pkgmgr.core.remote_provisioning.http.client import HttpResponse
from pkgmgr.core.remote_provisioning.http.errors import HttpError
from tests.integration.branch.test_branch_gc_forks import OURS, THEIRS, FakeGithub
from tests.integration.test_branch_gc import GcFixture
from tests.support.git_sandbox import git
from tests.unit.pkgmgr.core.git.ssh_alias import with_ssh_alias

ADDRESSES = {
    "origin": f"git@github.com:{OURS}.git",
    "upstream": f"ssh://git@ssh.github.com:443/{THEIRS}.git",
}
NO_ANSWERS = {
    "no network": HttpError(status=0, message="timed out"),
    "no access": HttpError(status=403, message="HTTP Error 403: Forbidden"),
    "broken": HttpError(status=502, message="HTTP Error 502: Bad Gateway"),
    "a page of a proxy": "<html>",
    "an error as answer": '{"message": "Server Error"}',
    "an empty answer": "",
    "an empty object": "{}",
    "an empty text": '""',
}
QUESTIONS = [
    (name, path) for name in (OURS, THEIRS) for path in ("pulls", "branches?protected")
]
TOKENS = {
    "PKGMGR_GITHUB_TOKEN_GITHUB_COM_ME": "t0ken-of-me",
    "PKGMGR_GITHUB_TOKEN_GITHUB_COM_TEAM": "t0ken-of-team",
    "PKGMGR_GITHUB_TOKEN": "t0ken-of-all",
}
EVERYTHING = {
    "scope": "all",
    "apply": True,
    "min_age": None,
    "hooks": {},
    "sizes": False,
    "as_json": False,
    "merged_into": [],
    "exclude": [],
    "include": [],
}

PULL_INTO_SQUASHED = json.dumps(
    [
        {
            "number": 9,
            "state": "open",
            "merged_at": None,
            "head": {"sha": "0" * 40, "ref": "next"},
            "base": {"ref": "squashed"},
        }
    ]
)


def fails(answer: Exception | str) -> Callable[[], HttpResponse]:
    def answered() -> HttpResponse:
        if isinstance(answer, Exception):
            raise answer
        return HttpResponse(status=200, text=answer)

    return answered


class PrivateGithub(FakeGithub):
    """
    Attributes:
        broken: a repository -> what it answers instead of its facts.
    """

    def __init__(self, merged: str, broken: dict[str, Callable] | None = None) -> None:
        super().__init__({OURS: THEIRS}, merged)
        self.broken = broken or {}

    def request_json(
        self, method: str, url: str, headers: dict, **_: object
    ) -> HttpResponse:
        path = url.removeprefix(f"{gc_forge.GITHUB_API}/repos/")
        owner = path.partition("/")[0]
        if headers.get("Authorization") != f"Bearer t0ken-of-{owner}":
            raise HttpError(status=404, message="HTTP Error 404: Not Found")
        for name, answer in self.broken.items():
            if path.startswith(name):
                return answer()
        return super().request_json(method, url, headers)


class TestOwnerTokens(GcFixture, unittest.TestCase):
    def setUp(self) -> None:
        super().setUp()
        git(self.repo, "branch", "local-done", "merged")
        tokens = patch.dict(os.environ, TOKENS)
        tokens.start()
        self.addCleanup(tokens.stop)

    def _everything(self) -> tuple[str, str, str]:
        return (
            git(self.repo, "for-each-ref"),
            git(self.origin, "for-each-ref"),
            git(self.repo, "worktree", "list"),
        )

    def _cleanup(self, github: FakeGithub) -> tuple[int, str]:
        fetch = gc_forge.fetch_forge_facts
        said = StringIO()
        with (
            self._host({}),
            patch.object(gc_forge, "HttpClient", return_value=github),
            patch.object(plan, "fetch_forge_facts", lambda _urls: fetch(ADDRESSES)),
            redirect_stdout(said),
            redirect_stderr(said),
        ):
            code = gc.cleanup([self.repo], **EVERYTHING)
        return code, said.getvalue()

    def test_each_repository_is_asked_with_the_token_of_its_owner(self) -> None:
        code, said = self._cleanup(PrivateGithub(self.squashed_sha))

        left = git(self.repo, "branch", "--list", "squashed", "local-done")
        self.assertEqual((code, left), (0, ""), said)
        self.assertNotIn("t0ken", said)

    def test_a_repository_that_is_gone_names_the_way_on(self) -> None:
        gone = HttpError(status=404, message="HTTP Error 404: Not Found")
        refused = HttpError(status=403, message="HTTP Error 403: Forbidden")
        way_on = f"When {THEIRS} is gone, take its remote out with 'git remote remove'"
        before = self._everything()
        for answer, named in ((gone, True), (refused, False)):
            with self.subTest(answer=answer):
                github = PrivateGithub(self.squashed_sha, {THEIRS: fails(answer)})

                _, said = self._cleanup(github)

                self.assertEqual(self._everything(), before, said)
                self.assertEqual(way_on in said, named, said)

    def test_nothing_is_deleted_without_an_answer(self) -> None:
        before = self._everything()
        for (reason, answer), (name, path) in zip(
            NO_ANSWERS.items(), cycle(QUESTIONS), strict=False
        ):
            with self.subTest(reason=reason, name=name, path=path):
                broken = {f"{name}/{path}": fails(answer)}
                github = PrivateGithub(self.squashed_sha, broken)

                code, said = self._cleanup(github)

                self.assertEqual((code, self._everything()), (0, before), said)
                self.assertIn(f"GitHub API failed for {name}", said)
                self.assertNotIn("t0ken", said)

    def test_a_branch_that_an_open_pull_request_goes_into_stays(self) -> None:
        github = PrivateGithub(
            self.squashed_sha, {f"{OURS}/pulls": fails(PULL_INTO_SQUASHED)}
        )

        _, said = self._cleanup(github)

        for place in (self.repo, self.origin):
            left = git(place, "branch", "--list", "squashed", "local-done")
            self.assertEqual(left.strip(), "squashed", said)
        self.assertIn("open-pr #9 goes into it", said)

    def test_a_pull_request_behind_an_ssh_alias_holds_its_branch(self) -> None:
        with_ssh_alias(self)
        github = PrivateGithub(
            self.squashed_sha, {f"{OURS}/pulls": fails(PULL_INTO_SQUASHED)}
        )

        for user in ("git@", ""):
            address = f"{user}github-work:{OURS}.git"
            with self.subTest(address=address), patch.dict(ADDRESSES, origin=address):
                _, said = self._cleanup(github)

                self.assertIn("open-pr #9 goes into it", said)
                left = git(self.origin, "branch", "--list", "squashed")
                self.assertEqual(left.strip(), "squashed", said)

    def test_a_gist_is_no_repository_to_ask_about(self) -> None:
        gist = "https://gist.github.com/me/0a1b2c.git"
        self.assertEqual(gc_forge.github_slugs({"origin": gist}), [])

    def test_every_question_without_an_answer_leaves_the_facts_unanswered(
        self,
    ) -> None:
        for (reason, answer), (name, path) in product(NO_ANSWERS.items(), QUESTIONS):
            github = PrivateGithub(self.squashed_sha, {f"{name}/{path}": fails(answer)})
            with (
                self.subTest(reason=reason, name=name, path=path),
                patch.object(gc_forge, "HttpClient", return_value=github),
            ):
                facts = gc_forge.fetch_forge_facts(ADDRESSES)
                self.assertTrue(facts.unanswered)
                self.assertEqual(facts.merged_heads, {})


if __name__ == "__main__":
    unittest.main()
