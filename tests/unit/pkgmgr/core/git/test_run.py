from __future__ import annotations

import io
import os
import pwd
import subprocess
import tempfile
import traceback
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

from pkgmgr.core.git.errors import GitNotRepositoryError, GitRunError
from pkgmgr.core.git.run import CALLER_CONFIG, DEFAULT_CONFIG, run, strict_env
from tests.support.programs import fake_programs


class TestGitRun(unittest.TestCase):
    def test_preview_mode_prints_and_does_not_execute(self) -> None:
        with (
            patch("pkgmgr.core.git.run.subprocess.run") as mock_run,
            patch("builtins.print") as mock_print,
        ):
            out = run(["status"], cwd="/tmp/repo", preview=True)

        self.assertEqual(out, "")
        mock_run.assert_not_called()
        mock_print.assert_called_once()
        printed = mock_print.call_args[0][0]
        self.assertIn("[PREVIEW] Would run in '/tmp/repo': git status", printed)

    def test_success_returns_stripped_stdout(self) -> None:
        completed = MagicMock()
        completed.stdout = b" hello world \n"
        completed.stderr = b""
        completed.returncode = 0

        with patch(
            "pkgmgr.core.git.run.subprocess.run", return_value=completed
        ) as mock_run:
            out = run(["rev-parse", "HEAD"], cwd="/repo", preview=False)

        self.assertEqual(out, "hello world")

        mock_run.assert_called_once()
        args, kwargs = mock_run.call_args
        self.assertEqual(args[0], ["git", "rev-parse", "HEAD"])
        self.assertEqual(kwargs["cwd"], "/repo")
        self.assertTrue(kwargs["check"])
        self.assertTrue(kwargs["capture_output"])

    def test_a_branch_that_ends_with_a_no_break_space_keeps_it(self) -> None:
        with tempfile.TemporaryDirectory() as repo:
            branch = "main\u00a0"
            subprocess.run(["git", "init", "-q", "-b", branch, repo], check=True)
            found = run(["symbolic-ref", "HEAD"], cwd=repo)

        self.assertEqual(found, f"refs/heads/{branch}")

    def test_a_carriage_return_in_a_file_name_survives_nul_separated_output(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as repo:
            subprocess.run(["git", "init", "-q", repo], check=True)
            with open(os.path.join(repo, "cr\r"), "w") as handle:
                handle.write("x")
            run(["add", "--", "cr\r"], cwd=repo)
            listed = run(["ls-files", "-z"], cwd=repo, scan=True)

        self.assertEqual(listed.split("\0")[0], "cr\r")

    def test_scan_input_text_replaces_closed_stdin(self) -> None:
        completed = MagicMock()
        completed.stdout = b"abc\n"

        with patch(
            "pkgmgr.core.git.run.subprocess.run", return_value=completed
        ) as mock_run:
            out = run(["cat-file", "--batch-check"], scan=True, input_text="x\n")

        self.assertEqual(out, "abc")
        kwargs = mock_run.call_args.kwargs
        self.assertEqual(kwargs["input"], b"x\n")
        self.assertNotIn("stdin", kwargs)
        self.assertIn("timeout", kwargs)

    OVERRIDES = (
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
        "GIT_COMMON_DIR",
        "GIT_CONFIG",
        "GIT_CEILING_DIRECTORIES",
        "GIT_CONFIG_GLOBAL",
        "GIT_CONFIG_SYSTEM",
        "GIT_CONFIG_PARAMETERS",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_KEY_0",
        "GIT_CONFIG_VALUE_0",
        "GIT_CONFIG_KEY_X",
    )
    CONFIG_READ = (
        "GIT_CEILING_DIRECTORIES",
        "GIT_CONFIG_COUNT",
        "GIT_CONFIG_GLOBAL",
        "GIT_CONFIG_KEY_0",
        "GIT_CONFIG_PARAMETERS",
        "GIT_CONFIG_SYSTEM",
        "GIT_CONFIG_VALUE_0",
    )

    def _env(self, scan: bool, strict: bool, view: str | None = None) -> dict[str, str]:
        completed = MagicMock()
        completed.stdout = b""
        planted = {
            **dict.fromkeys(self.OVERRIDES, "/elsewhere"),
            "HOME": "/elsewhere",
            "XDG_CONFIG_HOME": "/elsewhere",
        }
        with (
            patch.dict("os.environ", planted),
            patch(
                "pkgmgr.core.git.run.subprocess.run", return_value=completed
            ) as mock_run,
        ):
            if strict:
                with strict_env():
                    run(["status"], scan=scan, config_view=view)
            else:
                run(["status"], scan=scan, config_view=view)
        return mock_run.call_args.kwargs["env"]

    def _kept(self, env: dict[str, str]) -> list[str]:
        return sorted(name for name in self.OVERRIDES if name in env)

    def test_scan_drops_repository_overrides_from_the_environment(self) -> None:
        unset = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
        for view in (None, CALLER_CONFIG):
            with self.subTest(view=view):
                env = self._env(scan=True, strict=False, view=view)

                self.assertEqual(
                    self._kept(env),
                    sorted(name for name in self.OVERRIDES if name not in unset),
                )
                self.assertEqual(env.get("GIT_CONFIG_NOSYSTEM"), None if view else "1")
                plain = self._env(scan=False, strict=False, view=view)
                self.assertEqual(self._kept(plain), sorted(self.OVERRIDES))
                self.assertEqual(plain.get("HOME"), "/elsewhere")

    def test_a_translated_git_is_understood(self) -> None:
        said = (
            'case "$LANGUAGE" in C) echo "not a git repository";; *) echo Nein;; esac'
        )
        fake_programs(self, {"git": f"{said} >&2; exit 128"})

        with (
            patch.dict(os.environ, {"LANG": "de_DE.UTF-8", "LANGUAGE": "de"}),
            self.assertRaises(GitNotRepositoryError),
        ):
            run(["status"])

    def test_strict_env_keeps_only_the_ceiling(self) -> None:
        for scan in (True, False):
            with self.subTest(scan=scan):
                env = self._env(scan=scan, strict=True)

                self.assertEqual(self._kept(env), ["GIT_CEILING_DIRECTORIES"])
                self.assertEqual(env.get("GIT_CONFIG_NOSYSTEM"), "1")

    def test_strict_caller_config_also_keeps_the_config_variables(self) -> None:
        for scan in (True, False):
            with self.subTest(scan=scan):
                env = self._env(scan=scan, strict=True, view=CALLER_CONFIG)

                self.assertEqual(self._kept(env), list(self.CONFIG_READ))
                self.assertIsNone(env.get("GIT_CONFIG_NOSYSTEM"))
                self.assertEqual(env.get("HOME"), "/elsewhere")

    def test_default_config_ignores_the_environment(self) -> None:
        home = pwd.getpwuid(os.getuid()).pw_dir
        for strict in (True, False):
            with self.subTest(strict=strict):
                env = self._env(scan=True, strict=strict, view=DEFAULT_CONFIG)

                self.assertEqual(self._kept(env), ["GIT_CEILING_DIRECTORIES"])
                self.assertIsNone(env.get("GIT_CONFIG_NOSYSTEM"))
                self.assertEqual(env.get("HOME"), home)
                self.assertNotIn("XDG_CONFIG_HOME", env)

    def test_a_password_in_an_address_is_never_shown(self) -> None:
        command = ["ls-remote", "--no-such-option", "https://me:hunter2@a.test/x.git"]
        out = io.StringIO()

        with redirect_stdout(out), self.assertRaises(GitRunError) as raised:
            run(command, preview=True)
            run(command)

        for shown in (out.getvalue(), str(raised.exception)):
            self.assertIn("https://***@a.test/x.git", shown)
            self.assertNotIn("hunter2", shown)

    def _traceback(self, error: Exception) -> str:
        parts = traceback.format_exception(type(error), error, error.__traceback__)
        return "".join(parts)

    def test_a_hook_that_names_the_address_shows_no_password(self) -> None:
        said = "echo to https://me:hunter2@a.test/x.git"
        for stream in ("&1", "&2"):
            with self.subTest(stream=stream):
                fake_programs(self, {"git": f"{said} >{stream}; exit 1"})

                with self.assertRaises(GitRunError) as raised:
                    run(["push"])

                shown = self._traceback(raised.exception)
                self.assertIn("to https://***@a.test/x.git", shown)
                self.assertNotIn("hunter2", shown)

    def test_what_git_says_does_not_steer_the_terminal(self) -> None:
        said = "printf 'a\\tb\\033[2J\\302\\233c\\r\\nd\\n'"
        for stream in ("&1", "&2"):
            with self.subTest(stream=stream):
                fake_programs(self, {"git": f"{said} >{stream}; exit 1"})

                with self.assertRaises(GitRunError) as raised:
                    run(["push"])

                self.assertIn("a       b\\x1b[2J\\x9bc\nd\n", f"{raised.exception}\n")

    def test_an_answer_that_is_not_utf8_shows_no_password_either(self) -> None:
        fake_programs(self, {"git": "printf 'zur\\374ck' >&2; exit 128"})

        with self.assertRaises(GitRunError) as raised:
            run(["ls-remote", "https://me:hunter2@a.test/x.git"])

        shown = self._traceback(raised.exception)
        self.assertIn("zur\ufffdck", shown)
        self.assertNotIn("hunter2", shown)

    def test_a_command_that_never_ends_shows_no_password(self) -> None:
        fake_programs(self, {"git": "exec /bin/sleep 9"})

        with (
            patch("pkgmgr.core.git.run.SCAN_TIMEOUT", 0.1),
            self.assertRaises(GitRunError) as raised,
        ):
            run(["ls-remote", "https://me:hunter2@a.test/x.git"], scan=True)

        shown = self._traceback(raised.exception)
        self.assertNotIn("hunter2", shown)

    def test_failure_raises_giterror_with_details(self) -> None:
        exc = subprocess.CalledProcessError(
            returncode=128,
            cmd=["git", "status"],
            output=b"OUT!",
            stderr=b"ERR!",
        )

        with (
            patch("pkgmgr.core.git.run.subprocess.run", side_effect=exc),
            self.assertRaises(GitRunError) as ctx,
        ):
            run(["status"], cwd="/bad/repo", preview=False)

        msg = str(ctx.exception)
        self.assertIn("Git command failed in '/bad/repo': git status", msg)
        self.assertIn("Exit code: 128", msg)
        self.assertIn("STDOUT:\nOUT!", msg)
        self.assertIn("STDERR:\nERR!", msg)


if __name__ == "__main__":
    unittest.main()
