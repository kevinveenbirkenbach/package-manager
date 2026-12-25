from __future__ import annotations

import contextlib
import os
import shlex
import shutil

from pkgmgr.core.version.installed import NixRunner

from .profile import NixProfileEntry
from .profile.matcher import entry_from_other_flake
from .profile.normalizer import normalize_elements
from .profile.parser import parse_profile_list_json


def _installed_from(repo_dir: str, run_nix: NixRunner) -> list[NixProfileEntry]:
    """
    Args:
        repo_dir: the directory of a repository.
        run_nix: runs the nix command.

    Returns:
        The entries of the Nix profile that came from it; none without nix, or
        when nix cannot list the profile.
    """
    if shutil.which("nix") is None:
        return []
    entries: list[NixProfileEntry] = []
    with contextlib.suppress(SystemExit, AttributeError, UnicodeDecodeError):
        code, listed, _ = run_nix(("nix", "profile", "list", "--json"))
        if code == 0:
            entries = normalize_elements(parse_profile_list_json(listed))
    return [
        entry
        for entry in entries
        if entry.origin and not entry_from_other_flake(entry, repo_dir)
    ]


def _stable_name(entry: NixProfileEntry) -> str:
    """
    Args:
        entry: a package in the profile.

    Returns:
        What `nix profile remove` finds it by. A nix before 2.20 counts the
        packages anew after each removal, so a store path replaces its number.
    """
    if entry.key.isdigit() and entry.store_paths:
        return entry.store_paths[0]
    return entry.key


def report_without_checkout(identifier: str, repo_dir: str, run_nix: NixRunner) -> bool:
    """
    Args:
        identifier: a selected repository.
        repo_dir: its directory, which is gone.
        run_nix: runs the nix command.

    Returns:
        Whether the Nix profile still holds what was installed from there. The
        output then names each package and what can be done.
    """
    entries = _installed_from(repo_dir, run_nix)
    for entry in entries:
        names = (os.path.basename(path).partition("-")[2] for path in entry.store_paths)
        print(
            f"{identifier} is still installed in the Nix profile: {', '.join(names)} "
            f"from {entry.origin}, but its checkout is gone. The package stays: 'nix "
            f"profile remove {shlex.quote(_stable_name(entry))}' removes it, 'pkgmgr "
            f"clone {identifier}' brings the checkout back once its server answers."
        )
    return bool(entries)
