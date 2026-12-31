from __future__ import annotations

import os
import signal
import subprocess
import sys
import time
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from tests.support.cli import context_of, repositories_of, run_cli
from tests.support.git_sandbox import AUTHOR, isolated_root
from tests.unit.pkgmgr.actions.repos.test_pull_verified_commit import Remote

PULL = "pkgmgr.actions.repository.pull.pull_with_verification"
MAKE = "pkgmgr.actions.install.installers.makefile.run_command"
PATIENCE_S = 20


class SideBySideTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(isolated_root(self, AUTHOR))

    def _tools(self, *names: str) -> list[dict[str, Any]]:
        """
        Returns:
            One entry per name, each with a checkout that `make` installs.
        """
        for name in names:
            folder = self.root / "base" / "github.com" / "alice" / name
            folder.mkdir(parents=True)
            (folder / "Makefile").write_text("install:\n", encoding="utf-8")
        return repositories_of("alice", *names)

    def _update(
        self, repos: list[dict[str, Any]], *options: str, typed: str = ""
    ) -> tuple[int, str, str]:
        ctx = context_of(repos, self.root / "base", self.root)
        return run_cli(["update", "--all", *options], ctx, typed)

    def _note(self, text: str) -> None:
        with open(self.root / "notes", "a", encoding="utf-8") as notes:
            notes.write(f"{text}\n")

    def _notes(self) -> list[str]:
        return (self.root / "notes").read_text(encoding="utf-8").splitlines()

    def _meet(self, name: str, *others: str) -> None:
        (self.root / f"at-{name}").touch()
        deadline = time.monotonic() + PATIENCE_S
        while not all((self.root / f"at-{other}").exists() for other in others):
            if time.monotonic() > deadline:
                raise TimeoutError(f"{name} waited alone")
            time.sleep(0.01)

    def _make(self, _command: list[str], cwd: str, **_: object) -> None:
        name = os.path.basename(cwd)
        self._note(f"{name} starts")
        time.sleep(0.1)
        self._note(f"{name} ends")

    def test_a_module_that_no_update_needs_may_be_missing(self) -> None:
        repos = self._tools("one", "two")
        with (
            patch.dict(sys.modules, jinja2=None),
            patch(PULL),
            patch(MAKE, side_effect=self._make),
        ):
            for name in [*sys.modules]:
                if name.startswith("pkgmgr.actions.review"):
                    del sys.modules[name]
            code, out, err = self._update(repos, "--jobs", "2")

        self.assertEqual((code, err), (0, ""), out)

    def test_pulls_run_together_and_what_a_makefile_does_one_by_one(self) -> None:
        names = ["one", "two", "three"]

        def pull(selected: list[dict[str, Any]], *_: object) -> None:
            name = selected[0]["repository"]
            self._meet(name, *names)
            time.sleep(0.2 * (2 - names.index(name)))

        with patch(PULL, side_effect=pull), patch(MAKE, side_effect=self._make):
            code, out, err = self._update(self._tools(*names), "--jobs", "3")

        self.assertEqual((code, err), (0, ""), out)
        expected = [f"{name} {what}" for name in names for what in ("starts", "ends")]
        self.assertEqual(self._notes(), expected)

    def test_no_module_is_read_after_an_update_of_pkgmgr_may_have_changed_it(
        self,
    ) -> None:
        late = "pkgmgr.actions.release.closing"

        def pull(*_: object) -> None:
            self._note(str(late in sys.modules))

        with patch.dict(sys.modules), patch(PULL, side_effect=pull), patch(MAKE):
            sys.modules.pop(late, None)
            self._update(self._tools("one", "two"), "--jobs", "2")

        self.assertEqual(self._notes(), ["True", "True"])

    def test_with_one_job_they_go_one_by_one(self) -> None:
        names = ["one", "two", "three"]

        def pull(selected: list[dict[str, Any]], *_: object) -> None:
            self._note(f"{selected[0]['repository']} {os.getpid()}")

        with patch(PULL, side_effect=pull), patch(MAKE, side_effect=self._make):
            code, _, _ = self._update(self._tools(*names), "--jobs", "1", "--quiet")

        self.assertEqual(code, 0)
        steps = (str(os.getpid()), "starts", "ends")
        expected = [f"{name} {step}" for name in names for step in steps]
        self.assertEqual(self._notes(), expected)

    def test_failures_stop_no_other_and_are_told_in_the_same_order(self) -> None:
        names = ["slow", "dies", "fine", "fails", "last"]

        def pull(selected: list[dict[str, Any]], *_: object) -> None:
            name = selected[0]["repository"]
            subprocess.run(["echo", f"{name} runs"], check=True)
            if name == "slow":
                time.sleep(0.5)
                raise SystemExit(3)
            if name == "dies":
                os.kill(os.getpid(), signal.SIGKILL)
            if name == "fails":
                raise ValueError("no way")

        repos = self._tools(*names)
        outputs = []
        for jobs in ("2", "5", "5"):
            with (
                self.subTest(jobs),
                patch(PULL, side_effect=pull),
                patch(MAKE, side_effect=self._make),
            ):
                code, out, _ = self._update(repos, "--jobs", jobs)
            self.assertEqual(code, 1)
            outputs.append(out.partition("\n")[2])
        summary = (
            "[pkgmgr] Update finished with warnings:\n"
            "  - slow: pull failed (exit=3)\n"
            "  - dies: update ended without a result\n"
            "  - fails: pull failed: no way\n"
        )
        self.assertEqual(outputs[0].partition("\n\n")[2], summary)
        self.assertEqual(outputs[1:], outputs[:1] * 2)
        self.assertEqual(
            [line for line in outputs[0].splitlines() if line.endswith(" runs")],
            [f"{name} runs" for name in names],
        )
        expected = [
            f"{name} {w}" for name in ("fine", "last") for w in ("starts", "ends")
        ]
        self.assertEqual(self._notes(), expected * 3)

    def test_two_entries_of_one_checkout_never_work_in_it_together(self) -> None:
        repos = self._tools("one", "two", "three")
        folder = str(self.root / "base" / "github.com" / "alice" / "one")
        repos[0]["directory"] = repos[2]["directory"] = folder

        def pull(selected: list[dict[str, Any]], *_: object) -> None:
            name = selected[0]["repository"]
            if name != "two":
                self._make([], name)

        with patch(PULL, side_effect=pull), patch(MAKE):
            code, out, _ = self._update(repos, "--jobs", "3")

        self.assertEqual(code, 0, out)
        expected = [
            f"{n} {what}" for n in ("one", "three") for what in ("starts", "ends")
        ]
        self.assertEqual(self._notes(), expected)

    def test_each_question_is_asked_and_answered_in_order(self) -> None:
        remotes = [Remote(str(self.root), name) for name in ("one", "two", "three")]
        before = [remote.head() for remote in remotes]
        for remote, head in zip(remotes, before, strict=True):
            remote.pin(head)
        after = [remote.push("not the pinned commit") for remote in remotes]
        repos = [remote.entry for remote in remotes]

        _, out, _ = self._update(repos, "--jobs", "3", typed="n\ny\ny\nn\n")

        self.assertEqual(out.count("[y/N]"), 4, out)
        heads = [remote.head() for remote in remotes]
        self.assertEqual(heads, [before[0], after[1], before[2]])


if __name__ == "__main__":
    unittest.main()
