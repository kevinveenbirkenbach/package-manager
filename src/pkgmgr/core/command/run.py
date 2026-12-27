from __future__ import annotations

import codecs
import os
import selectors
import shlex
import subprocess
import sys

from pkgmgr.core.git.urls import redact_urls
from pkgmgr.core.text import visible


class CommandFailedError(SystemExit):
    """
    Args:
        code: the exit code of the command.
        output: what it wrote to stderr and then to stdout.
    """

    def __init__(self, code: int, output: str) -> None:
        super().__init__(code)
        self.output = output


def _stream(process: subprocess.Popen) -> tuple[str, str]:
    """
    Args:
        process: A running process with binary pipes for stdout and stderr.

    Returns:
        All it wrote to stdout and to stderr, each part passed on at once.
    """
    assert process.stdout is not None
    assert process.stderr is not None

    captured: dict[str, list[str]] = {"stdout": [], "stderr": []}
    with selectors.DefaultSelector() as sel, process.stdout, process.stderr:
        for name, pipe in (("stdout", process.stdout), ("stderr", process.stderr)):
            decoder = codecs.getincrementaldecoder("utf-8")("replace")
            sel.register(pipe, selectors.EVENT_READ, data=(name, decoder))

        while sel.get_map():
            for key, _ in sel.select():
                name, decoder = key.data
                chunk = os.read(key.fd, 65536)
                text = decoder.decode(chunk, final=not chunk)
                captured[name].append(text)
                print(text, end="", file=getattr(sys, name), flush=True)
                if not chunk:
                    sel.unregister(key.fileobj)

    return "".join(captured["stdout"]), "".join(captured["stderr"])


def _execute(cmd: list[str], cwd: str | None) -> tuple[int, str, str]:
    """
    Args:
        cmd: A program with its arguments.
        cwd: Directory to run it in.

    Returns:
        The exit code as a shell reports it (127 if the program cannot be
        started, 128 plus the signal that killed it), stdout and stderr.
    """
    try:
        process = subprocess.Popen(
            cmd, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.PIPE
        )
    except OSError as exc:
        return 127, "", f"{exc}. Check that it exists and can be executed.\n"

    stdout, stderr = _stream(process)
    code = process.wait()
    return (code if code >= 0 else 128 - code), stdout, stderr


def run_command(
    cmd: list[str],
    cwd: str | None = None,
    preview: bool = False,
    allow_failure: bool = False,
    announced: bool = False,
) -> subprocess.CompletedProcess:
    """
    Args:
        cmd: a program with its arguments, which no shell reads.
        cwd: directory to run it in.
        preview: only print the command.
        allow_failure: return although it failed.
        announced: the caller has printed the "Running in" line already.

    Returns:
        Its exit code and all it wrote, which the terminal has shown meanwhile.

    Raises:
        CommandFailedError: it failed and allow_failure is not set; what it wrote is
            printed once more.
    """
    display = visible(redact_urls(shlex.join(cmd)))
    where = visible(cwd or ".")

    if preview:
        print(f"[Preview] In '{where}': {display}")
        return subprocess.CompletedProcess(cmd, 0)

    if not announced:
        print(f"Running in '{where}': {display}", flush=True)

    returncode, stdout, stderr = _execute(cmd, cwd)

    if returncode != 0 and not allow_failure:
        print("\n[pkgmgr] Command failed, captured diagnostics:", file=sys.stderr)
        print(f"[pkgmgr] Failed command: {display}", file=sys.stderr)

        if stdout:
            print("----- stdout -----")
            print(stdout, end="")

        if stderr:
            print("----- stderr -----", file=sys.stderr)
            print(stderr, end="", file=sys.stderr)

        print(f"Command failed with exit code {returncode}. Exiting.")
        raise CommandFailedError(returncode, f"{stderr}\n{stdout}")

    return subprocess.CompletedProcess(cmd, returncode, stdout=stdout, stderr=stderr)
