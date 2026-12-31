from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from tests.support.programs import fake_programs
from tests.unit.pkgmgr.actions.install.installers.nix_downloads._errors import (
    BROKEN_DOWNLOADS,
    LASTING_ERRORS,
)

SCRIPTS = Path(__file__).resolve().parents[3] / "scripts"
INSTALLED = "/usr/lib/package-manager"
LEAVES_A_MARK = Path(__file__).with_name("fake_programs") / "leaves_a_mark"
BREAKS_AGAIN = Path(__file__).with_name("fake_programs") / "breaks_the_next_download"

RATE_LIMIT = (
    "error: unable to download 'https://api.github.com/repos/NixOS/nixpkgs/commits/x': "
    "HTTP error 403\n"
    '       response body: {"message":"API rate limit exceeded for 192.0.2.1."}'
)
NO_SPACE = "error: writing to file: No space left on device"

FAKE_NIX = """
if [ "$FETCH_FAILURE" ] && [ ! -e "$FETCHED" ]; then
  : > "$FETCHED"
  echo "$FETCH_FAILURE" >&2
  exit 7
fi
echo "building" >&2
echo "$BUILT"
"""
FAKE_PKGMGR = """
echo "$PKGMGR_ERROR" >&2
read -r answer
echo "answer: $answer"
exit 22
"""


class LauncherTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        root = Path(scratch.name)
        self.flake = root / "package-manager"
        shutil.copytree(SCRIPTS / "nix", self.flake / "nix")
        self.launcher = root / "pkgmgr"
        self.launcher.write_text(
            (SCRIPTS / "launcher.sh")
            .read_text(encoding="utf-8")
            .replace(INSTALLED, str(self.flake)),
            encoding="utf-8",
        )
        self.fetched = root / "fetched"
        flags = ["--no-link", "--print-out-paths"]
        self.build = ["nix", "build", f"{self.flake}#pkgmgr^out", *flags]
        path = os.environ["PATH"]
        self.calls = fake_programs(
            self, {"nix": FAKE_NIX, "pkgmgr": FAKE_PKGMGR, "sleep": ""}
        )
        self.built = str(Path(os.environ["PATH"]).parent)
        self.path = f"{os.environ['PATH']}{os.pathsep}{path}"

    def launch(
        self, *args: str, fetch_failure: str = "", pkgmgr_error: str = "", **env: str
    ) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
        result = subprocess.run(
            ["bash", str(self.launcher), *args],
            env={
                **os.environ,
                "PATH": self.path,
                "BUILT": self.built,
                "FETCHED": str(self.fetched),
                "FETCH_FAILURE": fetch_failure,
                "PKGMGR_ERROR": pkgmgr_error,
                **env,
            },
            input="yes\n",
            capture_output=True,
            text=True,
            check=False,
        )
        return result, self.calls()

    def test_a_rate_limit_while_nix_fetches_is_waited_out(self) -> None:
        result, calls = self.launch("list", fetch_failure=RATE_LIMIT)

        self.assertEqual(
            calls, [self.build, ["sleep", "10"], self.build, ["pkgmgr", "list"]]
        )
        self.assertEqual(result.returncode, 22)
        self.assertEqual(result.stdout, "answer: yes\n")
        self.assertEqual(result.stderr.count("API rate limit exceeded"), 1)

    def test_another_failure_of_nix_ends_at_once_with_its_code_and_text(self) -> None:
        result, calls = self.launch("list", fetch_failure=NO_SPACE)

        self.assertEqual(calls, [self.build])
        self.assertEqual(result.returncode, 7)
        self.assertEqual(result.stderr, f"{NO_SPACE}\n")

    def _list_after(self, failure: str) -> tuple[int, list[list[str]]]:
        """
        Args:
            failure: what nix prints when its first build fails.

        Returns:
            The exit code of `pkgmgr list`, and the programs that ran for it.
        """
        self.fetched.unlink(missing_ok=True)
        before = len(self.calls())
        result, calls = self.launch("list", fetch_failure=failure)
        return result.returncode, calls[before:]

    def test_a_download_that_broke_off_is_tried_again_after_a_short_pause(self) -> None:
        for reason, text in BROKEN_DOWNLOADS.items():
            with self.subTest(reason=reason):
                code, calls = self._list_after(text)

                again = [["sleep", "5"], self.build, ["pkgmgr", "list"]]
                self.assertEqual((code, calls), (22, [self.build, *again]))

    def test_an_error_that_stays_ends_at_once(self) -> None:
        for reason, text in LASTING_ERRORS.items():
            with self.subTest(reason=reason):
                self.assertEqual(self._list_after(text), (7, [self.build]))

    def test_a_cache_that_stays_away_is_asked_only_a_few_times(self) -> None:
        shutil.copy(BREAKS_AGAIN, Path(self.built, "bin", "sleep"))
        text = BROKEN_DOWNLOADS["no answer in time"]

        result, calls = self.launch("list", fetch_failure=text)

        self.assertEqual(calls, [self.build] * 4)
        self.assertEqual(result.returncode, 7)
        pauses = re.findall(r"Next try in (\d+)s", result.stderr)
        self.assertEqual(pauses, ["5", "15", "30"])

    def test_pkgmgr_starts_once_when_it_reports_a_rate_limit_itself(self) -> None:
        result, calls = self.launch("release", "patch", pkgmgr_error=RATE_LIMIT)

        self.assertEqual(calls, [self.build, ["pkgmgr", "release", "patch"]])
        self.assertEqual(result.returncode, 22)
        self.assertEqual(result.stderr, f"building\n{RATE_LIMIT}\n")

    def test_a_full_disk_does_not_keep_pkgmgr_from_starting(self) -> None:
        full = self.fetched.with_name("full")
        mktemp = Path(self.built, "bin", "mktemp")
        mktemp.write_text(
            f"#!/bin/sh\nln -s /dev/full '{full}'\necho '{full}'\n", encoding="utf-8"
        )
        mktemp.chmod(0o700)

        result, calls = self.launch("gc")

        self.assertEqual(calls, [self.build, ["pkgmgr", "gc"]])
        self.assertEqual(result.returncode, 22)

    def test_without_a_folder_for_temporary_files_nix_still_decides(self) -> None:
        missing = str(self.fetched.with_name("missing"))
        for failure, code in (("", 22), (NO_SPACE, 7)):
            with self.subTest(failure=failure):
                result, _ = self.launch("gc", fetch_failure=failure, TMPDIR=missing)

                self.assertEqual(result.returncode, code)
                self.assertIn(failure, result.stderr)

    def test_arguments_arrive_unchanged(self) -> None:
        args = ("release", "-m", "two  words", "", "*", "--")

        _, calls = self.launch(*args)

        self.assertEqual(calls, [self.build, ["pkgmgr", *args]])

    def _launch_in(
        self, home: Path, programs: dict[str, str]
    ) -> tuple[subprocess.CompletedProcess[str], list[list[str]]]:
        """
        Args:
            home: stands for / where the launcher looks for Nix, and for HOME.
            programs: as fake_programs takes them.

        Returns:
            The result and the calls of the programs.
        """
        script = self.launcher.read_text(encoding="utf-8")
        for place in ('"/nix/', '"/home/nix/'):
            script = script.replace(place, f'"{home}{place[1:]}')
        self.launcher.write_text(script, encoding="utf-8")
        bash = shutil.which("bash", path=self.path)
        dirname = shutil.which("dirname", path=self.path)
        calls = fake_programs(self, programs)
        path = os.environ["PATH"]
        Path(path, "bash").symlink_to(bash)
        Path(path, "dirname").symlink_to(dirname)
        return self.launch("list", PATH=path, HOME=str(home))[0], calls()

    def test_without_nix_the_command_to_type_is_named_and_nothing_starts(self) -> None:
        home = self.fetched.with_name("home")
        home.mkdir()

        result, calls = self._launch_in(home, dict.fromkeys(("curl", "sudo", "su"), ""))

        self.assertEqual((result.returncode, result.stdout), (1, ""))
        self.assertIn("sudo make install", result.stderr)
        self.assertEqual((calls, list(home.iterdir())), ([], []))

    def test_the_nix_of_another_account_is_not_started(self) -> None:
        home = self.fetched.with_name("home")
        profile = home / "home" / "nix" / ".nix-profile" / "bin"
        profile.mkdir(parents=True)
        started = home / "started"
        shutil.copy(LEAVES_A_MARK, profile / "nix")

        result, _ = self._launch_in(home, {})

        self.assertEqual((result.returncode, started.exists()), (1, False))
        self.assertIn("sudo make install", result.stderr)


if __name__ == "__main__":
    unittest.main()
