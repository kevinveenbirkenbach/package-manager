from __future__ import annotations

import os
import re
import signal
import subprocess
import tempfile
import termios
import time
import unittest
from collections.abc import Callable
from pathlib import Path
from statistics import median
from unittest.mock import patch

from pkgmgr.actions.update import terminal, workers
from pkgmgr.actions.update.programs import is_alive, may_read
from pkgmgr.actions.update.terminal import SET_BACK_S, Terminal
from pkgmgr.actions.update.workers import side_by_side
from pkgmgr.core.command.turn import wait_for_turn
from tests.integration.update._shell import STOPPED, Shell

PATIENCE_S = 20
SOON_S = 5
CTRL_Z = "\x1a"
FREE: set[int] = set()


class ProgramsOfAWorkerTests(unittest.TestCase):
    def _group(self) -> int:
        """
        Returns:
            A process that leads a group of its own and waits for a signal.
        """
        pid = os.fork()
        if pid == 0:
            signal.pause()
            os._exit(0)
        os.setpgid(pid, pid)
        self.addCleanup(os.waitpid, pid, 0)
        self.addCleanup(os.kill, pid, signal.SIGKILL)
        return pid

    def test_one_that_nobody_has_collected_does_not_count(self) -> None:
        group = self._group()
        self.assertTrue(is_alive(group))

        os.kill(group, signal.SIGKILL)

        until = time.monotonic() + PATIENCE_S
        while is_alive(group) and time.monotonic() < until:
            time.sleep(0.01)
        self.assertFalse(is_alive(group))
        os.kill(group, 0)

    def test_one_that_nobody_here_can_stop_counts_as_reading(self) -> None:
        group = self._group()
        self.assertFalse(may_read(group))

        with patch.object(os, "kill", side_effect=PermissionError):
            self.assertTrue(may_read(group))

    def test_a_group_that_is_gone_is_not_alive(self) -> None:
        pid = os.fork()
        if pid == 0:
            os._exit(0)
        os.waitpid(pid, 0)

        self.assertFalse(is_alive(pid))


def _changes_the_terminal() -> None:
    subprocess.run(["sh", "-c", "stty echo </dev/tty"], check=True)


def _reads_an_answer() -> None:
    asks = "{ stty echo; printf 'Answer?' >/dev/tty; read -r _; } </dev/tty"
    subprocess.run(["sh", "-c", asks], capture_output=True, check=False)


