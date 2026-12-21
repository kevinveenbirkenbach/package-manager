from __future__ import annotations

import http.client
import unittest
from unittest import mock

from pkgmgr.core.credentials.github_readonly.direct_probe import request
from tests.unit.pkgmgr.core.credentials.github_readonly.github_readonly_fixture import (
    AGENT,
    ARTIFACTS,
    JOBS,
    OWNER,
    REPO,
    RUNS,
    GithubReadonlyCase,
)

INJECTED = "X-Injected: 1"
BROKEN = f"{AGENT}\r\n{INJECTED}"


class TestUnexpectedAnswers(GithubReadonlyCase):
    def setUp(self) -> None:
        super().setUp()
        self.store_token(AGENT, OWNER)

    def assert_fails_cleanly(self, *needles: str) -> None:
        done = self.run_cli("check", "--repos", REPO)
        self.assertEqual(done.returncode, 1, done.stdout + done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        fails = self.fails(done)
        self.assertTrue(
            any(all(needle in line for needle in needles) for line in fails),
            done.stdout,
        )
        self.assert_no_secret(done, AGENT)

    def test_malformed_listings_fail_instead_of_crashing(self):
        api = self.state["api"][OWNER]
        cases = (
            (RUNS, {"workflow_runs": [{"name": "no id"}]}, "workflow runs"),
            (RUNS, {"workflow_runs": None}, "workflow runs"),
            (JOBS, {"jobs": [{"status": "completed"}]}, "workflow runs"),
            (JOBS, {"jobs": "none"}, "workflow runs"),
            (ARTIFACTS, {"artifacts": [{"expired": False}]}, "artifacts"),
            (ARTIFACTS, {"artifacts": None}, "artifacts"),
        )
        for route, body, needle in cases:
            with self.subTest(route=route, body=body):
                healthy = self.healthy_api()
                api.clear()
                api.update(healthy)
                api[route] = {"status": 200, "body": body}
                self.assert_fails_cleanly(f"list {REPO} {needle}:", "HTTP 200 without")

    def test_a_rate_limit_without_resources_fails_instead_of_crashing(self):
        for body in ({"resources": None}, {"resources": {"core": None}}):
            with self.subTest(body=body):
                self.state["api"][OWNER]["GET /rate_limit"]["body"] = body
                self.assert_fails_cleanly("read-only login authenticates")


class TestMalformedToken(GithubReadonlyCase):
    def test_a_stored_token_with_a_line_break_is_refused_and_never_printed(self):
        self.store_token(AGENT, OWNER)
        hosts = self.owner_dir / "hosts.yml"
        escaped = BROKEN.replace("\r", "\\r").replace("\n", "\\n")
        hosts.write_text(
            f'github.com:\n    oauth_token: "{escaped}"\n', encoding="utf-8"
        )
        done = self.run_cli("check", "--owner", OWNER)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertNotIn("Traceback", done.stderr)
        self.assertTrue(
            any("no well-formed token stored" in line for line in self.fails(done)),
            done.stdout,
        )
        self.assert_no_secret(done, AGENT, INJECTED)

    def test_a_direct_request_never_sends_or_raises_a_malformed_token(self):
        with mock.patch.object(
            http.client.HTTPSConnection, "connect", side_effect=AssertionError
        ) as connect:
            answer = request(BROKEN, "GET", "/rate_limit")
        connect.assert_not_called()
        self.assertEqual(answer.status, 0)
        self.assertNotIn(AGENT, answer.describe())


if __name__ == "__main__":
    unittest.main()
