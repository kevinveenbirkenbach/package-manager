from __future__ import annotations

import io
import os
import signal
import subprocess
import tempfile
import time
import unittest
from collections.abc import Callable
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import Any
from unittest.mock import patch

from pkgmgr.actions.update import workers
from pkgmgr.core.command.turn import wait_for_turn

PATIENCE_S = 20
FREE: set[int] = set()


class WorkersTests(unittest.TestCase):
    def setUp(self) -> None:
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.folder = Path(scratch.name)

    def _note(self, text: str) -> None:
        with open(self.folder / "notes", "a", encoding="utf-8") as notes:
            notes.write(f"{text}\n")

    def _notes(self) -> list[str]:
        return (self.folder / "notes").read_text(encoding="utf-8").splitlines()

    def _meet(self, *names: object) -> None:
        """
        Args:
            names: the own name first, then the ones who have to be here too.
        """
        (self.folder / f"at-{names[0]}").touch()
        deadline = time.monotonic() + PATIENCE_S
        while not all((self.folder / f"at-{name}").exists() for name in names):
            if time.monotonic() > deadline:
                raise TimeoutError(f"{names[0]} waited alone")
            time.sleep(0.01)

    def _run(
        self,
        work: Callable[[int], Any],
        earlier: list[set[int]],
        jobs: int,
        typed: str = "",
    ) -> tuple[list[Any], str, str]:
        out, err = io.StringIO(), io.StringIO()
        with (
            patch("sys.stdin", io.StringIO(typed)),
            redirect_stdout(out),
            redirect_stderr(err),
        ):
            results = workers.side_by_side(work, earlier, jobs)
        return results, out.getvalue(), err.getvalue()

    def test_as_many_as_allowed_are_under_way_at_the_same_time(self) -> None:
        def work(number: int) -> int:
            self._note("+1")
            first = number - number % 3
            self._meet(number, *range(first, first + 3))
            time.sleep(0.3)
            self._note("-1")
            return number

        results, _, _ = self._run(work, [FREE] * 6, 3)

        self.assertEqual(results, [*range(6)])
        steps = [int(note) for note in self._notes()]
        under_way = [sum(steps[: at + 1]) for at in range(len(steps))]
        self.assertEqual(max(under_way), 3)

    def test_what_one_task_and_its_programs_write_stays_together(self) -> None:
        def work(number: int) -> None:
            for part in range(3):
                print(f"{number} says {part}")
                subprocess.run(["echo", f"{number} runs {part}"], check=True)
                self._meet(f"{number}-{part}", f"{1 - number}-{part}")

        _, out, _ = self._run(work, [FREE] * 2, 2)

        expected = [
            f"{number} {verb} {part}"
            for number in range(2)
            for part in range(3)
            for verb in ("says", "runs")
        ]
        self.assertEqual(out.splitlines(), expected)

    def test_more_than_a_pipe_holds_arrives_whole(self) -> None:
        text = "ü" * 300_000

        def work(number: int) -> None:
            print(f"{number}{text}")

        whole = "".join(f"{number}{text}\n" for number in range(3))
        for chunk in (workers.CHUNK, 1000):
            with self.subTest(chunk=chunk), patch.object(workers, "CHUNK", chunk):
                self.assertEqual(self._run(work, [FREE] * 3, 3)[1], whole)

    def test_one_that_dies_or_fails_stops_no_other(self) -> None:
        def work(number: int) -> str:
            if number == 0:
                os.kill(os.getpid(), signal.SIGKILL)
            if number == 1:
                raise ValueError("odd")
            wait_for_turn()
            return "done"

        results, _, err = self._run(work, [FREE] * 4, 2)

        self.assertEqual(results, [None, None, "done", "done"])
        self.assertEqual(err, "ValueError: odd. Run it again with --jobs 1.\n")

    def test_a_task_starts_after_the_ones_it_needs(self) -> None:
        def work(number: int) -> None:
            self._note(f"{number} starts")
            if number in (0, 2):
                self._meet(number, 0, 2)
            self._note(f"{number} ends")

        self._run(work, [FREE, {0}, FREE], 3)

        notes = self._notes()
        self.assertLess(notes.index("0 ends"), notes.index("1 starts"))

    def test_the_turn_comes_when_every_earlier_task_is_done(self) -> None:
        def work(number: int) -> None:
            self._meet(number, 0, 1, 2)
            time.sleep(0.1 * (2 - number))
            wait_for_turn()
            self._note(f"{number} starts")
            self._note(f"{number} ends")

        self._run(work, [FREE] * 3, 3)

        expected = [f"{n} {what}" for n in range(3) for what in ("starts", "ends")]
        self.assertEqual(self._notes(), expected)

    def test_each_question_gets_the_answer_that_was_typed_for_it(self) -> None:
        def work(number: int) -> str:
            time.sleep(0.1 * (2 - number))
            return input(f"{number}? ")

        results, out, _ = self._run(work, [FREE] * 3, 3, typed="a\nb\nc\n")

        self.assertEqual(results, ["a", "b", "c"])
        self.assertEqual(out, "0? 1? 2? ")

    def _interrupted(self, sent: signal.Signals) -> None:
        """
        Args:
            sent: the signal that the first task sends to its parent, while both
                have something half done, and once more while they take it away.
        """

        def work(number: int) -> None:
            half_done = self.folder / f"half-done-{number}"
            half_done.touch()
            self._note(str(os.getpid()))
            try:
                self._meet(f"{sent.name}-{number}", f"{sent.name}-{1 - number}")
                if number == 0:
                    os.kill(os.getppid(), sent)
                time.sleep(PATIENCE_S)
            finally:
                print("half" * 100_000)
                if number == 0:
                    os.kill(os.getppid(), sent)
                time.sleep(0.2)
                half_done.unlink()

        self._run(work, [FREE] * 2, 2)

    def test_an_interruption_ends_the_tasks_after_they_took_their_things_away(
        self,
    ) -> None:
        before = [signal.getsignal(number) for number in workers.STOPS]
        for sent, raised in (
            (signal.SIGINT, KeyboardInterrupt),
            (signal.SIGTERM, SystemExit),
        ):
            with self.subTest(sent.name):
                self.assertRaises(raised, self._interrupted, sent)

                after = [signal.getsignal(number) for number in workers.STOPS]
                self.assertEqual(after, before)
                self.assertEqual([*self.folder.glob("half-done-*")], [])
                for pid in map(int, self._notes()):
                    self.assertRaises(ProcessLookupError, os.kill, pid, 0)

    def test_a_signal_during_the_start_of_a_task_is_heeded(self) -> None:
        fork = os.fork

        def interrupted() -> int:
            pid = fork()
            if pid:
                self._note(str(pid))
                os.kill(os.getpid(), signal.SIGTERM)
            return pid

        def work(_number: int) -> None:
            time.sleep(PATIENCE_S)

        with patch.object(os, "fork", interrupted):
            self.assertRaises(SystemExit, self._run, work, [FREE] * 2, 2)

        (pid,) = map(int, self._notes())
        self.assertRaises(ProcessLookupError, os.kill, pid, 0)

    def test_a_task_that_missed_the_first_signal_gets_another(self) -> None:
        def work(_number: int) -> None:
            heed = signal.getsignal(signal.SIGTERM)

            def miss(number: int, _frame: object) -> None:
                signal.signal(number, heed)

            signal.signal(signal.SIGTERM, miss)
            os.kill(os.getppid(), signal.SIGTERM)
            try:
                time.sleep(PATIENCE_S)
                time.sleep(PATIENCE_S)
            finally:
                self._note("taken away")

        self.assertRaises(SystemExit, self._run, work, [FREE], 1)

        self.assertEqual(self._notes(), ["taken away"])

    def test_a_signal_that_python_drops_is_heeded(self) -> None:
        parent = os.getpid()

        class Dropping:
            def __del__(self) -> None:
                if os.getpid() == parent:
                    os.kill(parent, signal.SIGTERM)

        def work(number: int) -> None:
            time.sleep(PATIENCE_S * number)

        dropped = []
        with (
            patch.object(workers._Worker, "close", lambda _worker: Dropping() and None),
            patch("sys.unraisablehook", dropped.append),
        ):
            self.assertRaises(SystemExit, self._run, work, [FREE] * 2, 2)

        self.assertEqual(len(dropped), 1)

    def _ignore_the_end_of_programs(self) -> None:
        before = signal.signal(signal.SIGCHLD, signal.SIG_IGN)
        self.addCleanup(signal.signal, signal.SIGCHLD, before)

    def test_a_task_that_is_gone_already_can_be_stopped(self) -> None:
        self._ignore_the_end_of_programs()
        kill = os.kill

        def work(number: int) -> None:
            self._note(str(os.getpid()))
            self._meet(number, 1 - number)
            if number == 0:
                kill(os.getppid(), signal.SIGTERM)
            time.sleep(PATIENCE_S)

        def too_late(pid: int, _number: int) -> None:
            kill(pid, signal.SIGKILL)
            while True:
                kill(pid, 0)

        with patch.object(os, "kill", too_late):
            self.assertRaises(SystemExit, self._run, work, [FREE] * 2, 2)

        for pid in map(int, self._notes()):
            self.assertRaises(ProcessLookupError, kill, pid, 0)

    def test_a_caller_that_ignores_the_end_of_programs_changes_nothing(self) -> None:
        self._ignore_the_end_of_programs()

        results, _, _ = self._run(lambda number: number, [FREE] * 2, 2)

        self.assertEqual(results, [0, 1])


if __name__ == "__main__":
    unittest.main()
