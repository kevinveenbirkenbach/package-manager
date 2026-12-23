import sys


def _full_id(repo: dict) -> str:
    return f"{repo.get('provider')}/{repo.get('account')}/{repo.get('repository')}"


def _find(ident: str, all_repos: list[dict]) -> list[dict]:
    exact = [repo for repo in all_repos if ident == _full_id(repo)]
    return exact or [
        repo
        for repo in all_repos
        if ident and ident in (repo.get("alias"), repo.get("repository"))
    ]


def _problem(ident: str, matches: list[dict]) -> str:
    """
    Args:
        ident: The identifier as the user gave it.
        matches: The entries it matches.

    Returns:
        Why they are not one repository, "" if they are.
    """
    full_ids = list(dict.fromkeys(_full_id(repo) for repo in matches))
    if not full_ids:
        return f"Identifier '{ident}' did not match any repository in config."
    if len(full_ids) > 1:
        return (
            f"Identifier '{ident}' matches several repositories: "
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
