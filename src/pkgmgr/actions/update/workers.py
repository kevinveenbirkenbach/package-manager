from __future__ import annotations

import codecs
import io
import os
import signal
import sys
import time
from collections.abc import Callable, Iterable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from functools import partial
from multiprocessing import Pipe
from multiprocessing.connection import Connection, wait
from typing import Any, NoReturn

from pkgmgr.actions.update.stops import STOPS, heed, held_back, ignore
from pkgmgr.actions.update.terminal import Terminal
from pkgmgr.core.command.turn import wait_with
from pkgmgr.core.git.errors import told

STOP_S = 10
SILENT_S = 10
CHUNK = 65536
TURN, LINE, RESULT, PRESSED = "turn", "line", "result", "pressed"

Work = Callable[[int], Any]


def _flush() -> None:
    sys.stdout.flush()
    sys.stderr.flush()


def _request(parent: Connection, kind: str) -> Any:
    """
    Args:
        parent: the line to the parent.
        kind: TURN or LINE.

    Returns:
        The answer, which comes when every earlier task is done.
    """
    _flush()
    parent.send((kind, None))
    return parent.recv()


class _TypedToTheParent(io.TextIOBase):
    def __init__(self, parent: Connection, is_terminal: bool) -> None:
        self._parent = parent
        self._is_terminal = is_terminal

    def isatty(self) -> bool:
        return self._is_terminal

    def readline(self, *_size: int) -> str:
        return _request(self._parent, LINE)


@dataclass
class _Worker:
    """
    Attributes:
        pid: its process.
        line: carries its requests and its result, and ends with the process.
        pipes: what it writes, by the name of the stream it is meant for.
        decoders: one for each of them.
        request: what it waits for, "" for nothing.
    """

    pid: int
    line: Connection
    pipes: dict[str, int]
    decoders: dict[str, codecs.IncrementalDecoder] = field(init=False)
    request: str = ""

    def __post_init__(self) -> None:
        utf_8 = codecs.getincrementaldecoder("utf-8")
        self.decoders = {name: utf_8("replace") for name in self.pipes}

    def written(self, everything: bool) -> list[tuple[str, str]]:
        """
        Args:
            everything: whether to read on until nothing is left, which a program
                that never stops writing would never let happen.

        Returns:
            What it wrote since the last call, each part with its stream.
        """
        parts = []
        for name, pipe in self.pipes.items():
            data = b""
            with suppress(BlockingIOError):
                while chunk := os.read(pipe, CHUNK):
                    data += chunk
                    if not everything:
                        break
            parts.append((name, self.decoders[name].decode(data)))
        return [(name, text) for name, text in parts if text]

    def close(self) -> None:
        self.line.close()
        for pipe in self.pipes.values():
            os.close(pipe)


def _streams() -> list[str]:
    """
    Returns:
        The names of the streams that lead to different places. Where both lead
        to one, a single pipe keeps the lines in order.
    """
    try:
        places = [os.fstat(stream.fileno()) for stream in (sys.stdout, sys.stderr)]
    except (OSError, ValueError):
        return ["stdout", "stderr"]
    same = os.path.samestat(*places)
    return ["stdout"] if same else ["stdout", "stderr"]


def _show(name: str, text: str) -> None:
    stream = getattr(sys, name)
    if stream.encoding:
        text = text.encode(stream.encoding, "replace").decode(stream.encoding)
    stream.write(text)
    stream.flush()


def _write_into(pipes: dict[str, int]) -> None:
    """
    Args:
        pipes: where the streams of this process and of its programs lead from
            now on.
    """
    shared = [*pipes] == ["stdout"]
    for number, name in ((1, "stdout"), (2, "stderr")):
        os.dup2(pipes["stdout" if shared else name], number)
        stream = os.fdopen(number, "w", 1, encoding="utf-8", closefd=False)
        setattr(sys, name, stream)


