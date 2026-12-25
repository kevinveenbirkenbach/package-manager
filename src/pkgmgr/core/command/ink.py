from __future__ import annotations

import os
import sys
from functools import cache

from pkgmgr.core.command.resolve import command_names
from pkgmgr.core.repository.dir import resolve_repo_dir
from pkgmgr.core.repository.identifier import get_repo_identifier

REPO_KEYS = ("provider", "account", "repository")


def own_venv(identifier: str) -> str:
    return os.path.expanduser(f"~/.venvs/{identifier}")


def _place(path: str) -> str:
    folder, name = os.path.split(os.path.abspath(path))
    return os.path.join(os.path.realpath(folder), name)


def _holder(target: str, repositories_base_dir: str, all_repos) -> str | None:
    directories = {
        os.path.realpath(resolve_repo_dir(repositories_base_dir, repo)): repo
        for repo in all_repos
        if repo.get("directory") or all(map(repo.get, REPO_KEYS))
    }
    holding = [path for path in directories if target.startswith(path + os.sep)]
    if not holding:
        return None
    return str(get_repo_identifier(directories[max(holding, key=len)], all_repos))


def _is_command(target: str, repo, repositories_base_dir: str, all_repos) -> bool:
    """
    Args:
        target: where a link points, as _place returns it.
        repo: the repository.
        repositories_base_dir: base directory of repositories without a
            `directory` setting.
        all_repos: every configured repository.

    Returns:
        Whether create_ink can have linked repo to it: its `command`, or a
        program with one of its names on the PATH, in the Nix profile or in the
        virtual environment pkgmgr installs it into. Programs of the system are
        never linked.
    """
    if repo.get("command") and target == _place(repo["command"]):
        return True
    identifier = str(get_repo_identifier(repo, all_repos))
    names = command_names(
        repo, identifier, resolve_repo_dir(repositories_base_dir, repo)
    )
    homes = (os.path.expanduser("~/.nix-profile"), own_venv(identifier))
    folders = [*os.get_exec_path(), *(os.path.join(home, "bin") for home in homes)]
    places = {_place(os.path.join(f, name)) for f in folders if f for name in names}
    return target in places and not target.startswith("/usr/")


def _is_own(link: str, repo, repositories_base_dir: str, all_repos) -> bool:
    """
    Args:
        link: an existing symbolic link in the directory create_ink links into.
        repo: the repository whose identifier or alias it carries.
        repositories_base_dir: base directory of repositories without a
            `directory` setting.
        all_repos: every configured repository.

    Returns:
        Whether it is repo's link and not another one of the same name. It
        belongs to the repository whose identifier link it points at, else to
        the one whose identifier it carries, else to the one whose directory it
        points into. A target outside of these must be missing, or one that
        create_ink can have chosen.
    """
    folder = os.path.dirname(link)
    target = _place(os.path.join(folder, os.readlink(link)))
    identifier = str(get_repo_identifier(repo, all_repos))
    names = [str(get_repo_identifier(entry, all_repos)) for entry in all_repos]
    links = {_place(os.path.join(folder, name)): name for name in names}
    pointed = links.get(target)
    holder = _holder(target, repositories_base_dir, all_repos)
    if (pointed or links.get(_place(link)) or holder) not in (None, identifier):
        return False
    return (
        identifier in (pointed, holder)
        or not os.path.exists(link)
        or _is_command(target, repo, repositories_base_dir, all_repos)
    )


