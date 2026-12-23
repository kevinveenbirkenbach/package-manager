from __future__ import annotations

import os
import stat

from pkgmgr.actions.branch.gc import GITLINK
from pkgmgr.core.git.errors import GitBaseError, GitRunError
from pkgmgr.core.git.queries import FILTER_CONFIG, local_config
from pkgmgr.core.git.run import run

from .model import FileView, ReviewError
from .repo import git_text

ATTRIBUTE_BINARY = (
    "{} is shown as binary because {}, not because of its content: "
    "run git diff --text to see it."
)
UNSET = "a gitattributes entry unsets its diff attribute"
DRIVER = "its gitattributes diff driver {0} sets diff.{0}.binary"
SHALLOW = (
    "This repository is shallow: the list of commits ends where its history is cut."
)
RUNS = "a command git would run on this host"
INFO_ATTRIBUTES = (
    "rev-parse",
    "--path-format=absolute",
    "--git-path",
    "info/attributes",
)


def cut_history(top: str) -> list[str]:
    shallow = git_text(["rev-parse", "--is-shallow-repository"], top).strip()
    return [SHALLOW] if shallow == "true" else []


def hidden_entries(top: str) -> list[str]:
    listing = git_text(["ls-files", "-v", "-z"], top)
    return [
        f"Index entry {entry[2:]} is marked "
        f"{'skip-worktree' if entry[0] == 'S' else 'assume-unchanged'}: "
        "its worktree changes are not shown."
        for entry in listing.split("\0")
        if entry[:1] == "S" or entry[:1].islower()
    ]


def unmerged_entries(top: str) -> list[str]:
    listing = git_text(["ls-files", "--unmerged", "-z"], top)
    paths = (entry.partition("\t")[2] for entry in listing.split("\0") if entry)
    return [
        f"Index entry {path} is unmerged: its changes are not shown."
        for path in dict.fromkeys(paths)
    ]


def _binary_drivers(top: str) -> set[str]:
    try:
        out = run(
            ["config", "-z", "--type=bool", "--get-regexp", r"^diff\..*\.binary$"],
            cwd=top,
            scan=True,
        )
    except GitRunError as exc:
        if exc.returncode == 1:
            return set()
        raise ReviewError("git config failed reading diff.<driver>.binary") from None
    last: dict[str, str] = {}
    for record in filter(None, out.split("\0")):
        key, _, value = record.partition("\n")
        last[key.removeprefix("diff.").removesuffix(".binary")] = value
    return {driver for driver, value in last.items() if value == "true"}


def attribute_binary(
    files: list[FileView], top: str, env: dict[str, str] | None = None
) -> list[str]:
    paths = list(dict.fromkeys(view.diff.path for view in files if view.diff.binary))
    if not paths:
        return []
    fields = git_text(["check-attr", "-z", "diff", "--", *paths], top, env).split("\0")
    reasons = {
        **{driver: DRIVER.format(driver) for driver in _binary_drivers(top)},
        "unset": UNSET,
    }
    return [
        ATTRIBUTE_BINARY.format(path, reasons[value])
        for path, value in zip(fields[0::3], fields[2::3])
        if value in reasons
    ]


def _submodule_configs(top: str, prefix: str) -> list[str]:
    """
    Args:
        top: Real path of the top-level working tree.
        prefix: Submodule path below ``top`` whose gitlinks are walked, or ""
            for the top level itself.

    Returns:
        One reason per populated submodule, nested ones included, whose
        config defines a filter or cannot be read. A gitlink behind a symbolic
        link or without a ``.git`` is skipped: git runs nothing there either.
    """
    listing = git_text(["ls-files", "--stage", "-z"], os.path.join(top, prefix))
    gitlinks = dict.fromkeys(
        path
        for meta, _, path in (entry.partition("\t") for entry in listing.split("\0"))
        if meta.startswith(f"{GITLINK} ")
    )
    reasons: list[str] = []
    for path in gitlinks:
        relative = os.path.join(prefix, path)
        full = os.path.join(top, relative)
        if os.path.realpath(full) != full or not os.path.lexists(
            os.path.join(full, ".git")
        ):
            continue
        try:
            keys = local_config(full, FILTER_CONFIG)
            named = _info_names_filter(full)
            nested = _submodule_configs(top, relative)
        except (GitBaseError, ReviewError):
            reasons.append(
                f"the config of submodule {relative} cannot be read, so its "
                "filters cannot be ruled out"
            )
            continue
        if keys:
            reasons.append(
                f"the config of submodule {relative} defines {', '.join(keys)}, {RUNS}"
            )
        if named:
            reasons.append(
                f"the info/attributes of submodule {relative} names a filter "
                f"or cannot be read, {RUNS}"
            )
        reasons.extend(nested)
    return reasons


def _assigns_filter(line: str) -> bool:
    fields = line.split()
    return (
        bool(fields)
        and not fields[0].startswith("#")
        and any(field.partition("=")[0] == "filter" for field in fields[1:])
    )


def _info_names_filter(path: str) -> bool:
    try:
        attributes = git_text(list(INFO_ATTRIBUTES), path).strip()
        fd = os.open(attributes, os.O_RDONLY | os.O_NONBLOCK)
        if not stat.S_ISREG(os.fstat(fd).st_mode):
            os.close(fd)
            return True
        with open(fd, encoding="utf-8", errors="replace") as handle:
            return any(_assigns_filter(line) for line in handle)
    except FileNotFoundError:
        return False
    except (OSError, ReviewError):
        return True


def unsafe_configs(top: str) -> list[str]:
    keys = local_config(top, FILTER_CONFIG)
    own = [f"the repository config defines {', '.join(keys)}, {RUNS}"] if keys else []
    if _info_names_filter(top):
        own.append(
            f"the repository's info/attributes names a filter or cannot be read, {RUNS}"
        )
    return own + _submodule_configs(os.path.realpath(top), "")
