import os
import sys
from typing import Any


def get_repo_dir(repositories_base_dir: str, repo: dict[str, Any]) -> str:
    """
    Build the local repository directory path from:
      repositories_base_dir/provider/account/repository

    Exits with code 3 and prints diagnostics if the input config is invalid.
    """
    # Base dir must be set and non-empty
    if not repositories_base_dir:
        print(
            "Error: repositories_base_dir is missing.\n"
            "The base directory for repositories seems not correctly configured.\n"
            "Please configure it correctly."
        )
        sys.exit(3)

    # Repo must be a dict-like object
    if not isinstance(repo, dict):
        print(
            f"Error: invalid repo object '{repo}'.\n"
            "The repository entry seems not correctly configured.\n"
            "Please configure it correctly."
        )
        sys.exit(3)

    base_dir = os.path.expanduser(str(repositories_base_dir))

    provider = repo.get("provider")
    account = repo.get("account")
    repository = repo.get("repository")

    missing = [
        k
        for k, v in [
            ("provider", provider),
            ("account", account),
            ("repository", repository),
        ]
        if not v
    ]
    if missing:
        print(
            "Error: repository entry is missing required keys.\n"
            f"Repository: {repo}\n"
            "Please configure it correctly."
        )
        for k in missing:
            print(f"Key '{k}' is missing.")
        sys.exit(3)

    return os.path.join(base_dir, str(provider), str(account), str(repository))


def warn_not_cloned(identifier: str, repo_dir: str) -> None:
    """
    Args:
        identifier: a selected repository that the command passes over.
        repo_dir: its directory, which is not there.
    """
    print(
        f"[WARN] {identifier} has no directory {repo_dir}. "
        f"`pkgmgr clone {identifier}` clones it.",
        file=sys.stderr,
    )


def resolve_repo_dir(repositories_base_dir: str, repo: dict[str, Any]) -> str:
    """
    Args:
        repositories_base_dir: base directory of repositories without a
            `directory` setting.
        repo: the repository's config entry.

    Returns:
        An absolute path: the entry's `directory` with `~` expanded, else what
        get_repo_dir returns. A relative setting counts from the current
        directory.

    Raises:
        SystemExit: code 3, from get_repo_dir, when the entry has no
            `directory` and the base directory or a key is missing.
    """
    directory = repo.get("directory")
    if directory:
        return os.path.abspath(os.path.expanduser(str(directory)))
    return os.path.abspath(get_repo_dir(repositories_base_dir, repo))
