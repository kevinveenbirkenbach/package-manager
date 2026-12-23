from __future__ import annotations

import io
import os
import subprocess
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from pkgmgr.actions import proxy
from tests.support.git_sandbox import git, plant_hook

_FAKE_GIT = """#!/bin/sh
name=$(basename "$PWD")
case $name in
  a) sleep 0.05 ;;
  b) echo "err $name" >&2; echo "out $name"; exit 3 ;;
  c) echo "warning $name" >&2 ;;
  d) printf 'no newline'; exit 0 ;;
  silent) exit 4 ;;
  slow) exec sleep 60 ;;
esac
echo "out $name"
"""


class TestStatusOverManyRepositories(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.repos = [self._repo(name) for name in "abcd"]

    def _repo(self, name: str, missing: bool = False) -> dict[str, str]:
        if not missing:
            (self.base / "p" / "o" / name).mkdir(parents=True)
        return {"provider": "p", "account": "o", "repository": name}

    def _fake_git(self, script: str) -> None:
        program = self.base / "bin" / "git"
        program.parent.mkdir()
        program.write_text(script, encoding="utf-8")
        program.chmod(0o755)
        path = f"{program.parent}{os.pathsep}{os.environ['PATH']}"
        env = patch.dict(os.environ, {"PATH": path})
        env.start()
        self.addCleanup(env.stop)

    def _exec(self, **call) -> tuple[str, str, int]:
        call = {"prefix": "git", "command": "status", **call}
        out, err, code = io.StringIO(), io.StringIO(), 0
        with redirect_stdout(out), redirect_stderr(err):
            try:
                proxy.exec_proxy_command(
                    call["prefix"],
                    self.repos,
                    str(self.base),
                    self.repos,
                    call["command"],
                    list(call.get("extra_args", ())),
                    call.get("preview", False),
                )
            except SystemExit as exc:
                code = exc.code
        return out.getvalue(), err.getvalue(), code

    def _events(self, **call) -> list[str]:
        events = []

        def start(_extra_args, repo_dir):
            events.append(f"start {os.path.basename(repo_dir)}")
            return MagicMock(repo=os.path.basename(repo_dir))

        def finish(process):
            events.append(f"finish {process.repo}")
            return ""

        def run(_command, cwd, **_call):
            events.append(f"run {os.path.basename(cwd)}")

        with (
            patch.object(proxy, "_start_status", side_effect=start),
            patch.object(proxy, "_clean_output", side_effect=finish),
            patch.object(proxy, "run_command", side_effect=run),
            patch.object(proxy, "MAX_AHEAD", 3),
        ):
            self._exec(**call)
        return events

    def test_each_status_starts_once_and_ahead_of_its_turn_to_print(self) -> None:
        expected = [
            *("start a", "start b", "start c", "finish a"),
            *("start d", "finish b", "finish c", "finish d"),
        ]
        self.assertEqual(self._events(), expected)
        self.assertEqual(self._events(extra_args=("-s", "--branch")), expected)

    def test_a_repository_is_named_before_its_status_is_waited_for(self) -> None:
        def wait(_process):
            print("waiting")
            return ""

        with (
            patch.object(proxy, "_start_status", return_value=MagicMock()),
            patch.object(proxy, "_clean_output", side_effect=wait),
        ):
            out, _err, _code = self._exec()

        places = [self.base / "p" / "o" / name for name in "abcd"]
        self.assertEqual(
            out.splitlines(),
            [
                line
                for place in places
                for line in (f"Running in '{place}': git status", "waiting")
            ],
        )

    def test_everything_but_a_status_runs_one_after_the_other(self) -> None:
        serial = [f"run {name}" for name in "abcd"]
        for call in (
            {"command": "commit"},
            {"prefix": "docker", "command": "status"},
            {"preview": True},
        ):
            with self.subTest(call=str(call)):
                self.assertEqual(self._events(**call), serial)

    def test_nothing_starts_after_an_entry_the_run_stops_at(self) -> None:
        self.repos.insert(1, {"provider": "p", "account": "o"})

        self.assertEqual(self._events(), ["start a", "finish a"])

    def test_a_path_that_is_no_directory_fails_alone(self) -> None:
        self._fake_git(_FAKE_GIT)
        (self.base / "p" / "o" / "file").touch()
        self.repos = [
            self.repos[0],
            self._repo("file", missing=True),
            self.repos[2],
        ]

        out, _, code = self._exec()

        self.assertEqual(code, 127)
        self.assertIn("file failed with exit code 127", out)
        self.assertIn("out a", out)
        self.assertIn("out c", out)

    def test_the_output_is_the_one_of_a_serial_run(self) -> None:
        self._fake_git(_FAKE_GIT)
        self.repos.insert(1, self._repo("absent", missing=True))
        self.repos.insert(2, self._repo("no\0path", missing=True))
        self.repos += [self._repo("silent"), {"provider": "p", "account": "o"}]
        with patch.object(proxy, "_start_status", return_value=None):
            serial = self._exec()

        ahead = self._exec()

        self.assertEqual(ahead, serial)
        self.assertEqual(ahead[2], 3)
        self.assertIn("Command failed in silent with exit code 4", ahead[0])
        self.assertIn("absent has no directory", ahead[1])
        self.assertIn("Key 'repository' is missing.", ahead[0])
        self.assertIn("err b", ahead[1])
        self.assertIn("warning c", ahead[1])

    def test_a_closed_stdout_does_not_end_the_run(self) -> None:
        self._fake_git(_FAKE_GIT)
        err = io.StringIO()

        with (
            redirect_stdout(None),
            redirect_stderr(err),
            self.assertRaises(SystemExit) as stop,
        ):
            proxy.exec_proxy_command(
                "git", self.repos, str(self.base), self.repos, "status", [], False
            )

        self.assertEqual(stop.exception.code, 3)
        self.assertIn("warning c", err.getvalue())

    def test_a_status_started_ahead_cannot_ask_for_anything(self) -> None:
        self._fake_git(
            "#!/bin/sh\ncat\n"
            'echo "$GIT_NO_LAZY_FETCH $GIT_TERMINAL_PROMPT $GIT_ASKPASS"\n'
            'echo "$GIT_SSH_COMMAND, gpg on ${GPG_TTY-inherited}."\n'
        )
        process = proxy._start_status([], str(self.base))

        self.assertEqual(
            proxy._clean_output(process),
            "1 0 /bin/false\nssh -oBatchMode=yes, gpg on .\n",
        )

    def test_no_program_of_a_repository_runs(self) -> None:
        self.repos = self.repos[:1]
        repo = str(self.base / "p" / "o" / "a")
        marker = self.base / "ran"
        git(repo, "init", "-q")
        Path(repo, "file").touch()
        git(repo, "add", "file")
        plant_hook(os.path.join(repo, ".git"), "post-index-change", str(marker))
        plant_hook(os.path.join(repo, ".git"), "monitor", str(marker))
        git(repo, "config", "core.fsmonitor", ".git/hooks/monitor")

        ways = (proxy._start_status, lambda *_args: None)
        for changed, started in enumerate(ways, start=1):
            with self.subTest(ahead=started is proxy._start_status):
                os.utime(os.path.join(repo, "file"), (changed, changed))
                with patch.object(proxy, "_start_status", side_effect=started):
                    out, _err, code = self._exec()

                self.assertEqual((code, marker.exists()), (0, False))
                self.assertIn(f"Running in '{repo}': git status\n", out)

    def _log(self) -> str:
        with tempfile.TemporaryFile("w+", encoding="utf-8", newline="") as log:
            out = os.fdopen(os.dup(log.fileno()), "w", encoding="utf-8")
            err = os.fdopen(os.dup(log.fileno()), "w", 1, encoding="utf-8")
            with out, err, redirect_stdout(out), redirect_stderr(err):
                proxy.exec_proxy_command(
                    "git", self.repos, str(self.base), self.repos, "status", [], False
                )
            log.seek(0)
            return log.read()

    def test_one_log_for_both_streams_is_the_one_of_a_serial_run(self) -> None:
        self._fake_git(
            "#!/bin/sh\n"
            'case $(basename "$PWD") in\n'
            "  c) echo 'warning c' >&2 ;;\n"
            "  *) printf 'crlf\\r\\ncr\\rno text \\377\\n' ;;\n"
            "esac\n"
        )
        with patch.object(proxy, "_start_status", return_value=None):
            serial = self._log()

        self.assertEqual(self._log(), serial)
        self.assertIn("crlf\r\ncr\rno text \ufffd\n", serial)
        self.assertLess(serial.index(f"{os.sep}c'"), serial.index("warning c"))

    def test_an_aborted_run_leaves_no_status_behind(self) -> None:
        self._fake_git(_FAKE_GIT)
        self.repos = [self.repos[0], self._repo("slow")]
        started = []

        def popen(*args, **kwargs):
            started.append(subprocess.Popen(*args, **kwargs))
            return started[-1]

        with (
            patch.object(proxy, "Popen", side_effect=popen),
            patch.object(proxy, "MAX_AHEAD", 2),
            patch("builtins.print", side_effect=BrokenPipeError),
            self.assertRaises(BrokenPipeError),
        ):
            self._exec()

        self.assertEqual(len(started), 2)
        self.assertNotIn(None, [process.returncode for process in started])


if __name__ == "__main__":
    unittest.main()
