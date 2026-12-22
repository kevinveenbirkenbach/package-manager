from __future__ import annotations

import io
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import yaml

from pkgmgr.actions.repository.configure import DECLARATION_PATH, load
from pkgmgr.actions.repository.configure.check import NAMES_ONLY_NOTE
from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser
from tests.unit.pkgmgr.actions.repository.configure.fake_gh import (
    GITHUB_ORIGIN,
    FakeGh,
)


class TestRepoConfigureCli(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repo = Path(self._tmp.name)
        self.user_config = self.repo / "user" / "config.yaml"
        self.user_config.parent.mkdir()
        gh = patch("subprocess.run", side_effect=AssertionError("no gh call"))
        gh.start()
        self.addCleanup(gh.stop)

    def _declare(self, text: str) -> None:
        path = self.repo / DECLARATION_PATH
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def _run(self, *argv: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        code = 0
        with redirect_stdout(out), redirect_stderr(err):
            try:
                args = create_parser("pkgmgr").parse_args(list(argv))
                ctx = SimpleNamespace(
                    all_repositories=[], user_config_path=str(self.user_config)
                )
                dispatch_command(args, ctx)
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), err.getvalue()

    def test_mode_is_required(self) -> None:
        code, _, _ = self._run("repo", "configure", str(self.repo))
        self.assertEqual(code, 2)

    def test_modes_are_mutually_exclusive(self) -> None:
        code, _, _ = self._run(
            "repo", "configure", str(self.repo), "--check", "--apply"
        )
        self.assertEqual(code, 2)

    def test_unconfigured_repository_exits_zero_in_every_mode(self) -> None:
        for mode in ("--check", "--dry-run", "--apply"):
            with self.subTest(mode):
                code, out, _ = self._run("repo", "configure", str(self.repo), mode)
                self.assertEqual(code, 0)
                self.assertTrue(out.rstrip().endswith("not configured"))

    def test_invalid_declaration_exits_two_naming_the_key(self) -> None:
        self._declare("secrets:\n  - name: A\n    source: stdin\n    value: x\n")
        code, _, err = self._run("repo", "configure", str(self.repo), "--check")
        self.assertEqual(code, 2)
        self.assertIn("secrets[0].value", err)

    def _check(self, fake: FakeGh) -> tuple[int, str, str]:
        with patch("subprocess.run", fake):
            return self._run("repo", "configure", str(self.repo), "--check")

    def test_check_exit_code_follows_the_drift(self) -> None:
        self._declare("repository:\n  allow_auto_merge: true\n")
        for live, expected in ((True, 0), (False, 1)):
            with self.subTest(live=live):
                fake = FakeGh(
                    {"repos/o/r": {"id": 1, "allow_auto_merge": live}}, GITHUB_ORIGIN
                )
                code, _, _ = self._check(fake)
                self.assertEqual(code, expected)

    def test_check_names_that_secret_values_are_not_compared(self) -> None:
        self._declare("secrets:\n  - name: TOKEN\n    source: prompt\n")
        fake = FakeGh(
            {
                "repos/o/r": {"id": 1},
                "repos/o/r/actions/secrets": {"secrets": [{"name": "TOKEN"}]},
            },
            GITHUB_ORIGIN,
        )
        code, out, _ = self._check(fake)
        self.assertEqual(code, 0)
        self.assertIn(NAMES_ONLY_NOTE, out.splitlines())

    def test_check_refuses_an_origin_outside_github(self) -> None:
        self._declare("repository:\n  allow_auto_merge: true\n")
        fake = FakeGh({}, "https://gitlab.com/o/r.git")
        code, _, _ = self._check(fake)
        self.assertEqual(code, 2)
        self.assertFalse(any(call[0] == "gh" for call in fake.calls))

    def _dry_run(self, live: dict) -> str:
        with patch("subprocess.run", FakeGh({"repos/o/r": live}, GITHUB_ORIGIN)):
            code, out, _ = self._run("repo", "configure", str(self.repo), "--dry-run")
        self.assertEqual(code, 0)
        self.assertEqual(yaml.safe_load(out), load(self.repo))
        return out

    def test_dry_run_prints_the_merged_declaration_and_each_write(self) -> None:
        self._declare("extends: [scorecard]\nrepository:\n  has_wiki: false\n")
        out = self._dry_run({"id": 1, "default_branch": "main", "has_wiki": True})
        self.assertEqual(
            [line for line in out.splitlines() if line.startswith("# write: ")],
            [
                "# write: PATCH repos/o/r",
                "# write: PUT repos/o/r/branches/main/protection",
            ],
        )

    def test_dry_run_stays_yaml_whatever_a_skipped_name_holds(self) -> None:
        for name in ("a\\nrepository: x", "a\\u2028repository: x", "a\\x1bb"):
            with self.subTest(name):
                self._declare(
                    f'environments:\n  - name: "{name}"\n'
                    "    secrets:\n      - name: A\n        source: stdin\n"
                )
                self._dry_run({"id": 1})

    def test_apply_writes_the_drift_and_a_second_run_writes_nothing(self) -> None:
        self._declare("repository:\n  allow_auto_merge: true\n")
        for live, writes in (
            (False, [("PATCH", "repos/o/r", {"allow_auto_merge": True})]),
            (True, []),
        ):
            with self.subTest(live=live):
                fake = FakeGh(
                    {"repos/o/r": {"id": 1, "allow_auto_merge": live}},
                    GITHUB_ORIGIN,
                    writable=True,
                )
                with patch("subprocess.run", fake):
                    code, out, _ = self._run(
                        "repo", "configure", str(self.repo), "--apply"
                    )
                self.assertEqual(code, 0)
                self.assertEqual(fake.writes, writes)
                self.assertIn(f"{len(writes)} writes applied", out)

    def test_apply_sends_a_stdin_secret_through_stdin_only(self) -> None:
        self._declare("secrets:\n  - name: TOKEN\n    source: stdin\n")
        fake = FakeGh(
            {"repos/o/r": {"id": 1}, "repos/o/r/actions/secrets": {"secrets": []}},
            GITHUB_ORIGIN,
            writable=True,
        )
        with (
            patch("subprocess.run", fake),
            patch("sys.stdin", io.StringIO("unique-secret-value\n")),
        ):
            code, out, err = self._run("repo", "configure", str(self.repo), "--apply")
        self.assertEqual(code, 0)
        self.assertEqual(fake.secrets, [("TOKEN", None, "unique-secret-value")])
        leaks = [arg for call in fake.calls for arg in call] + [out, err]
        self.assertFalse(any("unique-secret-value" in text for text in leaks))

    def test_apply_rechecks_the_pinned_id_before_the_first_secret_write(self) -> None:
        self._declare("secrets:\n  - name: TOKEN\n    source: stdin\n")
        self.user_config.write_text(
            "repo_configure:\n  secret_sources:\n    o/r:\n      id: 1\n",
            encoding="utf-8",
        )
        fake = FakeGh(
            {"repos/o/r": {"id": 1}, "repos/o/r/actions/secrets": {"secrets": []}},
            GITHUB_ORIGIN,
            writable=True,
        )
        swapped = {"id": 2}
        with (
            patch("subprocess.run", fake),
            patch("sys.stdin", io.StringIO("unique-secret-value\n")),
            patch("pkgmgr.cli.repo.command.repository", return_value=swapped),
        ):
            code, _, err = self._run("repo", "configure", str(self.repo), "--apply")
        self.assertEqual(code, 2)
        self.assertIn("pins repository 1", err)
        self.assertEqual(fake.secrets, [])

    def _guided_run(self, mode: str, installations: list) -> tuple[int, str, FakeGh]:
        self._declare("apps:\n  - name: merge\n")
        routes = {
            "repos/o/r": {"id": 42},
            "user/installations": {"installations": installations},
            "user/installations/5/repositories": {"repositories": [{"id": 42}]},
        }
        fake = FakeGh(routes, GITHUB_ORIGIN, writable=True)
        with patch("subprocess.run", fake):
            code, out, _ = self._run("repo", "configure", str(self.repo), mode)
        return code, out, fake

    def test_apply_prints_the_url_and_exits_one_while_a_step_is_pending(self) -> None:
        code, out, fake = self._guided_run("--apply", [])
        self.assertEqual(code, 1)
        self.assertIn("https://", out)
        self.assertIn("apps[merge]", out)
        self.assertEqual(fake.writes, [])

    def test_apply_exits_zero_when_no_step_is_pending(self) -> None:
        installed = [{"app_slug": "merge", "id": 5}]
        code, out, _ = self._guided_run("--apply", installed)
        self.assertEqual(code, 0)
        self.assertNotIn("https://", out)

    def test_apply_keeps_the_api_writes_when_a_step_is_pending(self) -> None:
        self._declare("repository:\n  has_wiki: false\napps:\n  - name: merge\n")
        routes = {
            "repos/o/r": {"id": 42, "has_wiki": True},
            "user/installations": {"installations": []},
        }
        fake = FakeGh(routes, GITHUB_ORIGIN, writable=True)
        with patch("subprocess.run", fake):
            code, _, _ = self._run("repo", "configure", str(self.repo), "--apply")
        self.assertEqual(code, 1)
        self.assertEqual(fake.writes, [("PATCH", "repos/o/r", {"has_wiki": False})])

    def _exit_for(self, declaration: str, installations: list) -> tuple[int, str]:
        self._declare(declaration)
        routes = {
            "repos/o/r": {"id": 42},
            "user/installations": {"installations": installations},
        }
        with patch("subprocess.run", FakeGh(routes, GITHUB_ORIGIN, writable=True)):
            code, out, _ = self._run("repo", "configure", str(self.repo), "--apply")
        return code, out

    def test_policies_only_exits_zero_and_prints_the_url_to_check_by_hand(
        self,
    ) -> None:
        code, out = self._exit_for("actions:\n  policies:\n    x: 1\n", [])
        self.assertEqual(code, 0)
        self.assertIn("https://github.com/o/r/settings/actions", out)
        self.assertIn("check by hand", out)

    def test_pending_app_exits_one_and_policies_do_not_change_it(self) -> None:
        apps = "apps:\n  - name: merge\n"
        policies = "actions:\n  policies:\n    x: 1\n"
        for declaration in (apps, apps + policies):
            with self.subTest(declaration):
                code, out = self._exit_for(declaration, [])
                self.assertEqual(code, 1)
                self.assertIn("apps[merge]", out)

    def test_dry_run_and_check_list_steps_by_name_without_a_url(self) -> None:
        for mode in ("--dry-run", "--check"):
            with self.subTest(mode):
                code, out, _ = self._guided_run(mode, [])
                self.assertEqual(code, 0)
                self.assertIn("apps[merge]", out)
                self.assertNotIn("https://", out)

    def _apply_secret(self, item: str) -> tuple[int, FakeGh]:
        self._declare(
            f"repository:\n  allow_auto_merge: true\nsecrets:\n  - name: KEY\n{item}"
        )
        fake = FakeGh(
            {
                "repos/o/r": {"id": 1, "allow_auto_merge": False},
                "repos/o/r/actions/secrets": {"secrets": []},
            },
            GITHUB_ORIGIN,
            writable=True,
        )
        with patch("subprocess.run", fake):
            code, _, _ = self._run("repo", "configure", str(self.repo), "--apply")
        return code, fake

    def test_source_outside_the_user_allow_list_is_never_read(self) -> None:
        key = self.repo / "keys" / "a.pem"
        key.parent.mkdir()
        key.write_text("file-secret-value\n", encoding="utf-8")
        self.user_config.write_text(
            "repo_configure:\n  secret_sources:\n    pass: [bots/]\n"
            f"    files: [{self.repo / 'other'}]\n",
            encoding="utf-8",
        )
        for item, mode in (
            (f"    source: file\n    path: {key}\n", "--apply"),
            ("    source: pass\n    entry: mail/password\n", "--apply"),
            ("    source: pass\n    entry: bots\n", "--dry-run"),
        ):
            with self.subTest(item):
                self._declare(f"secrets:\n  - name: KEY\n{item}")
                fake = FakeGh({}, GITHUB_ORIGIN)
                with patch("subprocess.run", fake):
                    code, _, _ = self._run("repo", "configure", str(self.repo), mode)
                self.assertEqual(code, 2)
                self.assertEqual({call[0] for call in fake.calls}, {"git"})

    def test_repository_scoped_sources_widen_only_their_own_repository(self) -> None:
        self._declare("secrets:\n  - name: KEY\n    source: pass\n    entry: bots/k\n")
        routes = {
            "repos/o/r": {"id": 1},
            "repos/o/r/actions/secrets": {"secrets": []},
        }
        for owner, code in (("O/R", 0), ("someone/else", 2)):
            with self.subTest(owner):
                self.user_config.write_text(
                    f"repo_configure:\n  secret_sources:\n    {owner}:\n"
                    "      id: 1\n      pass: [bots/]\n",
                    encoding="utf-8",
                )
                with patch("subprocess.run", FakeGh(routes, GITHUB_ORIGIN)):
                    got, _, _ = self._run(
                        "repo", "configure", str(self.repo), "--dry-run"
                    )
                self.assertEqual(got, code)

    def test_allow_list_and_writes_use_one_origin_read(self) -> None:
        self._declare("secrets:\n  - name: KEY\n    source: pass\n    entry: bots/k\n")
        self.user_config.write_text(
            "repo_configure:\n  secret_sources:\n    o/r:\n      id: 1\n"
            "      pass: [bots/]\n",
            encoding="utf-8",
        )
        routes = {"repos/o/r": {"id": 1}, "repos/o/r/actions/secrets": {"secrets": []}}
        fake = FakeGh(routes, GITHUB_ORIGIN)
        with patch("subprocess.run", fake):
            code, _, _ = self._run("repo", "configure", str(self.repo), "--dry-run")
        self.assertEqual(code, 0)
        origin_reads = [call for call in fake.calls if call[:2] == ["git", "remote"]]
        self.assertEqual(len(origin_reads), 1)

    def test_scoped_grant_for_another_repository_id_reads_nothing(self) -> None:
        self._declare("secrets:\n  - name: KEY\n    source: pass\n    entry: bots/k\n")
        self.user_config.write_text(
            "repo_configure:\n  secret_sources:\n    o/r:\n      id: 2\n"
            "      pass: [bots/]\n",
            encoding="utf-8",
        )
        routes = {"repos/o/r": {"id": 1}, "repos/o/r/actions/secrets": {"secrets": []}}
        for mode in ("--dry-run", "--apply"):
            with self.subTest(mode):
                fake = FakeGh(routes, GITHUB_ORIGIN, writable=True)
                with patch("subprocess.run", fake):
                    code, _, err = self._run("repo", "configure", str(self.repo), mode)
                self.assertEqual(code, 2)
                self.assertIn("pins repository 2", err)
                self.assertFalse([c for c in fake.calls if c[0] == "pass"])
                self.assertFalse(
                    [c for c in fake.calls if any("secret" in arg for arg in c)]
                )

    def test_unreadable_secret_source_stops_before_any_write(self) -> None:
        missing = self.repo / "missing.pem"
        self.user_config.write_text(
            f"repo_configure:\n  secret_sources:\n    files: [{self.repo}]\n",
            encoding="utf-8",
        )
        code, fake = self._apply_secret(f"    source: file\n    path: {missing}\n")
        self.assertEqual(code, 2)
        self.assertEqual((fake.writes, fake.secrets), ([], []))

    def test_rotate_is_refused_before_any_call(self) -> None:
        self._declare("secrets:\n  - name: TOKEN\n    source: prompt\n")
        for argv in (("--check", "--rotate", "TOKEN"), ("--apply", "--rotate", "X")):
            with self.subTest(argv):
                code, _, _ = self._run("repo", "configure", str(self.repo), *argv)
                self.assertEqual(code, 2)

    def test_rotate_without_a_declaration_is_refused(self) -> None:
        code, _, _ = self._run(
            "repo", "configure", str(self.repo), "--apply", "--rotate", "TOKEN"
        )
        self.assertEqual(code, 2)


if __name__ == "__main__":
    unittest.main()