def repo_links(
    repo, repositories_base_dir, bin_dir, all_repos
) -> tuple[list[str], dict[str, str]]:
    """
    Args:
        repo: the repository create_ink linked.
        repositories_base_dir: base directory of repositories without a
            `directory` setting.
        bin_dir: the directory create_ink links into.
        all_repos: every configured repository.

    Returns:
        The symbolic links in bin_dir that carry repo's identifier or alias,
        dangling ones included: those create_ink made for it, and with their
        targets those of another repository and those nothing shows it made.
    """
    identifier = str(get_repo_identifier(repo, all_repos))
    names = dict.fromkeys([identifier, str(repo.get("alias") or identifier)])
    own: list[str] = []
    others: dict[str, str] = {}
    for link in (os.path.join(os.path.expanduser(bin_dir), name) for name in names):
        if not os.path.islink(link):
            continue
        if _is_own(link, repo, repositories_base_dir, all_repos):
            own.append(link)
        else:
            others[link] = os.readlink(link)
    return own, others


def _link_name(repo, repo_identifier: str) -> str:
    """
    Args:
        repo: Config entry of the repository.
        repo_identifier: Its name, or its full identifier if others share the name.

    Returns:
        The file name of its link, "" if it needs an alias first.
    """
    name = repo_identifier
    if "/" in name:
        name = repo.get("alias") or ""
    return "" if "/" in name else name


def venv_link(repo, repo_identifier: str, bin_dir: str) -> str | None:
    """
    Args:
        repo: Config entry of the repository.
        repo_identifier: Its name, or its full identifier if others share the name.
        bin_dir: the directory create_ink links into.

    Returns:
        Its link, if that leads into its own virtual environment. pip fills
        this one when no better hook installed the repository, so the link must
        neither hold these hooks back nor hide what they install.
    """
    link = os.path.join(bin_dir, _link_name(repo, repo_identifier))
    programs = os.path.join(own_venv(repo_identifier), "bin")
    if os.path.islink(link) and os.path.dirname(os.readlink(link)) == programs:
        return link
    return None


@cache
def _warn_once(message: str) -> None:
    print(message, file=sys.stderr)


def _same_place(path: str, other: str) -> bool:
    """
    Args:
        path: a file or link.
        other: another one.

    Returns:
        Whether both are the same entry of the same folder, whatever links lead
        to this folder.
    """
    folder, name = os.path.split(os.path.abspath(path))
    other_folder, other_name = os.path.split(os.path.abspath(other))
    return name == other_name and os.path.realpath(folder) == os.path.realpath(
        other_folder
    )


def _is_taken(place: str, repo_identifier: str) -> bool:
    """
    Args:
        place: where a link of the repository goes.
        repo_identifier: Its name, or its full identifier if others share the name.

    Returns:
        Whether a file or folder lies there. It stays, and stderr names it.
    """
    if os.path.islink(place) or not os.path.exists(place):
        return False
    _warn_once(
        f"[WARN] '{place}' is not a link, so it stays, and {repo_identifier} got no "
        "link there. Move or rename it, then run "
        f"'pkgmgr install {repo_identifier}' again."
    )
    return True


def _alias_place(
    repo, repo_identifier: str, link_path: str, command: str, quiet: bool
) -> str | None:
    """
    Args:
        repo: config entry of the repository.
        repo_identifier: its name, or its full identifier if others share the name.
        link_path: the place of its link.
        command: the target of this link.
        quiet: whether to print nothing about an alias that needs no link.

    Returns:
        Where the link of its alias goes, or None without an alias, when the
        alias already is the command, and when something else lies there.
    """
    alias_name = repo.get("alias")
    if not alias_name:
        return None
    alias_link_path = os.path.join(os.path.dirname(link_path), alias_name)
    if _same_place(alias_link_path, link_path) or _same_place(alias_link_path, command):
        if not quiet:
            print(f"Alias '{alias_name}' already is the command. Skipping its link.")
        return None
    return None if _is_taken(alias_link_path, repo_identifier) else alias_link_path


def _set_link(place: str, target: str) -> None:
    if os.path.islink(place):
        os.remove(place)
    os.symlink(target, place)


def _link_alias(alias_link_path: str, link_path: str, quiet: bool) -> None:
    alias_name = os.path.basename(alias_link_path)
    try:
        _set_link(alias_link_path, link_path)
        if not quiet:
            print(f"Alias '{alias_name}' created → {os.path.basename(link_path)}")
    except OSError as e:
        if not quiet:
            print(f"Error creating alias '{alias_name}': {e}")


