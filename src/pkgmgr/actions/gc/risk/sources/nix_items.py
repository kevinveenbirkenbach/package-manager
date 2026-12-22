from __future__ import annotations

import re
import subprocess
import time

from pkgmgr.actions.branch.gc import _describe

from ..levels import DAY_S, LOW, MEDIUM, item

GENERATION_AGE_DAYS = 14
SIZE_CHUNK = 500
NIX_COMMAND = ["--extra-experimental-features", "nix-command"]
FLAG = "--"
DROP_GENERATIONS = FLAG + "delete-generations"
GARBAGE_REASON = (
    "nix-store --gc removes every path dead at apply time, not only the "
    "planned ones: dev-shell closures and local builds without a gc root "
    "are lost and rebuilt or downloaded again"
)
GENERATION = re.compile(
    r"\s*(\d+)\s+(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)\s*(\(current\))?\s*"
)


def _nix(args: list[str]) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout


def _dead_size(paths: list[str]) -> int | None:
    total = 0
    for start in range(0, len(paths), SIZE_CHUNK):
        chunk = paths[start : start + SIZE_CHUNK]
        try:
            sizes = _nix(["nix-store", "--query", "--size", *chunk]).split()
        except subprocess.CalledProcessError:
            return None
        if len(sizes) != len(chunk) or not all(s.isdigit() for s in sizes):
            return None
        total += sum(int(s) for s in sizes)
    return total


def _garbage() -> list[dict]:
    dead = [
        line
        for line in _nix(["nix-store", "--gc", "--print-dead"]).splitlines()
        if line.startswith("/")
    ]
    if not dead:
        return []
    return [
        item(
            "nix-garbage",
            "nix store dead paths",
            MEDIUM,
            GARBAGE_REASON,
            size_bytes=_dead_size(dead),
            dead_paths=len(dead),
        )
    ]


def _generations(now: float) -> list[dict]:
    items = []
    for line in _nix(["nix-env", "--list-generations"]).splitlines():
        match = GENERATION.fullmatch(line)
        if not match or match.group(3):
            continue
        number = int(match.group(1))
        created = time.mktime(time.strptime(match.group(2), "%Y-%m-%d %H:%M:%S"))
        if now - created <= GENERATION_AGE_DAYS * DAY_S:
            continue
        items.append(
            item(
                "nix-generation",
                f"generation {number}",
                MEDIUM,
                f"profile generation older than {GENERATION_AGE_DAYS} days: "
                "a rollback target is lost",
                generation=number,
                created_at=created,
            )
        )
    return items


def _optimise() -> list[dict]:
    return [
        item(
            "nix-optimise",
            "nix store optimise",
            LOW,
            "hard-links identical store files: no path is removed",
        )
    ]


def nix_items(now: float) -> tuple[list[dict], list[str]]:
    """
    Args:
        now: epoch seconds the generation age is measured against.

    Returns:
        The dead store paths as one medium item, every profile generation
        older than GENERATION_AGE_DAYS but the current one as a medium
        item and one low store optimise item, read without changing
        anything, and warnings when nix is missing or fails.
    """
    try:
        return [*_garbage(), *_generations(now), *_optimise()], []
    except FileNotFoundError:
        return [], ["nix unavailable: not installed"]
    except subprocess.CalledProcessError as exc:
        return [], [f"nix unavailable: {_describe(exc)}"]


def _delete_generation(entry: dict, now: float) -> str:
    try:
        fresh = _generations(now)
    except (FileNotFoundError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(f"revalidation failed: {_describe(exc)}") from exc
    numbers = [
        int(i["generation"])
        for i in fresh
        if i["name"] == entry["name"] and i["risk"] == entry["risk"]
    ]
    if not numbers:
        return "skipped: changed since plan"
    _nix(["nix-env", DROP_GENERATIONS, f"{numbers[0]:d}"])
    return "done"


def delete_nix(entry: dict, now: float) -> str:
    """
    Args:
        entry: a nix-garbage, nix-generation or nix-optimise item of the plan.
        now: as nix_items takes it.

    Returns:
        done, or skipped with the reason: a garbage item not planned as
        medium, a generation nix no longer lists as old right before its
        delete, or a kind this module does not own. The garbage delete
        reads no dead list again: its medium rating covers every path dead
        at apply time.

    Raises:
        subprocess.CalledProcessError: when nix refuses the delete.
        FileNotFoundError: when nix is missing at a garbage or optimise run.
        RuntimeError: when the generations cannot be read again.
    """
    if entry["kind"] == "nix-generation":
        return _delete_generation(entry, now)
    if entry["kind"] == "nix-garbage":
        if entry["risk"] != MEDIUM:
            return f"skipped: planned {entry['risk']}, garbage runs only as medium"
        _nix(["nix-store", "--gc"])
    elif entry["kind"] == "nix-optimise":
        _nix(["nix", *NIX_COMMAND, "store", "optimise"])
    else:
        return f"skipped: {entry['kind']} is not a nix item"
    return "done"
