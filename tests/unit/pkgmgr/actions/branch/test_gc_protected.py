from __future__ import annotations

import json
import unittest
from typing import Any
from unittest.mock import patch

from pkgmgr.actions.branch import gc_forge
from pkgmgr.core.remote_provisioning.http.client import HttpResponse
from pkgmgr.core.remote_provisioning.http.errors import HttpError

EVERY, MAIN = 7, 8


def _node(
    name: str, *rulesets: int | None, classic: str = "", more: bool = False
) -> dict[str, Any]:
    include = {EVERY: ["~ALL"], MAIN: ["~DEFAULT_BRANCH", "refs/heads/release/**"]}
    return {
        "name": name,
        "branchProtectionRule": {"id": "x"} if classic == "admin" else None,
        "refUpdateRule": {"pattern": name} if classic == "reader" else None,
        "rules": {
            "pageInfo": {"hasNextPage": more},
            "nodes": [
                {
                    "repositoryRuleset": number
                    and {
                        "databaseId": number,
                        "conditions": {"refName": {"include": include[number]}},
                    }
                }
                for number in rulesets
            ],
        },
    }


NODES = [
    _node("main", EVERY, MAIN),
    _node("release/v1", EVERY, MAIN),
    _node("old-rule", EVERY, classic="admin"),
    _node("old-rule-for-readers", EVERY, classic="reader"),
    _node("refused", EVERY),
    _node("hidden-rule", EVERY, None),
    _node("more-rules", EVERY, more=True),
    _node("merged", EVERY, EVERY),
    _node("free"),
]
PROTECTED = {node["name"] for node in NODES} - {"free"}


class FakeGithub:
    """
    Attributes:
        bypass: what each ruleset answers about the user of the token.
        page: how many branches one answer about the rules holds.
        protected: the branches it lists as protected.
    """

    page = 100
    protected = frozenset(PROTECTED)

    def __init__(self, bypass: dict[int, str]) -> None:
        self.bypass = bypass

    def _rules(self, after: str | None) -> dict[str, Any]:
        start = 0 if after is None else int(after)
        end = start + self.page
        info = {"hasNextPage": end < len(NODES), "endCursor": str(end)}
        nodes = NODES[start:end]
        errors = [
            {"path": ["repository", "refs", "nodes", index, "branchProtectionRule"]}
            for index, node in enumerate(nodes)
            if node["name"] == "refused"
        ]
        refs = {"pageInfo": info, "nodes": nodes}
        return {"data": {"repository": {"refs": refs}}, "errors": errors}

    def request_json(
        self,
        _method: str,
        url: str,
        headers: dict[str, str],
        payload: dict[str, Any] | None = None,
    ) -> HttpResponse:
        self.assert_token(headers)
        if payload:
            answer: Any = self._rules(payload["variables"]["after"])
        elif "/rulesets/" in url:
            number = int(url.rpartition("/")[2])
            answer = {"current_user_can_bypass": self.bypass[number]}
        elif "/branches?" in url:
            answer = [{"name": name} for name in sorted(self.protected)]
        else:
            answer = []
        return HttpResponse(status=200, text=json.dumps(answer))

    @staticmethod
    def assert_token(headers: dict[str, str]) -> None:
        if headers["Authorization"] != "Bearer token":
            raise AssertionError("a request without the token")


class RefusesRules(FakeGithub):
    def _rules(self, _after: str | None) -> dict[str, Any]:
        raise HttpError(status=403, message="no access")


class HidesRules(FakeGithub):
    def _rules(self, _after: str | None) -> dict[str, Any]:
        return {"data": None, "errors": [{"message": "no access"}]}


class TestProtectedBranches(unittest.TestCase):
    def _protected(self, github: FakeGithub) -> set[str]:
        with patch.object(gc_forge, "HttpClient", return_value=github):
            facts = gc_forge.facts_with_token([("owner", "repo")], "token")
        self.assertIsNone(facts.unavailable)
        return facts.protected

    def test_a_rule_for_all_that_leaves_the_user_out_protects_no_branch(self) -> None:
        for mode in ("always", "exempt"):
            for page in (100, 2):
                github = FakeGithub({EVERY: mode, MAIN: mode})
                github.page = page
                with self.subTest(mode=mode, page=page):
                    self.assertEqual(self._protected(github), PROTECTED - {"merged"})

    def test_the_rule_is_read_for_a_single_branch_too(self) -> None:
        github = FakeGithub({EVERY: "exempt", MAIN: "exempt"})
        github.protected = frozenset({"merged"})
        self.assertEqual(self._protected(github), set())

    def test_a_rule_for_all_that_holds_for_the_user_protects_each_branch(self) -> None:
        for mode in ("never", "pull_requests_only"):
            with self.subTest(mode=mode):
                github = FakeGithub({EVERY: mode, MAIN: mode})
                self.assertEqual(self._protected(github), PROTECTED)

    def test_every_branch_stays_protected_when_github_does_not_tell(self) -> None:
        for github in (RefusesRules, HidesRules):
            with self.subTest(github.__name__):
                self.assertEqual(self._protected(github({EVERY: "exempt"})), PROTECTED)


if __name__ == "__main__":
    unittest.main()
