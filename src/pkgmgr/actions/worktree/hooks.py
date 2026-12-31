from __future__ import annotations

import os
import re
import shutil
import signal
import subprocess
import time

from .trust import root_resolved, trusted_path

INIT_HOOK = "worktree-init"
FINI_HOOK = "worktree-fini"
DISPOSABLE = "worktree-disposable"
MAKEFILES = ("GNUmakefile", "makefile", "Makefile")
MAKEFILE_LIMIT = 1 << 20
INCLUDE = re.compile(r" *(-|s)?include\s")
HOOK_TIMEOUT = 1800
HOOK_GRACE = 5
PLACEHOLDER = re.compile(r"\{(path|slot)\}")


def _makefile_lines(file: str) -> list[str]:
    with open(file, encoding="utf-8", errors="replace") as fh:
        return fh.read(MAKEFILE_LIMIT).replace("\\\n", " ").split("\n")


def _is_rule_for(line: str, target: str) -> bool:
    names, colon, rest = line.partition(":")
    if not colon or line.startswith("\t") or "#" in names or "=" in names:
        return False
    return target in names.split() and not rest.lstrip(":").startswith("=")


def defined_in(path: str, target: str) -> str | None:
    """
    Name the makefile in path that defines target, read as text and never run:
    make expands $(shell) and include lines even under -n.

    Args:
        path: directory that may hold a makefile.
        target: make target name.

    Returns:
        The first makefile, in make's lookup order, with a rule for target,
        also one it shares with others; None when none has one.
    """
    for name in MAKEFILES:
        file = os.path.join(path, name)
        if os.path.islink(file) or not os.path.isfile(file):
            continue
        if any(_is_rule_for(line, target) for line in _makefile_lines(file)):
            return name
    return None


def _readable_lines(file: str) -> list[str] | None:
    if os.path.islink(file) or not os.path.isfile(file):
        return None
    try:
        return _makefile_lines(file)
    except OSError:
        return None


def may_make(path: str, target: str) -> bool | None:
    """
    Args:
        path: directory that may hold a makefile, which is read as text and
            never run.
        target: make target name.

    Returns:
        Whether the makefile that make would use there has a rule for target;
        None when reading it cannot tell, because it is a link, includes
        others or cannot be read.
    """
    files = (os.path.join(path, name) for name in MAKEFILES)
    file = next(filter(os.path.lexists, files), None)
    if file is None:
        return False
    lines = _readable_lines(file)
    if lines is None:
        return None
    if any(_is_rule_for(line, target) for line in lines):
        return True
    return None if any(map(INCLUDE.match, lines)) else False


def hook_command(name: str, argv: list[str], path: str, slot: int | None) -> list[str]:
    """
    Fill a pinned hook command in one pass and resolve its program.

    Args:
        name: the hook, for error messages.
        argv: the command pinned in the `worktree_hooks` config.
        path: the worktree, replacing `{path}`.
        slot: the worktree's slot, replacing `{slot}`; None leaves it as is.

    Returns:
        The argv to run; its program is an absolute path, for a bare name the
        resolved file that was checked, so a multi-call binary sees that
        file's name; pin the link's absolute path to keep the link's name.

    Raises:
        RuntimeError: the program is neither absolute nor a bare name found,
            as a root-controlled file, on a root-owned PATH entry no group or
            other user can write; anything relative resolves in the worktree.
    """

    def fill(match: re.Match[str]) -> str:
        if match.group(1) == "path":
            return path
        return match.group(0) if slot is None else str(slot)

    filled = [PLACEHOLDER.sub(fill, arg) for arg in argv]
    program = filled[0] if filled else ""
    if not os.path.isabs(program):
        found = (
            shutil.which(program, path=trusted_path())
            if program and "/" not in program
            else None
        )
        resolved = root_resolved(found) if found else None
        if resolved is None:
            raise RuntimeError(
                f"{name} pin {program!r} is neither an absolute path nor a "
                "root-owned command on a root-owned PATH entry"
            )
        program = resolved
    return [program, *filled[1:]]


def run_hook(
    name: str, command: list[str], path: str, *, check: bool, **kwargs
) -> subprocess.CompletedProcess:
    """
    Run a resolved hook command in the worktree.

    Args:
        name: the hook, for error messages.
        command: the argv from hook_command.
        path: the worktree to run in.
        check: raise CalledProcessError on a non-zero exit.
        kwargs: further subprocess.Popen arguments, such as output handling.

    Returns:
        The completed process; stdin was closed, PATH held only its
        root-controlled entries and HOOK_TIMEOUT applied to its whole process
        group. No Ctrl-C reaches that group, so it is stopped when one comes
        meanwhile.

    Raises:
        RuntimeError: the hook ran longer than HOOK_TIMEOUT, or no PATH entry
            is root-controlled.
    """
    with subprocess.Popen(
        command,
        cwd=path,
        stdin=subprocess.DEVNULL,
        env={**os.environ, "PATH": trusted_path()},
        start_new_session=True,
        **kwargs,
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=HOOK_TIMEOUT)
        except subprocess.TimeoutExpired as exc:
            _stop_group(process)
            raise RuntimeError(f"{name} timed out after {HOOK_TIMEOUT} s") from exc
        except BaseException:
            _stop_group(process)
            raise
    if check and process.returncode:
        raise subprocess.CalledProcessError(
            process.returncode, command, output=stdout, stderr=stderr
        )
    return subprocess.CompletedProcess(command, process.returncode, stdout, stderr)


def _ends_with(process: subprocess.Popen, sig: signal.Signals) -> bool:
    """
    Args:
        process: the first one of a process group.
        sig: the signal that the group gets.

    Returns:
        Whether the group is gone after HOOK_GRACE at the latest.
    """
    try:
        os.killpg(process.pid, sig)
    except OSError:
        return True
    deadline = time.monotonic() + HOOK_GRACE
    while time.monotonic() < deadline:
        process.poll()
        try:
            os.killpg(process.pid, 0)
        except OSError:
            return True
        time.sleep(0.05)
    return False


def _stop_group(process: subprocess.Popen) -> None:
    """
    Args:
        process: the first one of a process group. It gets time to end by itself,
            unless a second Ctrl-C takes that away.
    """
    is_gone = False
    try:
        is_gone = _ends_with(process, signal.SIGTERM)
    finally:
        if not is_gone:
            _ends_with(process, signal.SIGKILL)