def _leave(error: BaseException | None, parent: Connection) -> NoReturn:
    """
    Args:
        error: what ended the work of this process early, None when nothing did.
        parent: the line to the parent.
    """
    with suppress(OSError):
        if isinstance(error, KeyboardInterrupt):
            if error.args == (signal.SIGINT,):
                parent.send((PRESSED, None))
        elif error:
            said = f"{type(error).__name__}: {told(error)}"
            print(f"{said}. Run it again with --jobs 1.", file=sys.stderr)
        _flush()
    os._exit(1 if error else 0)


def _work(
    work: Work,
    number: int,
    parent: Connection,
    pipes: dict[str, int],
    strange: list[Callable[[], None]],
) -> NoReturn:
    """
    Args:
        work: as side_by_side takes it.
        number: the task.
        parent: the line to the parent.
        pipes: as _write_into takes them.
        strange: closes what belongs to the parent alone, so that this process
            notices when the parent is gone.
    """
    try:
        heed({number: KeyboardInterrupt(number) for number in STOPS})
        for close in strange:
            close()
        signal.pthread_sigmask(signal.SIG_UNBLOCK, STOPS)
        is_terminal = sys.stdin is not None and sys.stdin.isatty()
        _write_into(pipes)
        sys.stdin = _TypedToTheParent(parent, is_terminal)
        wait_with(partial(_request, parent, TURN))
        result = work(number)
        _flush()
        parent.send((RESULT, result))
    finally:
        _leave(sys.exception(), parent)


def _start(
    work: Work, number: int, others: Iterable[_Worker], terminal: Terminal
) -> _Worker:
    _flush()
    ours, theirs = Pipe()
    pipes = {name: os.pipe() for name in _streams()}
    pid = os.fork()
    if pid == 0:
        try:
            ends = {name: writing for name, (_, writing) in pipes.items()}
            reading = [partial(os.close, end) for end, _ in pipes.values()]
            others_close = [worker.close for worker in others]
            strange = [terminal.leave, ours.close, *reading, *others_close]
            _work(work, number, theirs, ends, strange)
        finally:
            os._exit(1)
    terminal.add(pid)
    theirs.close()
    for reading, writing in pipes.values():
        os.close(writing)
        os.set_blocking(reading, False)
    return _Worker(pid, ours, {name: reading for name, (reading, _) in pipes.items()})


