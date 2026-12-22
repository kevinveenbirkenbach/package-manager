from __future__ import annotations

import contextlib
import selectors
import subprocess
import sys
from typing import Union

CommandType = Union[str, list[str]]


def run_command(
    cmd: CommandType,
    cwd: str | None = None,
    preview: bool = False,
    allow_failure: bool = False,
    announced: bool = False,
) -> subprocess.CompletedProcess:
    """
    Run a command with live output while capturing stdout/stderr.

    - Output is streamed live to the terminal.
    - Output is captured in memory.
    - On failure, captured stdout/stderr are printed again so errors are never lost.
    - Command is executed exactly once.
    - announced: the caller has printed the "Running in" line already.
    """
    display = cmd if isinstance(cmd, str) else " ".join(cmd)
    where = cwd or "."

    if preview:
        print(f"[Preview] In '{where}': {display}")
        return subprocess.CompletedProcess(cmd, 0)  # type: ignore[arg-type]

    if not announced:
        print(f"Running in '{where}': {display}")

    process = subprocess.Popen(
        cmd,
        cwd=cwd,
        shell=isinstance(cmd, str),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        bufsize=1,
    )

    assert process.stdout is not None
    assert process.stderr is not None

    sel = selectors.DefaultSelector()
    sel.register(process.stdout, selectors.EVENT_READ, data="stdout")
    sel.register(process.stderr, selectors.EVENT_READ, data="stderr")

    stdout_lines: list[str] = []
    stderr_lines: list[str] = []
    lines = {"stdout": stdout_lines, "stderr": stderr_lines}

    try:
        while sel.get_map():
            for key, _ in sel.select():
                stream = key.fileobj
                which = key.data

                line = stream.readline()
                if line == "":
                    # EOF: stop watching this stream
                    with contextlib.suppress(Exception):
                        sel.unregister(stream)
                    continue

                lines[which].append(line)
                print(line, end="", file=getattr(sys, which))
    finally:
        # Ensure we don't leak FDs
        try:
            sel.close()
        finally:
            with contextlib.suppress(Exception):
                process.stdout.close()
            with contextlib.suppress(Exception):
                process.stderr.close()

    returncode = process.wait()

    if returncode != 0 and not allow_failure:
        print("\n[pkgmgr] Command failed, captured diagnostics:", file=sys.stderr)
        print(f"[pkgmgr] Failed command: {display}", file=sys.stderr)

        if stdout_lines:
            print("----- stdout -----")
            print("".join(stdout_lines), end="")

        if stderr_lines:
            print("----- stderr -----", file=sys.stderr)
            print("".join(stderr_lines), end="", file=sys.stderr)

        print(f"Command failed with exit code {returncode}. Exiting.")
        sys.exit(returncode)

    return subprocess.CompletedProcess(
        cmd,
        returncode,
        stdout="".join(stdout_lines),
        stderr="".join(stderr_lines),
    )
