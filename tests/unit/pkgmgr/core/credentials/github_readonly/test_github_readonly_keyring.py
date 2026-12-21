from __future__ import annotations

import unittest

from pkgmgr.core.credentials.github_readonly.direct_probe import API
from pkgmgr.core.credentials.github_readonly.gh import NO_KEYRING
from pkgmgr.core.credentials.github_readonly.readonly_proof import RATE_LIMIT
from tests.unit.pkgmgr.core.credentials.github_readonly.github_readonly_fixture import (
    AGENT,
    CLASSIC,
    OPERATOR,
    OWNER,
    GithubReadonlyCase,
    rate_limit,
    sha256,
)

RATE_LIMIT_URL = API + RATE_LIMIT
LIVE_BUS = {
    "DBUS_SESSION_BUS_ADDRESS": "unix:path=/run/user/1000/bus",
    "DBUS_SESSION_BUS_PID": "4242",
}
OTHER = "ghp_" + "D" * 36


class TestKeyring(GithubReadonlyCase):
    def keyring_holds_the_operators_write_token(self) -> None:
        self.state["keyring_token"] = OPERATOR
        scopes = {"x-oauth-scopes": "gist, repo, workflow"}
        self.state["keyring_api"] = {"GET /rate_limit": rate_limit(scopes)}

    def setup_owner(self, token: str):
        return self.run_cli("setup", "--owner", OWNER, stdin=token, env=LIVE_BUS)

    def setup_refused(self, token: str, needle: str) -> None:
        done = self.setup_owner(token)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn(needle, done.stdout)
        self.assertFalse(self.store.exists())
        self.assert_no_secret(done, token, OPERATOR)

    def check_lines(self, env: dict) -> tuple[int, list[str]]:
        done = self.run_cli("check", env=env)
        self.assert_no_secret(done, CLASSIC, OPERATOR)
        return done.returncode, done.stdout.splitlines()

    def test_a_no_scope_pat_beside_a_keyring_write_token_is_stored_and_check_fails(
        self,
    ):
        self.keyring_holds_the_operators_write_token()
        self.set_scopes("")
        done = self.setup_owner(CLASSIC)
        self.assertEqual(done.returncode, 0, done.stdout)
        hosts = (self.owner_dir / "hosts.yml").read_text(encoding="utf-8")
        self.assertIn(CLASSIC, hosts)
        self.assert_no_secret(done, CLASSIC, OPERATOR)
        ours = [c for c in self.gh_calls() if c["config"] != str(self.operator_dir)]
        self.assertTrue(ours)
        self.assertEqual(
            {(c["keyring_blocked"], c["dbus_pid"]) for c in ours}, {(True, False)}
        )
        [request] = self.http_requests()
        self.assertEqual((request["url"], request["method"]), (RATE_LIMIT_URL, "GET"))
        self.assertEqual(request["authorization_sha256"], sha256(f"token {CLASSIC}"))
        self.assertGreater(request["timeout"], 0)
        code, lines = self.check_lines(LIVE_BUS)
        self.assertEqual(code, 1, lines)
        shadowed = [line for line in lines if "keyring entry likely shadows" in line]
        self.assertEqual(len(shadowed), 1, lines)
        self.assertTrue(shadowed[0].startswith("FAIL"))
        self.assertIn(sha256(OPERATOR)[:12], shadowed[0])
        self.assertIn(sha256(CLASSIC)[:12], shadowed[0])
        self.assertIn(f"DBUS_SESSION_BUS_ADDRESS={NO_KEYRING}", shadowed[0])
        self.assertNotIn("settings", shadowed[0])
        code, lines = self.check_lines({"DBUS_SESSION_BUS_ADDRESS": NO_KEYRING})
        self.assertEqual(code, 0, lines)

    def test_a_write_scope_seen_by_the_direct_request_is_refused(self):
        self.set_scopes("read:org")
        self.state["https"]["GET /rate_limit"]["headers"] = {"x-oauth-scopes": "repo"}
        self.setup_refused(CLASSIC, "write-capable repo")
        logins = [c for c in self.gh_calls() if c["args"][:2] == ["auth", "login"]]
        self.assertEqual(logins, [])

    def test_a_direct_request_without_success_is_refused(self):
        self.state["https"]["GET /rate_limit"] = {"status": 401}
        self.setup_refused(AGENT, f"direct GET {RATE_LIMIT_URL}: HTTP 401")

    def test_a_redirect_of_the_direct_request_is_not_followed(self):
        location = {"Location": "https://elsewhere.example/rate_limit"}
        self.state["https"]["GET /rate_limit"] = {"status": 302, "headers": location}
        self.setup_refused(AGENT, f"direct GET {RATE_LIMIT_URL}: HTTP 302")
        self.assertEqual(len(self.http_requests()), 1)

    def test_gh_answering_with_another_token_after_the_store_is_refused(self):
        self.state["shadow"] = {OWNER: OTHER}
        done = self.setup_owner(AGENT)
        self.assertEqual(done.returncode, 1, done.stdout)
        needle = (
            f"FAIL gh answers with another token for {self.owner_dir} "
            "(a keyring entry likely shadows it)"
        )
        self.assertIn(needle, done.stdout)
        self.assert_no_secret(done, AGENT, OTHER, OPERATOR)


if __name__ == "__main__":
    unittest.main()
