from __future__ import annotations

import os
import subprocess

from pkgmgr.core.git.run import run

from .model import (
    COMPOSE_PROJECT,
    COMPOSE_WORKING_DIR,
    INIT_PID_NAMESPACE,
    Container,
)


def host_pid_namespace() -> bool:
    try:
        return os.readlink("/proc/self/ns/pid") == INIT_PID_NAMESPACE
    except OSError:
        return False


def _git(args: list[str], cwd: str) -> str:
    return run(args, cwd=cwd, scan=True)


def _config_read(args: list[str], cwd: str, view: str) -> str:
    return run(args, cwd=cwd, scan=True, config_view=view)


def _docker(args: list[str]) -> str:
    return subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True
    ).stdout


def _describe(exc: Exception) -> str:
    if isinstance(exc, subprocess.CalledProcessError):
        return f"{' '.join(exc.cmd)}: {(exc.stderr or '').strip()}"
    return str(exc).strip().splitlines()[0]


def list_compose_containers() -> list[Container] | None:
    """
    Returns:
        Every compose container of the host with the real path of the directory
        its stack was started in, which docker keeps as it was typed; none when
        docker is not installed, None when it does not answer.
    """
    fmt = (
        f'{{{{.Label "{COMPOSE_PROJECT}"}}}}\t'
        f'{{{{.Label "{COMPOSE_WORKING_DIR}"}}}}\t{{{{.Image}}}}\t{{{{.State}}}}'
    )
    try:
        out = _docker(
            ["ps", "-a", "--filter", f"label={COMPOSE_WORKING_DIR}", "--format", fmt]
        )
    except FileNotFoundError:
        return []
    except subprocess.CalledProcessError:
        return None
    rows = [line.split("\t") for line in out.splitlines() if line.count("\t") == 3]
    return [
        Container(project, folder and os.path.realpath(folder), image, state)
        for project, folder, image, state in rows
    ]


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _process_cwds() -> dict[int, str]:
    cwds: dict[int, str] = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit() and int(entry) != os.getpid():
            try:
                cwds[int(entry)] = os.readlink(f"/proc/{entry}/cwd")
            except OSError:
                continue
    return cwds


def _comm(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/comm", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return "?"


def _du_bytes(path: str) -> int | None:
    out = subprocess.run(
        ["du", "-sk", "--", path], check=False, capture_output=True, text=True
    ).stdout.split()
    return int(out[0]) * 1024 if out and out[0].isdigit() else None


def _busy(cwds: dict[int, str], path: str) -> str | None:
    busy = sorted(pid for pid, cwd in cwds.items() if _inside(cwd, path))
    return f"process: pid {busy[0]} ({_comm(busy[0])})" if busy else None
