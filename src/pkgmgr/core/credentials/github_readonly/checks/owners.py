from __future__ import annotations

from ..gh import child_env
from ..paths import (
    operator_dir,
    owner_dir,
    repo_owner,
    store_root,
    stored_owners,
    stored_token,
)
from ..readonly_proof import listed_repo, readonly_proof
from ..report import Report
from .local import check_environment, check_modes
from .login import (
    check_expiry,
    check_login,
    check_operator,
    check_served,
    check_shadow,
)
from .repos import check_repo

WARN_DAYS = 14
COMMAND = "pkgmgr credentials github-readonly"


def _owner_repos(token: str, owner: str, repos: list[str], probed: str) -> list[str]:
    given = [repo for repo in repos if repo_owner(repo) == owner]
    if given:
        return given
    if probed:
        return [probed]
    repo, _ = listed_repo(token, owner)
    return [repo] if repo else []


def check_owner(
    report: Report, owner: str, operator: str, repos: list[str], warn_days: int
) -> None:
    """
    Args:
        report: the report receiving the lines.
        owner: the lower-cased owner login.
        operator: the operator's token, empty when unknown.
        repos: the OWNER/REPO names given by the operator.
        warn_days: warn when the token expires within this many days.
    """
    config_dir = owner_dir(owner)
    if not stored_token(config_dir):
        report.check(
            False,
            f"{owner}: no well-formed token stored in {config_dir}: run "
            f"{COMMAND} setup --owner {owner}",
        )
        return
    check_modes(report, config_dir)
    token = check_served(report, owner, config_dir, operator)
    check_shadow(report, owner, config_dir, token)
    headers = check_login(report, f"{owner}: the read-only", child_env(config_dir))
    if headers is None:
        return
    check_expiry(report, owner, headers, warn_days)
    proof = readonly_proof(token, owner, repos)
    report.check(not proof.problem, f"{owner}: {proof.problem or proof.summary}")
    targets = _owner_repos(token, owner, repos, proof.repo)
    if not targets:
        report.check(False, f"{owner}: no repository to check, give --repos")
    for repo in targets:
        check_repo(report, config_dir, token, repo)


def run_check(owners: list[str], repos: list[str], warn_days: int) -> int:
    """
    Args:
        owners: the lower-cased owner logins to check, [] for every stored
            one.
        repos: the OWNER/REPO names whose read access to prove; their
            owners are checked too.
        warn_days: warn when a token expires within this many days.

    Returns:
        0 when every check passed (WARN lines allowed), else 1.
    """
    report = Report()
    check_environment(report)
    operator = check_operator(report, operator_dir())
    targets = sorted(set(owners or stored_owners()) | {repo_owner(r) for r in repos})
    if not targets:
        report.check(
            False,
            f"no token stored under {store_root()}: run {COMMAND} setup --owner OWNER",
        )
    for owner in targets:
        check_owner(report, owner, operator, repos, warn_days)
    if report.fails:
        report.line("FAIL", f"{report.fails} check(s) failed")
        return 1
    report.line("WARN" if report.warns else "OK", f"ready, {report.warns} warning(s)")
    return 0
