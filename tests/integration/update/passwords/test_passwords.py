from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import termios
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.update import workers
from tests.integration.update._shell import STOPPED, Shell
from tests.integration.update.passwords._passwords import (
    ASKING_SSH,
    QUESTION,
    PasswordCase,
)
from tests.support.git_sandbox import git

LOCKING_SSH = Path(__file__).with_name("holds_a_lock.sh")
LATE_SSH = Path(__file__).with_name("sets_the_terminal_back_late.sh")
CTRL_C, CTRL_Z, CTRL_BACKSLASH = "\x03", "\x1a", "\x1c"
AT_ONCE_S = 5
MEANWHILE_S = 2


class PasswordTests(PasswordCase):
    def _update(self) -> None:
        self._run("update")

    def _update_behind_a_pipe(self) -> None:
        with subprocess.Popen(["cat"], stdin=subprocess.PIPE) as reader:
            os.dup2(reader.stdin.fileno(), 1)
            os.dup2(reader.stdin.fileno(), 2)
            try:
                self._update()
            finally:
                os.dup2(0, 1)
                os.dup2(0, 2)

    def test_git_asks_for_one_repository_after_the_other(self) -> None:
        self._asks_in_order(self._update)

    def _wait_for(self, shell: Shell, parts: list[str]) -> None:
        """
        Args:
            shell: where the update runs.
            parts: what it has to show from now on, in any order.
        """

        def found(shown: str) -> list[str]:
            return parts if all(part in shown for part in parts) else []

        self.assertTrue(shell.next(found), shell.shown)

    def test_a_name_that_is_asked_for_early_is_answered_in_order(self) -> None:
        hosts = self._behind_servers("")
        shell = self._shell(self._update, in_front=True)
        names = [f"Username for 'http://{host}'" for host in hosts]

        for password in self._passwords(hosts):
            self._wait_for(shell, names)
            names = ["[UPDATE] two waits for the answer to its question above."]
            shell.type("me\n")
            self.assertEqual(shell.next(QUESTION.findall), password, shell.shown)
            shell.type(f"key to {password[0].partition(' for ')[2]}\n")

        self.assertEqual(self._answered(shell), [], shell.shown)
        self._assert_each_got_its_own()

    def test_one_that_asks_meanwhile_leaves_half_a_password_alone(self) -> None:
        self._behind_servers("me@")
        first, second = self.servers.values()
        second.is_open.clear()
        shell = self._shell(self._update, in_front=True)
        self.assertTrue(shell.next(QUESTION.findall), shell.shown)

        shell.type("key to ")
        second.is_open.set()
        for _ in range(MEANWHILE_S * 100):
            self.assertFalse(shell.is_set(termios.ECHO))
            time.sleep(0.01)
        shell.type("one\n")

        self.assertTrue(shell.next(QUESTION.findall), shell.shown)
        self.assertEqual({*first.got}, {"key to one"})

    def test_a_program_whose_worker_is_gone_gets_no_password(self) -> None:
        self._behind_servers("me@")
        first, second = self.servers.values()
        shell = self._shell(self._update, in_front=True)
        self.assertTrue(shell.next(QUESTION.findall), shell.shown)

        os.kill(shell.group_in_front(), signal.SIGKILL)
        self.assertTrue(shell.next(QUESTION.findall), shell.shown)
        shell.type("key to two\n")

        self.assertEqual(shell.next(QUESTION.findall), [], shell.shown)
        self.assertEqual((first.got, {*second.got}), ([], {"key to two"}))

    def test_a_program_that_reads_the_output_does_not_stop(self) -> None:
        hosts = self._behind_servers("me@")
        shell = self._shell(self._update_behind_a_pipe, in_front=True)

        self.assertEqual(self._answered(shell), self._passwords(hosts), shell.shown)
        self.assertIn("two: pull failed", shell.shown)

    def _with_ssh(self, program: Path) -> None:
        ssh = self.root / "asks"
        shutil.copy(program, ssh)
        for name in ("one", "two"):
            folder = self._checkout(name, f"me@{name}.example:tool.git")
            git(folder, "config", "core.sshCommand", f"'{ssh}'")

    def _ssh_asks_in_order(self, update: Callable[[], None]) -> None:
        self._with_ssh(ASKING_SSH)
        shell = self._shell(update, in_front=True)

        hosts = ["me@one.example", "me@two.example"]
        expected = [[f"Password for '{host}'"] for host in hosts]
        self.assertEqual(self._answered(shell), expected, shell.shown)
        self.assertTrue(shell.is_set(termios.ECHO))
        got = Path(os.environ["HOME"], "got").read_text(encoding="utf-8")
        self.assertEqual(got.splitlines(), [f"{h} got key to '{h}'" for h in hosts])

    def test_an_ssh_of_the_checkout_asks_when_it_is_its_turn(self) -> None:
        self._ssh_asks_in_order(self._update)

    def _update_with_little_patience(self) -> None:
        with patch.object(workers, "SILENT_S", 1):
            self._update()

    def test_one_that_holds_a_lock_of_the_first_asks_before_its_turn(self) -> None:
        self._with_ssh(LOCKING_SSH)
        shell = self._shell(self._update_with_little_patience, in_front=True)

        hosts = ["me@one.example", "me@two.example"]
        expected = [[f"Password for '{host}'"] for host in hosts]
        self.assertEqual(self._answered(shell), expected, shell.shown)

    def _update_that_ignores_the_stop(self) -> None:
        signal.signal(signal.SIGTTOU, signal.SIG_IGN)
        self._update()

    def test_a_caller_that_ignores_the_stop_for_the_terminal_changes_nothing(
        self,
    ) -> None:
        self._ssh_asks_in_order(self._update_that_ignores_the_stop)

    def _ends_at_once(self, key: str, code: int) -> None:
        for repo in self.repos:
            repo["verified"] = {"commit": "0" * 40}
        self._behind_servers("me@")
        shell = self._shell(self._update, in_front=True)
        self.assertTrue(shell.next(QUESTION.findall), shell.shown)
        pressed = time.monotonic()
        shell.type(key)

        self.assertEqual(shell.next(QUESTION.findall), [], shell.shown)
        self.assertLess(time.monotonic() - pressed, AT_ONCE_S)
        self.assertEqual(shell.code, code, shell.shown)
        self.assertNotIn("Traceback", shell.shown)
        self.assertTrue(shell.is_set(termios.ECHO))

    def test_ctrl_c_at_a_question_ends_all_of_them(self) -> None:
        self._ends_at_once(CTRL_C, 128 + signal.SIGINT)

    def test_ctrl_backslash_at_a_question_ends_all_of_them(self) -> None:
        self._ends_at_once(CTRL_BACKSLASH, -signal.SIGQUIT)

    def test_a_program_that_ends_late_does_not_set_the_terminal_last(self) -> None:
        self._with_ssh(LATE_SSH)
        shell = self._shell(self._update, in_front=True)
        self.assertTrue(shell.next(QUESTION.findall), shell.shown)
        shell.type(CTRL_BACKSLASH)
        shell.next(lambda _shown: [])
        self.assertTrue(shell.has_ended(), shell.shown)

        came_late = Path(os.environ["HOME"], "set_back").read_text(encoding="utf-8")
        self.assertEqual(came_late.splitlines().count("me@one.example"), 1)
        self.assertTrue(shell.is_set(termios.ECHO))

    def _brought_to_the_front(self, shell: Shell) -> None:
        self.assertTrue(shell.next(re.compile(re.escape(STOPPED)).findall), shell.shown)
        self.assertTrue(shell.is_set(termios.ECHO))
        shell.type("fg\n")

    def test_ctrl_z_stops_all_and_fg_goes_on_with_the_same_question(self) -> None:
        self._goes_on_after_ctrl_z(self._update)

    def test_ctrl_z_does_the_same_when_a_program_reads_the_output(self) -> None:
        self._goes_on_after_ctrl_z(self._update_behind_a_pipe)

    def _goes_on_after_ctrl_z(self, update: Callable[[], None]) -> None:
        hosts = self._behind_servers("me@")
        shell = self._shell(update, in_front=True)
        self.assertTrue(shell.next(QUESTION.findall), shell.shown)
        shell.type(CTRL_Z)
        self._brought_to_the_front(shell)
        shell.next(lambda _shown: ["quiet"])
        shell.type(f"key to 'http://me@{hosts[0]}'\n")

        self.assertEqual(self._answered(shell), self._passwords(hosts[1:]), shell.shown)

        self._assert_each_got_its_own()
        for said in ("cannot resume", "waits for the answer"):
            self.assertNotIn(said, shell.shown)

    def test_an_update_in_the_background_asks_in_order_too(self) -> None:
        hosts = self._behind_servers("me@")
        shell = self._shell(self._update, in_front=False)
        self._brought_to_the_front(shell)

        self.assertEqual(self._answered(shell), self._passwords(hosts), shell.shown)
        self._assert_each_got_its_own()


if __name__ == "__main__":
    unittest.main()
