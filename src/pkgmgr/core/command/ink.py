from __future__ import annotations

import os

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


def _link_alias(alias_name: str, link_path: str, command: str, quiet: bool) -> None:
    alias_link_path = os.path.join(os.path.dirname(link_path), alias_name)
    if os.path.abspath(alias_link_path) in (
        os.path.abspath(link_path),
        os.path.abspath(command),
    ):
        if not quiet:
            print(f"Alias '{alias_name}' already is the command. Skipping its link.")
        return

    try:
        if os.path.exists(alias_link_path) or os.path.islink(alias_link_path):
            os.remove(alias_link_path)
        os.symlink(link_path, alias_link_path)
        if not quiet:
            print(f"Alias '{alias_name}' created → {os.path.basename(link_path)}")
    except OSError as e:
        if not quiet:
            print(f"Error creating alias '{alias_name}': {e}")


def create_ink(
    repo,
    repositories_base_dir,
    bin_dir,
    all_repos,
    quiet: bool = False,
    preview: bool = False,
) -> None:
    """
    Create a symlink for the repository's command.

    Important:
    This function is intentionally kept *simple*. All decision logic for
    choosing the command lives inside resolve_command_for_repo().

    Behavior:
      - If repo["command"] is defined → create a symlink to it, named like the
        repository, or like its alias if other repositories share the name.
      - If repo["command"] is missing or None → do NOT create a link.

    Safety:
      - If the resolved command path is identical to the final link target,
        we skip symlink creation to avoid self-referential symlinks that
        would break shell resolution ("too many levels of symbolic links").
    """

    repo_identifier = get_repo_identifier(repo, all_repos)
    repo_dir = resolve_repo_dir(repositories_base_dir, repo)

    command = repo.get("command")
    if not command:
        if not quiet:
            print(f"No command resolved for '{repo_identifier}'. Skipping link.")
        return

    link_name = _link_name(repo, repo_identifier)
    if not link_name:
        if not quiet:
            print(
                f"No link created: '{repo_identifier}' can only be linked under an "
                "alias. Add 'alias: <short name>' to its config entry and install it "
                "again."
            )
        return

    link_path = os.path.join(bin_dir, link_name)

    # ------------------------------------------------------------------
    # Safety guard: avoid self-referential symlinks
    #
    # Example of a broken situation we must avoid:
    #   - command        = ~/.local/bin/package-manager
    #   - link_path      = ~/.local/bin/package-manager
    #   - create_ink() removes the real binary and creates a symlink
    #     pointing to itself → zsh: too many levels of symbolic links
    #
    # If the resolved command already lives exactly at the target path,
    # we treat it as "already installed" and skip any modification.
    # ------------------------------------------------------------------
    if os.path.abspath(command) == os.path.abspath(link_path):
        if not quiet:
            print(
                f"[pkgmgr] Command for '{repo_identifier}' already lives at "
                f"'{link_path}'. Skipping symlink creation to avoid a "
                "self-referential link."
            )
        return

    if preview:
        print(f"[Preview] Would link {link_path} → {command}")
        return

    # Mark local repo scripts as executable if needed
    try:
        if os.path.realpath(command).startswith(os.path.realpath(repo_dir) + os.sep):
            os.chmod(command, 0o700)
    except OSError as e:
        if not quiet:
            print(f"Failed to set permissions on '{command}': {e}")

    # Create bin directory
    os.makedirs(bin_dir, exist_ok=True)

    # Remove existing
    if os.path.exists(link_path) or os.path.islink(link_path):
        os.remove(link_path)

    # Create the link
    os.symlink(command, link_path)

    if not quiet:
        print(f"Symlink created: {link_path} → {command}")

    # ------------------------------------------------------------
    # Optional alias support (same as before)
    # ------------------------------------------------------------
    alias_name = repo.get("alias")
    if alias_name:
        _link_alias(alias_name, link_path, command, quiet)
