from __future__ import annotations

import io
import json
import re
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock, patch

from pkgmgr.actions.repository.guards import github_rules
from pkgmgr.actions.repository.guards.github_rules import refuse_closed_on_github
from pkgmgr.core.credentials.providers.env import EnvTokenProvider
from pkgmgr.core.credentials.providers.gh import GhTokenProvider
from pkgmgr.core.credentials.types import NoCredentialsError
from pkgmgr.core.remote_provisioning.github_rules import GITHUB_API
from pkgmgr.core.remote_provisioning.http.client import HttpResponse
from pkgmgr.core.remote_provisioning.http.errors import HttpError
from tests.support.git_sandbox import git
from tests.unit.pkgmgr.actions.branch.test_gc_protected import FakeGithub
from tests.unit.pkgmgr.core.git.ssh_alias import with_ssh_alias

ONE, TWO = 7, 8
GITHUB = "git@github.com:me/tool.git"
STEER = "\x1b[2J"


def closing(*numbers: object) -> list[dict[str, Any]]:
    """
    Args:
        numbers: the rulesets that want a pull request.

    Returns:
        The rules of a branch as GitHub names them, with one more that says nothing
        about pull requests.
    """
    rules = [{"type": "pull_request", "ruleset_id": number} for number in numbers]
    return [{"type": "deletion", "ruleset_id": 9}, *rules]


class RulesOfGithub(FakeGithub):
    """
    Attributes:
        rules: what it answers for the rules of a branch.
        bypass: what each ruleset answers about the user of the token.
        private: whether it hides the repository from a request without a token.
        user: what it answers for the login of the user of the token.
        asked: the path of each request about a repository.
        sent: the authorization of each of them, empty without one.
    """

    def __init__(
        self,
        rules: object,
        bypass: dict[int, Any],
        private: bool = False,
        user: object = None,
    ) -> None:
        super().__init__(bypass)
        self.rules = rules
        self.private = private
        self.user = user
        self.asked: list[str] = []
        self.sent: list[str] = []

    def request_json(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any] | None = None,
    ) -> HttpResponse:
        if url == f"{GITHUB_API}/user":
            self.assert_token(headers)
            return HttpResponse(status=200, text=json.dumps({"login": self.user}))
        self.asked.append(url.removeprefix(f"{GITHUB_API}/repos/"))
        self.sent.append(headers.get("Authorization", ""))
        if "/rules/branches/" not in url:
            return super().request_json(method, url, headers, payload)
        if self.private and "Authorization" not in headers:
            raise HttpError(status=404, message=f"Not Found {STEER}")
        if isinstance(self.rules, Exception):
            raise self.rules
        text = self.rules if isinstance(self.rules, str) else json.dumps(self.rules)
        return HttpResponse(status=200, text=text)


class PagesOfGithub(RulesOfGithub):
    """
    Attributes:
        pages: the rules on each page. A page after the last one holds the same.
    """

    def __init__(self, pages: list[list[object]], bypass: dict[int, Any]) -> None:
        super().__init__(pages[0], bypass)
        self.pages = pages

    def request_json(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any] | None = None,
    ) -> HttpResponse:
        if "/rules/branches/" in url:
            asked = re.search(r"&page=(\d+)", url)
            number = int(asked[1]) if asked else 1
            self.rules = self.pages[min(number, len(self.pages)) - 1]
        return super().request_json(method, url, headers, payload)


def on_github(github: RulesOfGithub, token: str | None):
    """
    Args:
        github: what answers in place of GitHub.
        token: the token that pkgmgr finds, None for none.

    Returns:
        A patch that replaces both for the guard.
    """
    found = {"return_value": SimpleNamespace(token=token)}
    if token is None:
        found = {"side_effect": NoCredentialsError("none")}
    resolver = SimpleNamespace(get_token=Mock(**found))
    return patch.multiple(
        github_rules, HttpClient=lambda **_: github, TokenResolver=lambda: resolver
    )


class ClosedOnGithubTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.repo = folder.name
        git(self.repo, "init", "-q")
        git(self.repo, "remote", "add", "origin", GITHUB)

    def _guard(self, branch: str, certain: bool = False) -> tuple[str, str]:
        """
        Args:
            branch: the branch that is asked about.
            certain: as refuse_closed_on_github takes it.

        Returns:
            The reason of the refusal, empty without one, and what was printed.
        """
        said = io.StringIO()
        with redirect_stdout(said), redirect_stderr(said):
            try:
                way = "Go another way."
                refuse_closed_on_github(branch, "origin", way, self.repo, certain)
            except RuntimeError as exc:
                return str(exc), said.getvalue()
        return "", said.getvalue()

    def test_only_a_rule_that_holds_for_the_user_closes_the_branch(self) -> None:
        for rulesets, bypass, refused in (
            ((ONE,), {ONE: "never"}, True),
            ((ONE,), {ONE: "pull_requests_only"}, True),
            ((ONE, TWO), {ONE: "always", TWO: "never"}, True),
            ((ONE, None), {ONE: "never"}, True),
            ((ONE,), {ONE: "always"}, False),
            ((ONE, TWO), {ONE: "always", TWO: "exempt"}, False),
            ((), {}, False),
        ):
            with self.subTest(rulesets=rulesets, bypass=bypass):
                with on_github(RulesOfGithub(closing(*rulesets), bypass), "token"):
                    reason, said = self._guard("main")

                self.assertEqual((bool(reason), said), (refused, ""))
                if refused:
                    self.assertIn("only through a pull request", reason)
                    self.assertIn("Go another way.", reason)

    def test_an_unknown_right_is_named_in_one_line(self) -> None:
        rules = closing(ONE)
        for reason, github, token in (
            ("no token", RulesOfGithub(rules, {ONE: "never"}), None),
            ("another word", RulesOfGithub(rules, {ONE: f"often{STEER}"}), "token"),
            ("no word", RulesOfGithub(rules, {ONE: ["never"]}), "token"),
            ("no number", RulesOfGithub(closing(f"7/{STEER}"), {}), "token"),
            ("no answer", RulesOfGithub(rules, {}), "token"),
            ("hidden", RulesOfGithub(rules, {ONE: "never"}, private=True), None),
        ):
            with self.subTest(reason=reason), on_github(github, token):
                refusal, said = self._guard("main")

                self.assertEqual((refusal, said.count("\n")), ("", 1))
                self.assertIn("GitHub may refuse the push", said)
                self.assertNotIn(STEER, said)

    def test_no_answer_and_an_odd_one_change_nothing(self) -> None:
        for answer in (
            HttpError(status=0, message="no network"),
            HttpError(status=500, message=STEER),
            "no json",
            "",
            "null",
            {"message": STEER},
            ["pull_request", 7, None],
            "[" * 200_000,
        ):
            github = RulesOfGithub(answer, {ONE: "never"})
            with self.subTest(answer=str(answer)[:40]), on_github(github, "token"):
                self.assertEqual(self._guard("main"), ("", ""))

    def test_a_command_that_has_to_be_certain_needs_a_clear_answer(self) -> None:
        rules = closing(ONE)
        for reason, github, token, refused in (
            ("no rule", RulesOfGithub([], {}), None, False),
            ("may bypass", RulesOfGithub(rules, {ONE: "always"}), "token", False),
            ("may not", RulesOfGithub(rules, {ONE: "never"}), "token", True),
            ("no token", RulesOfGithub(rules, {ONE: "always"}), None, True),
            ("hidden", RulesOfGithub([], {}, private=True), None, True),
            ("no word", RulesOfGithub(rules, {}), "token", True),
            ("no network", RulesOfGithub(HttpError(0, STEER), {}), "token", True),
            ("broken", RulesOfGithub(HttpError(502, STEER), {}), "token", True),
            ("a page", RulesOfGithub("<html>", {}), "token", True),
        ):
            with self.subTest(reason=reason), on_github(github, token):
                refusal, said = self._guard("main", certain=True)

                self.assertEqual((bool(refusal), said), (refused, ""))
                self.assertNotIn(STEER, refusal)
                if refused:
                    self.assertIn("me/tool", refusal)
                    self.assertIn("Go another way.", refusal)

    def test_the_token_goes_out_only_when_the_answer_needs_it(self) -> None:
        for rules, private, requests in (
            ([], False, 1),
            ([], True, 2),
            (closing(ONE), False, 2),
            (closing(ONE), True, 3),
        ):
            with self.subTest(rules=rules, private=private):
                github = RulesOfGithub(rules, {ONE: "never"}, private)
                with on_github(github, "token"):
                    reason, _ = self._guard("main")

                self.assertEqual(
                    (len(github.asked), bool(reason)), (requests, bool(rules))
                )

    def test_the_token_of_the_owner_goes_before_the_common_one(self) -> None:
        github = RulesOfGithub(closing(ONE), {ONE: "always"})
        tokens = {
            "PKGMGR_GITHUB_TOKEN_GITHUB_COM_ME": "token",
            "PKGMGR_GITHUB_TOKEN": "of-all",
        }
        with (
            patch.object(github_rules, "HttpClient", return_value=github),
            patch.dict("os.environ", tokens),
        ):
            self.assertEqual(self._guard("main"), ("", ""))

        self.assertEqual(github.sent, ["", "Bearer token"])

    def test_a_missing_keyring_adds_no_line(self) -> None:
        github = RulesOfGithub(closing(ONE), {ONE: "never"})
        with (
            patch.object(github_rules, "HttpClient", return_value=github),
            patch.object(EnvTokenProvider, "get", return_value=None),
            patch.object(GhTokenProvider, "get", return_value=None),
            patch.dict("sys.modules", {"keyring": None}),
        ):
            refusal, said = self._guard("main")

        self.assertEqual((refusal, said.count("\n")), ("", 1), said)

    def test_each_repository_that_the_push_reaches_is_asked(self) -> None:
        for url in (
            "https://user:s3cret@github.com/you/second.git",
            "ssh://git@git.example.org/you/third.git",
            "https://github.com/you/../fourth.git",
            "ssh://git@ssh.github.com:443/you/fifth.git",
            "https://gist.github.com/you/0a1b2c.git",
            GITHUB,
        ):
            git(self.repo, "remote", "set-url", "--add", "--push", "origin", url)
        github = RulesOfGithub([], {})

        with on_github(github, "token"):
            self._guard("feature/a?b#c")

        rules = "rules/branches/feature%2Fa%3Fb%23c?per_page=100"
        asked = [f"{name}/{rules}" for name in ("you/second", "you/fifth", "me/tool")]
        self.assertEqual(github.asked, asked)

    def test_a_repository_behind_an_ssh_alias_is_asked_too(self) -> None:
        with_ssh_alias(self)
        for url in (
            "git@github-work:me/tool.git",
            "ssh://git@GitHub-Work/you/second.git",
            "github-work:you/third.git",
            "https://github-work/you/web.git",
            "git@git.example.org:you/fourth.git",
        ):
            git(self.repo, "remote", "set-url", "--add", "--push", "origin", url)
        github = RulesOfGithub([], {})

        with on_github(github, "token"):
            self._guard("main")

        rules = "rules/branches/main?per_page=100"
        names = ("me/tool", "you/second", "you/third")
        asked = [f"{name}/{rules}" for name in names]
        self.assertEqual(github.asked, asked)

    def test_a_rule_on_a_later_page_closes_the_branch_too(self) -> None:
        full: list[object] = [{"type": "deletion", "ruleset_id": TWO}] * 100
        first = "me/tool/rules/branches/main?per_page=100"
        for last, refused in ((closing(ONE), True), ([], False)):
            github = PagesOfGithub([full, full, last], {ONE: "never"})
            with self.subTest(last=last), on_github(github, "token"):
                refusal, said = self._guard("main")

                self.assertEqual((bool(refusal), said), (refused, ""))
                asked = [path for path in github.asked if "/rules/" in path]
                pages = [first, f"{first}&page=2", f"{first}&page=3"]
                self.assertEqual(asked, pages)

    def test_pages_without_an_end_are_no_answer(self) -> None:
        full: list[object] = [{"type": "deletion", "ruleset_id": TWO}] * 100
        github = PagesOfGithub([full], {})

        with on_github(github, "token"):
            refusal, said = self._guard("main", certain=True)

        self.assertIn("does not tell whether main of me/tool", refusal)
        self.assertEqual(said, "")


if __name__ == "__main__":
    unittest.main()
