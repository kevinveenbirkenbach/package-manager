from __future__ import annotations

import subprocess
import unittest

from pkgmgr.core.credentials.github_readonly.checks.repos import REMEDY
from tests.unit.pkgmgr.core.credentials.github_readonly.github_readonly_fixture import (
    AGENT,
    ARTIFACTS,
    CLASSIC,
    JOBS,
    LINE_LEVELS,
    LOGS,
    OPERATOR,
    OWNER,
    REPO,
    USER_REPOS,
    ZIP,
    GithubReadonlyCase,
    expires_in,
    rate_limit,
)


class TestCheck(GithubReadonlyCase):
    def setUp(self) -> None:
        super().setUp()
        self.store_token(AGENT, OWNER)

    def check(self, *args: str, env: dict | None = None):
        done = self.run_cli("check", *args, env=env)
        lines = done.stdout.splitlines()
        self.assertTrue(lines)
        self.assertEqual(
            [line for line in lines if not line.startswith(LINE_LEVELS)], []
        )
        self.assert_no_secret(done, AGENT, OPERATOR, CLASSIC)
        return done

    def assert_failed(self, done: subprocess.CompletedProcess[str], needle: str):
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertTrue(any(needle in line for line in self.fails(done)), done.stdout)

    def use_classic(self, scopes: str) -> None:
        self.write_hosts(self.owner_dir, CLASSIC)
        self.set_scopes(scopes)

    def test_a_healthy_store_passes_and_downloads_logs_and_artifacts_directly(self):
        done = self.check()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.fails(done), [])
        self.assertRegex(done.stdout.splitlines()[-1], r"^OK\s+ready, 0 warning")
        self.assertIn(f"read {REPO}: HTTP 200", done.stdout)
        routes = self.http_routes()
        self.assertIn(LOGS, routes)
        self.assertIn(ZIP, routes)
        self.assertEqual([c for c in self.gh_calls() if "HEAD" in c["args"]], [])
        self.assertNotIn("settings", done.stdout)

    def test_given_repos_replace_the_listed_one(self):
        self.assertEqual(self.check("--repos", REPO).returncode, 0)
        self.assertNotIn(USER_REPOS, self.http_routes())

    def test_a_denied_log_or_artifact_download_fails_with_the_remedy(self):
        for route in (LOGS, ZIP):
            with self.subTest(route=route):
                self.state["https"] = self.healthy_https()
                self.state["https"][route] = {"status": 403}
                done = self.check()
                self.assert_failed(done, "HTTP 403")
                [line] = [line for line in self.fails(done) if "HTTP 403" in line]
                self.assertIn(REMEDY, line)

    def test_a_classic_token_without_scopes_fails_on_the_job_log(self):
        self.use_classic("")
        self.state["https"][LOGS] = {"status": 403}
        self.state["https"][ZIP] = {"status": 403}
        done = self.check("--repos", REPO)
        remedied = [line for line in self.fails(done) if REMEDY in line]
        self.assertEqual(len(remedied), 2, done.stdout)

    def test_no_artifact_warns_and_does_not_fail(self):
        self.state["api"][OWNER][ARTIFACTS]["body"]["artifacts"] = [
            {"id": 54, "expired": True}
        ]
        done = self.check()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn(f"WARN {REPO}: no artifact to probe", done.stdout)
        self.assertNotIn(ZIP, self.http_routes())

    def test_a_classic_token_with_a_write_scope_fails(self):
        self.use_classic("repo, read:org")
        self.assert_failed(self.check(), "write-capable repo")

    def test_a_classic_token_with_read_scopes_only_passes(self):
        self.use_classic("read:org, read:packages")
        self.assertEqual(self.check().returncode, 0)

    def test_an_installation_or_oauth_token_fails_unprobed_as_unsupported(self):
        cases = (("ghs_" + "S" * 36, None), ("gho_" + "O" * 36, "read:org"))
        for token, scopes in cases:
            with self.subTest(prefix=token[:4]):
                self.write_hosts(self.owner_dir, token)
                if scopes is not None:
                    self.set_scopes(scopes)
                self.requests.unlink(missing_ok=True)
                done = self.check("--repos", REPO)
                self.assert_failed(
                    done, f"{OWNER}: unsupported token type ({token[:4]})"
                )
                writes = [r for r in self.http_requests() if r["method"] != "GET"]
                self.assertEqual(writes, [])
                self.assert_no_secret(done, token)

    def test_the_token_equal_to_the_operators_fails(self):
        self.write_hosts(self.operator_dir, AGENT)
        self.assert_failed(self.check(), "differs from the operator's")

    def test_a_broken_operator_login_fails_and_a_missing_one_warns(self):
        self.state["api"]["gh"]["GET /rate_limit"] = {"status": 401}
        self.assert_failed(self.check(), "the operator's login authenticates: HTTP 401")
        (self.operator_dir / "hosts.yml").unlink()
        done = self.check()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("WARN the operator's login", done.stdout)

    def test_expiry_warns_within_the_warn_days_and_fails_once_expired(self):
        cases = (
            (3, (), 0, "WARN octo: token expires"),
            (3, ("--warn-days", "1"), 0, "OK   octo: token expires"),
            (-1, (), 1, "FAIL octo: token expired"),
        )
        for days, args, code, line in cases:
            with self.subTest(days=days, args=" ".join(args)):
                headers = {"github-authentication-token-expiration": expires_in(days)}
                self.state["api"][OWNER]["GET /rate_limit"] = rate_limit(headers)
                done = self.check(*args)
                self.assertEqual(done.returncode, code, done.stdout)
                self.assertIn(line, done.stdout)

    def test_a_token_variable_in_environment_d_a_shell_file_or_this_shell_fails(self):
        env_d = self.config / "environment.d"
        env_d.mkdir()
        (env_d / "50-gh.conf").write_text("GH_TOKEN=x\n", encoding="utf-8")
        (self.home / ".bashrc").write_text("export GITHUB_TOKEN=y\n", encoding="utf-8")
        done = self.check(env={"GH_TOKEN": OPERATOR})
        self.assertEqual(done.returncode, 1)
        text = "\n".join(self.fails(done))
        for needle in ("50-gh.conf:1", ".bashrc:1", "this shell: GH_TOKEN"):
            self.assertIn(needle, text)
        overrides = {tuple(call["overrides"]) for call in self.gh_calls()}
        self.assertEqual(overrides, {()})

    def test_loose_modes_fail(self):
        (self.owner_dir / "hosts.yml").chmod(0o644)
        (self.owner_dir / "cache").mkdir(mode=0o755)
        (self.owner_dir / "cache").chmod(0o755)
        done = self.check()
        self.assertEqual(done.returncode, 1)
        for needle in ("hosts.yml: mode 0o644", "cache: mode 0o755"):
            self.assertTrue(any(needle in line for line in self.fails(done)), needle)

    def test_no_finished_job_warns(self):
        self.state["api"][OWNER][JOBS]["body"]["jobs"] = []
        done = self.check()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn(f"WARN {REPO}: no finished job", done.stdout)
        self.assertNotIn(LOGS, self.http_routes())

    def test_every_stored_owner_is_checked_and_an_unstored_one_fails(self):
        self.store_token(AGENT, "acme")
        done = self.check()
        self.assert_failed(done, "acme: ")
        self.assertIn(f"{OWNER}: gh in {self.owner_dir} answers", done.stdout)
        self.assertIn(f"acme: gh in {self.store / 'acme'} answers", done.stdout)
        done = self.check("--owner", "Nobody")
        self.assert_failed(
            done, f"nobody: no well-formed token stored in {self.store / 'nobody'}"
        )
        self.assertNotIn(f"{OWNER}: gh in", done.stdout)

    def test_an_empty_store_fails(self):
        (self.owner_dir / "hosts.yml").unlink()
        self.owner_dir.rmdir()
        self.assert_failed(self.check(), f"no token stored under {self.store}")

    def test_usage_errors_exit_2(self):
        cases = (
            ("check", "--repos", "not-a-repo"),
            ("check", "--repos", "bad_owner/demo"),
            ("check", "--owner", "-octo"),
            ("check", "--warn-days", "-1"),
            ("path",),
        )
        for args in cases:
            with self.subTest(args=" ".join(args)):
                self.assertEqual(self.run_cli(*args).returncode, 2)


if __name__ == "__main__":
    unittest.main()
