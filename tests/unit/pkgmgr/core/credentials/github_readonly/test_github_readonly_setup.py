from __future__ import annotations

import unittest

from tests.unit.pkgmgr.core.credentials.github_readonly.github_readonly_fixture import (
    AGENT,
    CLASSIC,
    OPERATOR,
    OWNER,
    USER_REPOS,
    GithubReadonlyCase,
    probe_routes,
    rate_limit,
)

UNSUPPORTED = ("ghs_" + "S" * 36, "ghu_" + "U" * 36, "gho_" + "O" * 36)

ACME = "acme"
ACME_REPO = f"{ACME}/site"


class TestSetup(GithubReadonlyCase):
    def setup_owner(self, token: str, owner: str, env: dict | None = None):
        return self.run_cli("setup", "--owner", owner, stdin=token + "\n", env=env)

    def test_setup_stores_the_token_per_owner_with_tight_modes(self):
        done = self.setup_owner(AGENT, OWNER, env={"GH_TOKEN": OPERATOR})
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        for directory in (self.store, self.owner_dir):
            self.assertEqual(directory.stat().st_mode & 0o777, 0o700, directory)
        for path in self.owner_dir.iterdir():
            self.assertEqual(path.stat().st_mode & 0o777, 0o600, path)
        hosts = (self.owner_dir / "hosts.yml").read_text(encoding="utf-8")
        self.assertIn(AGENT, hosts)
        self.assertEqual(sorted(p.name for p in self.store.iterdir()), [OWNER])
        self.assertIn(f"check --owner {OWNER}", done.stdout)
        self.assertNotIn("settings", done.stdout)
        calls = self.gh_calls()
        self.assertEqual([call["overrides"] for call in calls], [[]] * len(calls))
        self.assert_no_secret(done, AGENT, OPERATOR)

    def test_setup_lower_cases_the_owner_and_refuses_an_invalid_one(self):
        for owner in ("-octo", "octo-", "oc_to", "a" * 40, ""):
            with self.subTest(owner=owner):
                done = self.setup_owner(AGENT, owner)
                self.assertEqual(done.returncode, 2, done.stderr)
                self.assertFalse(self.store.exists())
        done = self.setup_owner(AGENT, "OcTo")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertTrue((self.owner_dir / "hosts.yml").is_file())

    def test_setup_refuses_the_operators_own_token_before_any_request(self):
        self.write_hosts(self.operator_dir, CLASSIC)
        done = self.setup_owner(CLASSIC, OWNER)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("operator's own token", done.stdout)
        self.assertFalse(self.store.exists())
        self.assertEqual(self.http_requests(), [])
        self.assert_no_secret(done, CLASSIC)

    def test_setup_refuses_an_empty_or_unknown_token(self):
        for stdin in ("", "not-a-token", f"{AGENT} {AGENT}"):
            with self.subTest(length=len(stdin)):
                done = self.setup_owner(stdin, OWNER)
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertFalse(self.store.exists())
                self.assertEqual(self.http_requests(), [])

    def test_setup_refuses_an_installation_user_or_oauth_token_unprobed(self):
        self.set_scopes("read:org")
        for token in UNSUPPORTED:
            with self.subTest(prefix=token[:4]):
                done = self.setup_owner(token, OWNER)
                self.assertEqual(done.returncode, 1, done.stdout)
                self.assertIn(f"unsupported token type ({token[:4]})", done.stdout)
                self.assertFalse(self.store.exists())
                self.assertEqual(self.http_requests(), [])
                self.assert_no_secret(done, token)

    def test_setup_takes_no_token_argument(self):
        done = self.run_cli("setup", "--owner", OWNER, AGENT)
        self.assertEqual(done.returncode, 2)
        self.assertFalse(self.store.exists())
        self.assert_no_secret(done, AGENT)

    def test_setup_reports_a_failed_login(self):
        self.state["login_fails"] = True
        done = self.setup_owner(AGENT, OWNER)
        self.assertEqual(done.returncode, 1)
        self.assertIn("FAIL gh auth login exit 1", done.stdout)
        self.assertFalse(self.owner_dir.exists())

    def test_setup_refuses_a_classic_token_with_a_write_scope_and_leaves_no_trace(
        self,
    ):
        self.set_scopes("repo, read:org")
        done = self.setup_owner(CLASSIC, OWNER)
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn("write-capable repo", done.stdout)
        self.assertEqual(sorted(path.name for path in self.config.iterdir()), ["gh"])
        self.assert_no_secret(done, CLASSIC)

    def test_setup_stores_a_classic_token_with_read_scopes_only(self):
        self.set_scopes("read:org")
        done = self.setup_owner(CLASSIC, OWNER)
        self.assertEqual(done.returncode, 0, done.stdout)
        hosts = (self.owner_dir / "hosts.yml").read_text(encoding="utf-8")
        self.assertIn(CLASSIC, hosts)
        self.assertEqual(sorted(p.name for p in self.store.iterdir()), [OWNER])

    def test_two_owners_get_two_dirs(self):
        other = "github_pat_" + "E" * 40
        self.assertEqual(self.setup_owner(AGENT, OWNER).returncode, 0)
        https = self.state["https"]
        https[USER_REPOS]["body"].append({"full_name": ACME_REPO})
        https.update(probe_routes(ACME_REPO))
        self.state["api"][ACME] = {"GET /rate_limit": rate_limit({})}
        self.assertEqual(self.setup_owner(other, ACME).returncode, 0)
        self.assertEqual(sorted(p.name for p in self.store.iterdir()), [ACME, OWNER])
        acme = (self.store / ACME / "hosts.yml").read_text(encoding="utf-8")
        octo = (self.owner_dir / "hosts.yml").read_text(encoding="utf-8")
        self.assertIn(other, acme)
        self.assertNotIn(other, octo)


if __name__ == "__main__":
    unittest.main()
