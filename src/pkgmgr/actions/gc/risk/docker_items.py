from __future__ import annotations

import json
import re
import subprocess
from datetime import datetime

from pkgmgr.actions.branch.gc import COMPOSE_PROJECT, _describe, _docker

from .levels import DAY_S, HIGH, IDLE_DAYS, LOW, MEDIUM, item

DF_VERBOSE = ["system", "df", "--verbose", "--format", "{{json .}}"]
DANGLING = ["image", "ls", "--quiet", "--no-trunc", "--filter", "dangling=true"]
STOPPED = ("exited", "dead")
UNITS = {"": 1, "k": 10**3, "m": 10**6, "g": 10**9, "t": 10**12, "p": 10**15}
SIZE = re.compile(r"([0-9.]+)\s*([kKmMgGtTpP]?)B")
STAMP = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d)(?:\.(\d+))? ([+-]\d{4})")


def parse_size(text: object) -> int | None:
    match = SIZE.fullmatch(str(text or "").strip())
    if not match:
        return None
    return int(float(match.group(1)) * UNITS[match.group(2).lower()])


def parse_time(text: object) -> float | None:
    match = STAMP.match(str(text or "").strip())
    if not match:
        return None
    clock, fraction, zone = match.groups()
    micro = (fraction or "")[:6].ljust(6, "0")
    return datetime.strptime(
        f"{clock}.{micro} {zone}", "%Y-%m-%d %H:%M:%S.%f %z"
    ).timestamp()


def _project(labels: object) -> str | None:
    for pair in str(labels or "").split(","):
        key, _, value = pair.partition("=")
        if key == COMPOSE_PROJECT:
            return value
    return None


def _volumes(rows: list[dict]) -> list[dict]:
    items = []
    for row in rows:
        links = int(row["Links"]) if str(row.get("Links")).isdigit() else None
        unused = links == 0
        items.append(
            item(
                "volume",
                str(row["Name"]),
                MEDIUM if unused else HIGH,
                "unused volume: its data is lost"
                if unused
                else "volume in use by a container",
                size_bytes=parse_size(row.get("Size")),
                compose_project=_project(row.get("Labels")),
                links=links,
            )
        )
    return items


def _images(rows: list[dict], dangling: set[str]) -> list[dict]:
    items = []
    for row in rows:
        if str(row.get("Containers")) != "0":
            continue
        loose = row["ID"] in dangling
        items.append(
            item(
                "image",
                str(row["ID"]),
                LOW if loose else MEDIUM,
                "dangling image without containers" if loose else "unused tagged image",
                size_bytes=parse_size(row.get("UniqueSize")),
                repository=row.get("Repository"),
                tag=row.get("Tag"),
                created_at=row.get("CreatedAt"),
            )
        )
    return items


def _cache(rows: list[dict], now: float) -> list[dict]:
    items = []
    for row in rows:
        if str(row.get("InUse")).lower() != "false":
            continue
        used = parse_time(row.get("LastUsedAt")) or parse_time(row.get("CreatedAt"))
        idle = used is not None and now - used > IDLE_DAYS * DAY_S
        items.append(
            item(
                "build-cache",
                str(row["ID"]),
                LOW if idle else MEDIUM,
                f"build cache idle > {IDLE_DAYS} days"
                if idle
                else f"build cache used within {IDLE_DAYS} days",
                size_bytes=parse_size(row.get("Size")),
                last_used_since=row.get("LastUsedSince"),
                last_used_at=used,
                shared=str(row.get("Shared")).lower() == "true",
            )
        )
    return items


def _containers(rows: list[dict]) -> list[dict]:
    items = []
    for row in rows:
        if row.get("State") not in STOPPED:
            continue
        volumes = str(row.get("LocalVolumes"))
        bare = volumes == "0"
        items.append(
            item(
                "container",
                str(row["ID"]),
                LOW if bare else MEDIUM,
                "stopped container without volumes"
                if bare
                else f"stopped container with {volumes} local volumes",
                names=row.get("Names"),
                image=row.get("Image"),
                compose_project=_project(row.get("Labels")),
                status=row.get("Status"),
            )
        )
    return items


def docker_items(now: float) -> tuple[list[dict], list[str]]:
    """
    Args:
        now: epoch seconds the build cache idle time is measured against.

    Returns:
        Every volume, unused image, idle build cache record and stopped
        container with its risk, read without changing anything, and
        warnings when docker is missing, fails or prints no JSON.
    """
    try:
        data = json.loads(_docker(DF_VERBOSE))
        dangling = set(_docker(DANGLING).split())
    except FileNotFoundError:
        return [], ["docker unavailable: not installed"]
    except subprocess.CalledProcessError as exc:
        return [], [f"docker unavailable: {_describe(exc)}"]
    except ValueError:
        return [], ["docker system df --verbose: output is not JSON"]
    return [
        *_volumes(data.get("Volumes") or []),
        *_images(data.get("Images") or [], dangling),
        *_cache(data.get("BuildCache") or [], now),
        *_containers(data.get("Containers") or []),
    ], []


def delete_docker(entry: dict, now: float) -> str:
    """
    Args:
        entry: a low image, build-cache or container item of the plan.
        now: as docker_items takes it.

    Returns:
        done, or skipped with the reason: an item that docker no longer
        lists as low right before its delete, or a kind that is never low.

    Raises:
        subprocess.CalledProcessError: when docker refuses the delete.
        RuntimeError: when docker cannot be read again before the delete.
    """
    name = entry["name"]
    fresh, warnings = docker_items(now)
    if warnings:
        raise RuntimeError(f"revalidation failed: {'; '.join(warnings)}")
    if not any(
        i["kind"] == entry["kind"] and i["name"] == name and i["risk"] == LOW
        for i in fresh
    ):
        return "skipped: changed since plan"
    if entry["kind"] == "image":
        _docker(["image", "rm", name])
    elif entry["kind"] == "build-cache":
        _docker(
            [
                "builder",
                "prune",
                "--force",
                "--filter",
                f"id={name}",
                "--filter",
                f"until={IDLE_DAYS * 24}h",
            ]
        )
    elif entry["kind"] == "container":
        _docker(["container", "rm", name])
    else:
        return f"skipped: {entry['kind']} is never deleted as low"
    return "done"
