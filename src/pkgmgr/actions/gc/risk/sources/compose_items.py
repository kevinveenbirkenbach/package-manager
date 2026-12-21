from __future__ import annotations

import json
import os
import stat
import subprocess

from pkgmgr.actions.branch.gc import _describe, _docker
from pkgmgr.actions.branch.sweep.model import COMPOSE_PROJECT, COMPOSE_WORKING_DIR

from ..levels import HIGH, MEDIUM, item

LISTS = {
    "container": ["ps", "-a", "--quiet", "--no-trunc"],
    "network": ["network", "ls", "--quiet", "--no-trunc"],
    "volume": ["volume", "ls", "--quiet"],
}
KINDS = {
    "compose-container": "container",
    "compose-network": "network",
    "compose-image": "image",
    "compose-volume": "volume",
}


def _inspect(kind: str, ids: list[str]) -> list[dict]:
    if not ids:
        return []
    return json.loads(_docker([kind, "inspect", *ids]))


def _labels(obj: dict) -> dict:
    return (obj.get("Config") or {}).get("Labels") or obj.get("Labels") or {}


def _project(obj: dict) -> str | None:
    return _labels(obj).get(COMPOSE_PROJECT)


def _gone(path: str) -> bool:
    """
    Args:
        path: a working_dir label.

    Returns:
        True when path is missing or no directory; False when it is a
        directory or cannot be checked, permission denied included.
    """
    try:
        return not stat.S_ISDIR(os.stat(path).st_mode)
    except (FileNotFoundError, NotADirectoryError):
        return True
    except OSError:
        return False


def _orphans(containers: list[dict]) -> dict[str, str]:
    dirs: dict[str, set[str]] = {}
    for container in containers:
        project = _project(container)
        if project:
            dirs.setdefault(project, set()).add(
                _labels(container).get(COMPOSE_WORKING_DIR) or ""
            )
    return {
        project: min(found)
        for project, found in dirs.items()
        if "" not in found and all(_gone(d) for d in found)
    }


def _read() -> dict[str, list[dict]]:
    return {kind: _inspect(kind, _docker(args).split()) for kind, args in LISTS.items()}


def _image_owners(containers: list[dict], orphans: dict[str, str]) -> dict[str, str]:
    live = {
        other.get("Image") for other in containers if _project(other) not in orphans
    }
    owners: dict[str, str] = {}
    for container in sorted(containers, key=lambda other: str(_project(other))):
        image = container.get("Image")
        project = _project(container)
        if project in orphans and image and image not in live:
            owners.setdefault(image, project)
    return owners


def _project_items(
    project: str, working_dir: str, objects: dict[str, list[dict]]
) -> list[dict]:
    reason = f"compose project {project}: working_dir {working_dir} is gone"
    facts = {"compose_project": project, "working_dir": working_dir}
    items = [
        item(f"compose-{kind}", str(obj["Id"]), MEDIUM, reason, **facts)
        for kind in ("container", "network")
        for obj in objects[kind]
        if _project(obj) == project
    ]
    items += [
        item(
            "compose-image",
            str(image["Id"]),
            MEDIUM,
            reason,
            size_bytes=image.get("Size"),
            **facts,
        )
        for image in objects["image"]
        if image["owner"] == project
    ]
    items += [
        item("compose-volume", str(volume["Name"]), HIGH, reason, **facts)
        for volume in objects["volume"]
        if _project(volume) == project
    ]
    return items


def compose_items() -> tuple[list[dict], list[str]]:
    """
    Returns:
        The containers, networks and images (medium) and volumes (high) of
        every compose project whose working_dir label names a directory that
        no longer exists, read without changing anything, and warnings when
        docker is missing, fails or prints no JSON.
    """
    try:
        objects = _read()
        orphans = _orphans(objects["container"])
        owners = _image_owners(objects["container"], orphans)
        objects["image"] = [
            {**image, "owner": owners[image["Id"]]}
            for image in _inspect("image", sorted(owners))
        ]
    except FileNotFoundError:
        return [], ["docker unavailable: not installed"]
    except subprocess.CalledProcessError as exc:
        return [], [f"docker unavailable: {_describe(exc)}"]
    except ValueError:
        return [], ["docker inspect: output is not JSON"]
    return [
        entry
        for project, working_dir in sorted(orphans.items())
        for entry in _project_items(project, working_dir, objects)
    ], []


def _image_change(entry: dict, containers: list[dict], orphans: dict) -> str | None:
    users = [other for other in containers if other.get("Image") == entry["name"]]
    if any(_project(user) not in orphans for user in users):
        return "image is used by a live container"
    return None


def _label_change(entry: dict, kind: str) -> str | None:
    project = entry["compose_project"]
    labels = _labels(_inspect(kind, [entry["name"]])[0])
    if labels.get(COMPOSE_PROJECT) != project:
        return f"{kind} no longer belongs to compose project {project}"
    if kind == "container" and labels.get(COMPOSE_WORKING_DIR) != entry["working_dir"]:
        return "container working_dir label changed"
    return None


def _changed(entry: dict, kind: str, containers: list[dict]) -> str | None:
    project = entry["compose_project"]
    orphans = _orphans(containers)
    live = any(_project(other) == project for other in containers)
    if live and project not in orphans:
        return f"compose project {project} is live again"
    if kind == "image":
        return _image_change(entry, containers, orphans)
    return _label_change(entry, kind)


def delete_compose(entry: dict) -> str:
    """
    Args:
        entry: a compose-container, compose-network, compose-image or
            compose-volume item of compose_items.

    Returns:
        done, or skipped with the reason: the working_dir exists again, the
        project has a live container, the object lost the project label, or
        a live container uses the image.

    Raises:
        subprocess.CalledProcessError: when docker refuses the read or delete.
        ValueError: when docker prints no JSON.
    """
    kind = KINDS.get(entry["kind"])
    if kind is None:
        return f"skipped: {entry['kind']} is not a compose item"
    if not _gone(entry["working_dir"]):
        return f"skipped: working_dir {entry['working_dir']} exists again"
    containers = _inspect("container", _docker(LISTS["container"]).split())
    why = _changed(entry, kind, containers)
    if why:
        return f"skipped: {why}"
    _docker([kind, "rm", entry["name"]])
    return "done"