class LentTerminalTests(unittest.TestCase):
    def test_a_signal_to_one_worker_is_no_key(self) -> None:
        def work(number: int) -> str:
            _changes_the_terminal()
            if number == 0:
                os.kill(os.getpid(), signal.SIGTERM)
            return "done"

        shell = Shell(self, lambda: print(side_by_side(work, [FREE] * 2, 2)), True)

        shell.next(lambda _shown: [])
        self.assertIn("[None, 'done']", shell.shown)

    def _in_the_background(self, seconds: float) -> tuple[Shell, int]:
        """
        Args:
            seconds: how long two workers go on.

        Returns:
            A shell where somebody typed Ctrl-Z and "bg", and its job.
        """

        def work(number: int) -> None:
            if number == 0:
                print(f"job {os.getppid()}")
            time.sleep(seconds)

        shell = Shell(self, lambda: side_by_side(work, [FREE] * 2, 2) and None, True)
        (job,) = shell.next(re.compile(r"job (\d+)").findall)
        shell.type(CTRL_Z)
        self.assertTrue(shell.next(re.compile(re.escape(STOPPED)).findall))
        shell.type("bg\n")
        return shell, int(job)

    def test_in_the_background_it_leaves_the_echo_alone(self) -> None:
        shell, _ = self._in_the_background(seconds=1)

        shell.next(lambda _shown: [])

        self.assertEqual(shell.code, 0, shell.shown)
        self.assertFalse(shell.is_set(termios.ECHO))

    def _is_stopped(self, stat: Path) -> bool:
        return stat.exists() and stat.read_text().rpartition(")")[2].split()[0] == "T"

    def test_fg_wakes_none_that_still_waits_for_its_turn(self) -> None:
        folder = self.enterContext(tempfile.TemporaryDirectory())

        def work(number: int) -> None:
            def woken(*_: object) -> None:
                Path("/dev/tty").write_text(f"woken {number}\n")

            signal.signal(signal.SIGCONT, woken)
            Path(folder, f"{number}").symlink_to(f"/proc/{os.getpid()}/stat")
            with open("/dev/tty") as place:
                place.readline()

        shell = Shell(self, lambda: side_by_side(work, [FREE] * 2, 2) and None, True)
        until = time.monotonic() + PATIENCE_S
        while time.monotonic() < until and not self._is_stopped(Path(folder, "1")):
            time.sleep(0.01)
        shell.type(CTRL_Z)
        self.assertTrue(shell.next(re.compile(re.escape(STOPPED)).findall))
        shell.type("fg\n")
        self.assertTrue(shell.next(re.compile("woken 0").findall), shell.shown)
        self.assertNotIn("woken 1", shell.shown)

        shell.type("one\n")
        self.assertTrue(shell.next(re.compile("woken 1").findall), shell.shown)

    def _in_front_at_their_turn(self, change: Callable[[], None]) -> str:
        """
        Args:
            change: what the job does before it starts two workers.

        Returns:
            Whether each of them had the terminal when its turn came.
        """

        def work(_number: int) -> bool:
            wait_for_turn()
            with open("/dev/tty") as terminal:
                return os.tcgetpgrp(terminal.fileno()) == os.getpgrp()

        def job() -> None:
            change()
            told = side_by_side(work, [FREE] * 2, 2)
            Path("/dev/tty").write_text(f"{told}\n")

        shell = Shell(self, job, True)
        shell.next(lambda _shown: [])
        return shell.shown

    def test_it_has_the_terminal_when_its_turn_comes(self) -> None:
        self.assertIn("[True, True]", self._in_front_at_their_turn(lambda: None))

    def test_a_shell_in_front_keeps_the_terminal_until_it_is_answered(self) -> None:
        inner = "printf Answer?; read -r typed; echo first $typed"
        commands = (
            ["bash", "--norc", "-ic", inner],
            ["sh", "-c", "read -r typed </dev/tty; echo second $typed"],
        )

        def work(number: int) -> None:
            subprocess.run(commands[number], check=True)

        def job() -> None:
            with patch.object(workers, "SILENT_S", 0.5):
                side_by_side(work, [FREE] * 2, 2)

        waits = re.compile("task 2 waits").findall
        shell = Shell(self, job, True)
        self.assertTrue(shell.next(re.compile(r"Answer\?").findall), shell.shown)
        time.sleep(2)
        shell.next(lambda _shown: ["quiet"])
        self.assertEqual(waits(shell.shown), [], shell.shown)
        shell.type("one\n")
        self.assertTrue(shell.next(waits), shell.shown)
        shell.type("two\n")

        shell.next(lambda _shown: [])
        self.assertIn("first one", shell.shown)
        self.assertIn("second two", shell.shown)

    def test_one_whose_terminal_is_moved_away_gets_it_back(self) -> None:
        def work(number: int) -> str:
            if number == 0:
                if os.fork() == 0:
                    os.closerange(0, 1000)
                    time.sleep(SET_BACK_S + 1)
                    signal.signal(signal.SIGTTOU, signal.SIG_IGN)
                    with open("/dev/tty") as place:
                        os.tcsetpgrp(place.fileno(), os.getpgrp())
                    os._exit(0)
                return ""
            asks = "stty -echo; printf Answer? >/dev/tty; sleep 2; read -r x; echo $x"
            command = ["sh", "-c", f"{{ {asks}; }} </dev/tty"]
            return subprocess.check_output(command, text=True).strip()

        shell = Shell(self, lambda: print(side_by_side(work, [FREE] * 2, 2)), True)
        self.assertTrue(shell.next(re.compile(r"Answer\?").findall), shell.shown)
        time.sleep(3)
        self.assertFalse(shell.is_set(termios.ECHO))
        shell.type("typed\n")

        shell.next(lambda _shown: [])
        self.assertIn("['', 'typed']", shell.shown)

    def test_the_next_worker_gets_the_terminal_as_soon_as_the_first_one(self) -> None:
        lender, now, waited = Terminal(), 0.0, []
        lender._tty = -1
        with (
            patch.object(terminal.time, "monotonic", lambda: now),
            patch.object(terminal.time, "sleep"),
            patch.object(terminal, "may_read", lambda _group: False),
            patch.object(terminal, "is_alive", lambda _group: False),
            patch.object(terminal, "tell"),
            patch.object(terminal, "read_again"),
            patch.object(terminal.os, "tcsetpgrp"),
            patch.object(lender, "_in_front", lambda: lender.holder),
            patch.object(lender, "_attributes", list),
        ):
            for worker in range(2, 12):
                start, lender.holder, lender.asking = now, worker, {1: signal.SIGTTIN}
                while lender.holder:
                    lender.withdraw()
                    now += 1
                waited.append(now - start)
                lender.remove(worker)

        self.assertEqual(waited, waited[:1] * 10)

    def test_a_program_behind_a_pipe_gets_it_as_soon_as_it_asks(self) -> None:
        def work(_number: int) -> float:
            started = time.monotonic()
            _changes_the_terminal()
            return time.monotonic() - started

        def job() -> None:
            os.dup2(os.pipe()[1], 1)
            waited = median(side_by_side(work, [FREE] * 9, 1))
            Path("/dev/tty").write_text(f"waited {waited:.2f} s\n")

        shell = Shell(self, job, True)
        (waited,) = shell.next(re.compile(r"waited ([\d.]+) s").findall)
        self.assertLess(float(waited), 0.3)

    def test_a_program_that_reads_the_output_keeps_the_terminal(self) -> None:
        def into_a_pipe() -> None:
            os.dup2(os.pipe()[1], 1)

        self.assertIn("[False, False]", self._in_front_at_their_turn(into_a_pipe))

    def test_a_signal_in_the_background_takes_no_terminal(self) -> None:
        shell, job = self._in_the_background(seconds=PATIENCE_S)

        os.kill(job, signal.SIGQUIT)
        shell.next(lambda _shown: [])

        self.assertEqual((shell.code, shell.front), (-signal.SIGQUIT, 0), shell.shown)

    def test_a_stop_from_outside_ends_all_soon_though_one_waits(self) -> None:
        def work(number: int) -> None:
            if number == 0:
                print(f"job {os.getppid()}")
            asks = subprocess.Popen(["sh", "-c", "read -r _ </dev/tty"])
            try:
                asks.wait()
            finally:
                for _ in range(20):
                    time.sleep(0.05)

        shell = Shell(self, lambda: side_by_side(work, [FREE] * 2, 2) and None, True)
        (job,) = shell.next(re.compile(r"job (\d+)").findall)
        time.sleep(1)

        stopped = time.monotonic()
        os.kill(int(job), signal.SIGTERM)
        shell.next(lambda _shown: [])

        self.assertLess(time.monotonic() - stopped, SOON_S)
        self.assertEqual(shell.code, 128 + signal.SIGTERM, shell.shown)

    def test_one_that_had_the_terminal_can_ask_through_pkgmgr(self) -> None:
        def work(number: int) -> str:
            if number == 0:
                _changes_the_terminal()
                return input("Really? ")
            return ""

        shell = Shell(self, lambda: print(side_by_side(work, [FREE] * 2, 2)), True)
        self.assertTrue(shell.next(re.compile("Really").findall), shell.shown)
        shell.type("yes\n")

        shell.next(lambda _shown: [])
        self.assertIn("['yes', '']", shell.shown)

    def test_a_late_answer_reaches_the_one_that_asked(self) -> None:
        for knows in (True, False):
            with self.subTest(knows_who_reads=knows):
                self._answers_late(knows)

    def _answers_late(self, knows: bool) -> None:
        """
        Args:
            knows: whether the system tells which program reads, as Linux does.
        """

        def work(number: int) -> str:
            asks = (
                "{ stty echo; printf 'Answer %s?' \"$0\" >/dev/tty; read -r x; }"
                ' </dev/tty; echo "$x"'
            )
            command = ["sh", "-c", asks, str(number)]
            return subprocess.check_output(command, text=True).strip()

        def job() -> None:
            reads = terminal.may_read if knows else lambda _group: False
            with (
                patch.object(workers, "SILENT_S", 0.1),
                patch.object(terminal, "may_read", reads),
            ):
                print(side_by_side(work, [FREE] * 2, 2))

        shell = Shell(self, job, True)
        for number in range(2):
            question = re.compile(rf"Answer {number}\?|task {number + 1} waits")
            self.assertTrue(shell.next(question.findall), shell.shown)
            time.sleep(1)
            shell.next(lambda _shown: ["quiet"])
            last = re.sub(r" waits .*", " waits", shell.shown.splitlines()[-1])
            ends = (f"Answer {number}?", f"[UPDATE] task {number + 1} waits")
            self.assertTrue(last.endswith(ends), shell.shown)
            shell.type(f"to {number}\n")

        shell.next(lambda _shown: [])
        self.assertIn("['to 0', 'to 1']", shell.shown)

    def test_it_ends_when_the_terminal_is_gone(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        ended = Path(scratch.name, "ended")

        def job() -> None:
            signal.signal(signal.SIGHUP, signal.SIG_IGN)
            side_by_side(lambda _number: _reads_an_answer(), [FREE] * 2, 2)
            ended.touch()

        shell = Shell(self, job, True)
        self.assertTrue(shell.next(re.compile(r"Answer\?").findall), shell.shown)
        shell.close()

        until = time.monotonic() + PATIENCE_S
        while not ended.exists():
            self.assertLess(time.monotonic(), until)
            time.sleep(0.1)

    def test_the_first_program_of_a_container_lends_nothing(self) -> None:
        def job() -> None:
            with (
                patch.object(os, "getpgrp", lambda: 1),
                patch.object(os, "tcgetpgrp", lambda _terminal: 1),
            ):
                print("lends:", Terminal().open())

        shell = Shell(self, job, True)

        shell.next(lambda _shown: [])
        self.assertIn("lends: False", shell.shown)


if __name__ == "__main__":
    unittest.main()
