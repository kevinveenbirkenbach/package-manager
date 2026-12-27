import sys
from collections.abc import Callable

from pkgmgr.core.git.urls import is_address, shown

from .identifier import full_identifier


def _found(
    ident: str, all_repos: list[dict], alike: Callable[[str], str]
) -> list[dict]:
    """
    Args:
        ident: The identifier as the user gave it.
        all_repos: Every configured repository.
        alike: What two spellings have in common when they are the same.

    Returns:
        The entries with that full identifier, else those with that alias or name.
    """
    wanted = alike(ident)
    exact = [repo for repo in all_repos if wanted == alike(full_identifier(repo))]
    if exact or not ident:
        return exact
    names = ((repo, repo.get("alias"), repo.get("repository")) for repo in all_repos)
    return [
        repo
        for repo, *called in names
        if wanted in [alike(str(name)) for name in called if name]
    ]


def _find(ident: str, all_repos: list[dict]) -> list[dict]:
    """
    Args:
        ident: The identifier as the user gave it.
        all_repos: Every configured repository.

    Returns:
        The entries it names, spelled the same, else in capital and small letters
        alike: another config file may spell an entry in its own way.
    """
    return _found(ident, all_repos, str) or _found(ident, all_repos, str.casefold)


def _problem(ident: str, matches: list[dict]) -> str:
    """
    Args:
        ident: The identifier as the user gave it.
        matches: The entries it matches.

    Returns:
        Why they are not one repository, "" if they are.
    """
    full_ids = list(dict.fromkeys(full_identifier(repo) for repo in matches))
    if not full_ids and is_address(ident):
        return (
            f"'{shown(ident)}' is an address, and only `clone` and `config add` take "
            "one. Fetch the repository with `pkgmgr clone ADDRESS`, look at it, and "
            "then run `pkgmgr install NAME`."
        )
    if not full_ids:
        return f"Identifier '{shown(ident)}' did not match any repository in config."
    if len(full_ids) > 1:
        return (
            f"Identifier '{shown(ident)}' matches several repositories: "
            f"{', '.join(full_ids)}. Use one of these full identifiers."
        )
    return ""


def resolve_repos(identifiers: [], all_repos: []):
    """
    Given a list of identifier strings, return a list of repository configs.
    The identifier can be:
      - the full identifier "provider/account/repository"
      - the repository name
      - the alias (if defined)

    Raises:
        SystemExit: With code 2 if an identifier matches no repository or more
            than one; stderr names every such identifier.
    """
    found = [(ident, _find(ident, all_repos)) for ident in identifiers]
    problems = [_problem(ident, matches) for ident, matches in found]
    if any(problems):
        print(*filter(None, problems), sep="\n", file=sys.stderr)
        print(
            "Nothing was done. Run 'pkgmgr list --all' to see the configured "
            "repositories.",
            file=sys.stderr,
        )
        sys.exit(2)
    return [repo for _ident, matches in found for repo in matches]