def _why_no_link(
    command: str | None, link_name: str, repo_identifier: str
) -> str | None:
    """
    Args:
        command: the command of the repository, or None without one.
        link_name: the file name of its link, "" if it needs an alias first.
        repo_identifier: its name, or its full identifier if others share the name.

    Returns:
        Why there is nothing to link, or None.
    """
    if not command:
        return f"No command resolved for '{repo_identifier}'. Skipping link."
    if not link_name:
        return (
            f"No link created: '{repo_identifier}' can only be linked under an "
            "alias. Add 'alias: <short name>' to its config entry and install it "
            "again."
        )
    return None


def _keep_command(
    repo, repo_identifier: str, link_path: str, quiet: bool, preview: bool
) -> None:
    """
    Args:
        repo: config entry of a repository whose command lies at link_path.
        repo_identifier: its name, or its full identifier if others share the name.
        link_path: the place of its link, which stays: linked to itself it would
            be gone. A missing alias is added, unless a program lies there.
        quiet: whether to print no progress.
        preview: whether to name the alias only.
    """
    if not quiet:
        print(
            f"[pkgmgr] Command for '{repo_identifier}' already lives at "
            f"'{link_path}'. Skipping symlink creation to avoid a "
            "self-referential link."
        )
    alias_name = repo.get("alias")
    if not alias_name or not os.path.islink(link_path):
        return
    alias_link_path = os.path.join(os.path.dirname(link_path), alias_name)
    if _is_taken(alias_link_path, repo_identifier) or os.path.lexists(alias_link_path):
        return
    if preview:
        print(f"[Preview] Would link {alias_link_path} → {link_path}")
        return
    _link_alias(alias_link_path, link_path, quiet)


def _make_executable(command: str, repo_dir: str, quiet: bool) -> None:
    try:
        if os.path.realpath(command).startswith(os.path.realpath(repo_dir) + os.sep):
            os.chmod(command, 0o700)
    except OSError as e:
        if not quiet:
            print(f"Failed to set permissions on '{command}': {e}")


def create_ink(
    repo,
    repositories_base_dir,
    bin_dir,
    all_repos,
    quiet: bool = False,
    preview: bool = False,
) -> None:
    """
    Args:
        repo: config entry of the repository; without a `command` it gets no link.
        repositories_base_dir: base directory of repositories without a
            `directory` setting.
        bin_dir: the directory of the link, which is named like the repository, or
            like its alias if others share the name.
        all_repos: every configured repository.
        quiet: print no progress. A file in the way and a preview are still named.
        preview: only print what would be linked.
    """
    repo_identifier = get_repo_identifier(repo, all_repos)
    repo_dir = resolve_repo_dir(repositories_base_dir, repo)

    command = repo.get("command")
    link_name = _link_name(repo, repo_identifier)
    obstacle = _why_no_link(command, link_name, repo_identifier)
    if obstacle:
        if not quiet:
            print(obstacle)
        return

    link_path = os.path.join(bin_dir, link_name)
    if _same_place(command, link_path):
        _keep_command(repo, repo_identifier, link_path, quiet, preview)
        return
    if _is_taken(link_path, repo_identifier):
        return

    if preview:
        print(f"[Preview] Would link {link_path} → {command}")
        _alias_place(repo, repo_identifier, link_path, command, quiet)
        return

    _make_executable(command, repo_dir, quiet)

    os.makedirs(bin_dir, exist_ok=True)

    _set_link(link_path, command)

    if not quiet:
        print(f"Symlink created: {link_path} → {command}")

    alias_link_path = _alias_place(repo, repo_identifier, link_path, command, quiet)
    if alias_link_path:
        _link_alias(alias_link_path, link_path, quiet)
