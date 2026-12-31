from __future__ import annotations

import json
import os
import unittest

from pkgmgr.core.remote_provisioning.http.client import HttpResponse
from pkgmgr.core.remote_provisioning.http.errors import HttpError
from tests.integration.branch.on_github._case import GithubCase
from tests.integration.release._case import TAG, ReleaseCase, git
from tests.unit.pkgmgr.actions.repository.test_closed_on_github import (
    ONE,
    RulesOfGithub,
    closing,
    on_github,
)

RULE = "commits-must-have-verified-signatures"


class RefusedMergeTests(ReleaseCase):
    def _close(self) -> tuple[int, str]:
        return self.pkgmgr("branch", "close", "feat", "--force")

    def _branches(self, place: str) -> str:
        return git(place, "for-each-ref", "refs/heads")

    def test_the_merge_that_the_servers_refuse_can_be_taken_back(self) -> None:
        servers = (self.canonical, self.mirror)
        hooks = [self.refuse("refs/heads/main", server) for server in servers]
        for hook in hooks:
            refuses = hook.read_text(encoding="utf-8").strip()
            hook.write_text(f"{refuses} || {{ echo {RULE}; exit 1; }}\n")
        before = [self._branches(place) for place in (self.repo, *servers)]
        for tries in (1, 2):
            with self.subTest(tries=tries):
                for _try in range(tries):
                    code, out = self._close()

                    self.assertEqual(code, 1, out)
                    self.assertIn(RULE, out)
                    self.assertIn("nothing was deleted", out)

                self.assertEqual(self.run_printed(out), 0, out)
                after = [self._branches(place) for place in (self.repo, *servers)]
                self.assertEqual((after, self.branch()), (before, "main"))

        for hook in hooks:
            hook.unlink()
        code, out = self._close()

        left = self._tip(self.canonical, "refs/heads/feat")
        self.assertEqual((code, left), (0, ""), out)

    def test_a_merge_that_one_server_has_is_not_taken_back(self) -> None:
        for refuses, takes in (
            (self.mirror, self.canonical),
            (self.canonical, self.mirror),
        ):
            name = os.path.basename(refuses)
            with self.subTest(refuses=name):
                git(self.repo, "switch", "-q", "feat")
                self._commit(f"beside-{name}", None, "-S")
                hook = self.refuse("refs/heads/main", refuses)

                code, out = self._close()

                merged = git(self.repo, "rev-parse", "refs/heads/main")
                self.assertEqual((code, self._tip(takes)), (1, merged), out)
                self.assertIn("nothing was deleted", out)
                self.assertNotIn("reset", out)
                hook.unlink()
                git(self.repo, "push", "-q", "origin", "main")


class PullsOfGithub(RulesOfGithub):
    """
    Attributes:
        pulls: what it answers for the open pull requests that go into `feat`.
    """

    def __init__(self, pulls: object) -> None:
        super().__init__([], {})
        self.pulls = pulls

    def request_json(
        self, method: str, url: str, headers: dict[str, str], *_: object
    ) -> HttpResponse:
        if not url.endswith("me/canonical/pulls?state=open&base=feat&per_page=100"):
            return super().request_json(method, url, headers)
        if isinstance(self.pulls, Exception):
            raise self.pulls
        text = self.pulls if isinstance(self.pulls, str) else json.dumps(self.pulls)
        return HttpResponse(status=200, text=text)


class ClosingOnGithubTests(GithubCase):
    def _everything(self) -> tuple[object, ...]:
        refs = [git(place, "for-each-ref") for place in (self.repo, self.canonical)]
        return (self.branch(), self.left_behind(), *refs)

    def test_a_branch_is_closed_only_when_github_takes_the_merge(self) -> None:
        before = self._everything()
        rules = closing(ONE)
        for reason, github, token in (
            ("closed", RulesOfGithub(rules, {ONE: "never"}), "token"),
            ("no network", RulesOfGithub(HttpError(0, "no network"), {}), "token"),
            ("broken", RulesOfGithub(HttpError(502, "Bad Gateway"), {}), "token"),
            ("a page of a proxy", RulesOfGithub("<html>", {}), "token"),
            ("no word about the user", RulesOfGithub(rules, {}), "token"),
            ("no token", RulesOfGithub(rules, {ONE: "always"}), None),
        ):
            with self.subTest(reason=reason), on_github(github, token):
                code, out = self.pkgmgr("branch", "close", "feat", "--force")

                self.assertEqual((code, self._everything()), (1, before), out)
                self.assertIn("pull request", out)
                self.assertIn("branch cleanup", out)

        github = RulesOfGithub(rules, {ONE: "always"})
        with on_github(github, "token"):
            code, out = self.pkgmgr("branch", "close", "feat", "--force")

        self.assertEqual((code, self._tip(self.canonical, "refs/heads/feat")), (0, ""))
        self.assertIn("me/canonical/rules/branches/main?per_page=100", github.asked)

    def _closing_beside(self, pulls: object) -> tuple[int, str]:
        """
        Args:
            pulls: what GitHub answers for the open pull requests of the branch.

        Returns:
            What closing the branch returns and prints when the user says no.
        """
        with on_github(PullsOfGithub(pulls), "token"):
            return self.pkgmgr("branch", "close", "feat", typed="n\n")

    def test_closing_names_the_pull_requests_that_go_into_the_branch(self) -> None:
        before = self._everything()
        for pulls, said in (
            ([{"number": 5}, {"number": 9}], "me/canonical#5, me/canonical#9"),
            (HttpError(502, "Bad Gateway"), "does not tell whether open pull requests"),
            ("<html>", "does not tell whether open pull requests"),
        ):
            with self.subTest(pulls=str(pulls)):
                code, out = self._closing_beside(pulls)

                self.assertEqual((code, self._everything()), (1, before), out)
                named, question, _ = out.partition("Merge branch 'feat' into 'main'")
                self.assertTrue(question, out)
                self.assertIn(said, named)

        _, out = self._closing_beside([])
        self.assertNotIn("pull request", out)

    def test_dropping_names_them_too_while_the_branch_is_on_the_server(self) -> None:
        for on_server in (True, False):
            if not on_server:
                git(self.repo, "switch", "-q", "main")
                git(self.repo, "merge", "-q", "--ff-only", "feat")
                git(self.repo, "push", "-q", "origin", "main", ":feat")
            before = self._everything()
            github = PullsOfGithub([{"number": 5}])
            with self.subTest(on_server=on_server), on_github(github, "token"):
                code, out = self.pkgmgr("branch", "drop", "feat", typed="n\n")

                self.assertEqual((code, self._everything()), (1, before), out)
                named, question, _ = out.partition("Delete branch 'feat'")
                self.assertTrue(question, out)
                self.assertIs("me/canonical#5" in named, on_server)

    def test_a_silent_github_keeps_the_branch_of_a_release(self) -> None:
        with on_github(RulesOfGithub(HttpError(502, "Bad Gateway"), {}), "token"):
            code, out = self.pkgmgr(*self.release, "--close")

        self.assertEqual(code, 1, out)
        self.assertIn("The release is done", out)
        self.assertIn("pkgmgr branch close feat", out)
        self.assertNotEqual(self._tip(self.canonical, TAG), "")
        self.assertNotEqual(self._tip(self.canonical, "refs/heads/feat"), "")
        self.assertEqual(self._tip(self.canonical), self.init)


if __name__ == "__main__":
    unittest.main()