class _Crew:
    """
    Attributes:
        waiting: the tasks that nobody has started, in order.
        running: the worker of each task that is under way.
        results: what each finished task returned.
        held: what each task wrote and nobody has seen yet.
        front: the first task that is not finished. What it writes is shown at
            once, and only it gets what it asks for.
        terminal: where the programs of the tasks ask by themselves.
        heard: when the front was last known to go on.
    """

    def __init__(
        self, work: Work, earlier: list[set[int]], jobs: int, names: Sequence[str]
    ) -> None:
        self._work = work
        numbers = range(1, len(earlier) + 1)
        self._names = names or [f"[UPDATE] task {number}" for number in numbers]
        self._earlier = earlier
        self._jobs = jobs
        self.waiting = [*range(len(earlier))]
        self.running: dict[int, _Worker] = {}
        self.results: dict[int, Any] = {}
        self.held: dict[int, list[tuple[str, str]]] = {n: [] for n in self.waiting}
        self.front = 0
        self.terminal = Terminal()
        self.heard = time.monotonic()

    def run(self) -> list[Any]:
        before = {number: signal.getsignal(number) for number in STOPS}
        ended = SystemExit(128 + signal.SIGTERM)
        came = heed({signal.SIGINT: KeyboardInterrupt(), signal.SIGTERM: ended})
        try:
            if not self.terminal.open():
                self._jobs = 1
            while self.waiting or self.running:
                if came:
                    raise came[0]
                self._start_more()
                self._lend()
                self._answer()
                self._listen()
                self._show_in_order()
        finally:
            ignore()
            self.terminal.end(any(isinstance(e, KeyboardInterrupt) for e in came))
            self._stop()
            self.terminal.close()
            for number, handler in before.items():
                signal.signal(number, handler)
        return [self.results[number] for number in self.held]

    def _start_more(self) -> None:
        for number in [*self.waiting]:
            done = self.results.keys() - self.running.keys()
            if len(self.running) < self._jobs and self._earlier[number] <= done:
                with held_back():
                    others = self.running.values()
                    worker = _start(self._work, number, others, self.terminal)
                    self.running[number] = worker
                self.waiting.remove(number)

    def _stop(self) -> None:
        deadline = time.monotonic() + STOP_S
        while self.running and time.monotonic() < deadline:
            self._send(signal.SIGTERM)
            self.terminal.go_on()
            self._listen()
        self._send(signal.SIGKILL)
        while self.running:
            self._listen()
        with suppress(OSError):
            self._show_in_order()

    def _send(self, number: signal.Signals) -> None:
        for worker in self.running.values():
            with suppress(ProcessLookupError):
                os.kill(worker.pid, number)

    def _listen(self) -> None:
        sources = [
            source
            for worker in self.running.values()
            for source in (worker.line, *worker.pipes.values())
        ]
        ready = wait(sources, self.terminal.pause)
        self.terminal.listen()
        for number, worker in [*self.running.items()]:
            if worker.line in ready:
                self._hear(number, worker)
            else:
                self.held[number] += worker.written(everything=False)

    def _hear(self, number: int, worker: _Worker) -> None:
        """
        Args:
            number: a task.
            worker: its worker, which has sent something or ended.
        """
        try:
            kind, value = worker.line.recv()
        except (EOFError, OSError):
            del self.running[number]
            with suppress(ChildProcessError):
                _, status = os.waitpid(worker.pid, 0)
                if os.WIFSIGNALED(status):
                    self.terminal.pressed(worker.pid, os.WTERMSIG(status))
            self.terminal.remove(worker.pid)
            self.held[number] += worker.written(everything=True)
            worker.close()
            self.results.setdefault(number, None)
            return
        self.held[number] += worker.written(everything=True)
        if kind == PRESSED:
            self.terminal.pressed(worker.pid, signal.SIGINT)
            return
        self.terminal.take_back_from(worker.pid)
        if kind == RESULT:
            self.results[number] = value
        else:
            worker.request = kind

    def _show_in_order(self) -> None:
        for number, worker in self.running.items():
            if worker.pid == self.terminal.holder:
                self._show_held(number)
        while self.front in self.held:
            self._show_held(self.front)
            if self.front in self.running or self.front not in self.results:
                return
            self.front += 1
            self.heard = time.monotonic()

    def _show_held(self, number: int) -> None:
        while self.held[number]:
            self.heard = time.monotonic()
            _show(*self.held[number].pop(0))

    def _lend(self) -> None:
        """Lends the terminal to the front, or to one that may hold what it needs."""
        number, asking = self.front, self.terminal.asking
        if time.monotonic() - self.heard > SILENT_S and asking:
            self.terminal.withdraw()
            pids = {worker.pid: n for n, worker in self.running.items()}
            number = min((pids[pid] for pid in asking), default=number)
        worker = self.running.get(number)
        if worker and worker.request != LINE and self.terminal.is_ready(worker.pid):
            self._show_held(number)
            self.terminal.lend(worker.pid, self._names[number])

    def _answer(self) -> None:
        worker = self.running.get(self.front)
        if worker is None or not worker.request:
            return
        if (is_line := worker.request == LINE) and self.terminal.holder is not None:
            return
        answer = sys.stdin.readline() if is_line and sys.stdin is not None else ""
        worker.request = ""
        with suppress(OSError):
            worker.line.send(answer)


def side_by_side(
    work: Work, earlier: list[set[int]], jobs: int, names: Sequence[str] = ()
) -> list[Any]:
    """
    Args:
        work: does the task of a number, in a process of its own, and returns
            what pickle can send. There wait_for_turn returns when every task with
            a lower number is done.
        earlier: for each task the lower numbers that have to be done before it
            starts.
        jobs: how many are under way at the same time.
        names: what to call each task when it asks.

    Returns:
        The results in the order of the tasks, None for a task whose process ended
        without one. What the tasks write is shown in that order too, and one of
        them at a time.
    """
    return _Crew(work, earlier, jobs, names).run()
