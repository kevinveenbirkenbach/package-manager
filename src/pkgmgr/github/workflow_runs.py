from __future__ import annotations

import json
import re
import subprocess
from collections.abc import Callable
from dataclasses import asdict, dataclass
from typing import TypeVar

from pkgmgr.core.git.urls import without_secrets
from pkgmgr.core.text import visible

ACTION_REQUIRED = "action_required"

T = TypeVar("T")
Failures = list[tuple[str, str]]

_OWNER = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})")
_REPO_NAME = re.compile(r"[A-Za-z0-9._-]{1,100}")
_RUN_ID = re.compile(r"[0-9]{1,20}")
_UNARCHIVED = ".[] | select(.archived | not) | .full_name"


class WorkflowRunError(RuntimeError):
    pass


@dataclass(frozen=True)
class WorkflowRun:
    repo: str
    run_id: int
    workflow: str
    event: str
    branch: str | None
    pull_requests: tuple[int, ...]
    actor: str
    created_at: str
    url: str
    head_sha: str
    status: str
    conclusion: str | None

    @property
    def awaits_approval(self) -> bool:
        return ACTION_REQUIRED in (self.status, self.conclusion)

    @property
    def approve_command(self) -> str:
        return f"pkgmgr actions approve {self.repo} {self.run_id}"

    def as_dict(self) -> dict:
        data = asdict(self)
        data["pull_requests"] = list(self.pull_requests)
        data["approve_command"] = self.approve_command
        return data


def shown(value: object) -> str:
    """
    Args:
        value: a run field that GitHub may leave null or empty, and that the
            author of a fork may have chosen, such as a branch name.

    Returns:
        The value as visible text, ``-`` for null or empty.
    """
    return "-" if value in (None, "") else visible(str(value))


def validate_owner(owner: str) -> str:
    """
    Args:
        owner: GitHub login of a user or an organization.

    Returns:
        ``owner`` unchanged.

    Raises:
        WorkflowRunError: when ``owner`` is no valid GitHub login.
    """
    if not _OWNER.fullmatch(owner):
        raise WorkflowRunError(
            f"invalid owner {without_secrets(owner)!r}: expected a GitHub login"
        )
    return owner


def validate_repo(repo: str) -> str:
    """
    Args:
        repo: repository as OWNER/REPO.

    Returns:
        ``repo`` unchanged.

    Raises:
        WorkflowRunError: when ``repo`` has not the form OWNER/REPO.
    """
    owner, _, name = repo.partition("/")
    if (
        not _OWNER.fullmatch(owner)
        or not _REPO_NAME.fullmatch(name)
        or name in (".", "..")
    ):
        raise WorkflowRunError(
            f"invalid repository {without_secrets(repo)!r}: expected OWNER/REPO"
        )
    return repo


def validate_run_id(run_id: str) -> int:
    """
    Args:
        run_id: workflow run id as typed by the operator.

    Returns:
        The run id as an int.

    Raises:
        WorkflowRunError: when ``run_id`` holds anything but ASCII digits.
    """
    if not _RUN_ID.fullmatch(run_id):
        raise WorkflowRunError(f"invalid run id {run_id!r}: expected digits only")
    return int(run_id)


def _gh(args: list[str]) -> subprocess.CompletedProcess[str]:
    try:
        return subprocess.run(
            ["gh", *args], capture_output=True, text=True, check=False
        )
    except FileNotFoundError as exc:
        raise WorkflowRunError(
            "the GitHub CLI 'gh' is not installed or not on PATH"
        ) from exc


def _error_message(proc: subprocess.CompletedProcess[str]) -> str:
    detail = "; ".join(filter(None, map(str.strip, proc.stderr.splitlines())))
    if detail:
        return detail
    try:
        body = json.loads(proc.stdout)
    except ValueError:
        body = None
    if isinstance(body, dict) and body.get("message"):
        return str(body["message"])
    return f"gh exited with {proc.returncode} without a message"


def _gather(
    items: list[str], fetch: Callable[[str], list[T]]
) -> tuple[list[T], Failures]:
    found: list[T] = []
    errors: Failures = []
    for item in items:
        try:
            found.extend(fetch(item))
        except WorkflowRunError as exc:
            errors.append((item, str(exc)))
    return found, errors


def _api(args: list[str], endpoint: str) -> str:
    proc = _gh(["api", *args])
    if proc.returncode != 0:
        raise WorkflowRunError(f"gh api {endpoint}: {_error_message(proc)}")
    return proc.stdout


def _listed(endpoint: str) -> list[str]:
    proc = _gh(["api", "--paginate", endpoint, "--jq", _UNARCHIVED])
    if proc.returncode != 0:
        raise WorkflowRunError(f"{endpoint}: {_error_message(proc)}")
    return [line for line in proc.stdout.splitlines() if line.strip()]


def _is_login(owner: str) -> bool:
    login = _api(["user", "--jq", ".login"], "user")
    return login.strip().lower() == owner.lower()


def _org_repositories(owner: str) -> list[str]:
    return _listed(f"orgs/{owner}/repos?per_page=100")


def _user_repositories(owner: str) -> list[str]:
    if not _is_login(owner):
        return _listed(f"users/{owner}/repos?per_page=100")
    owned = _listed("user/repos?affiliation=owner&per_page=100")
    return [name for name in owned if name.partition("/")[0].lower() == owner.lower()]


def owner_repositories(owner: str) -> list[str]:
    """
    Args:
        owner: GitHub login of a user or an organization.

    Returns:
        Sorted OWNER/REPO names of its non-archived repositories that the gh
        login can see; of another user these are the public ones.

    Raises:
        WorkflowRunError: when neither the org nor the user listing works, or
            when the org listing fails otherwise than with a 404, since the user
            listing of an organization leaves its private repositories out.
    """
    validate_owner(owner)
    failures = []
    for listing in (_org_repositories, _user_repositories):
        try:
            return sorted(listing(owner))
        except WorkflowRunError as exc:
            failures.append(str(exc))
            if "HTTP 404" not in str(exc):
                break
    raise WorkflowRunError(
        f"cannot list the repositories of {owner}, name them with --repos: "
        f"{'; '.join(failures)}"
    )


def collect_repositories(owners: list[str]) -> tuple[list[str], Failures]:
    """
    Args:
        owners: GitHub logins; a failing one does not stop the rest.

    Returns:
        The repositories of all listable owners and one (owner, error)
        pair per owner whose listing failed.
    """
    return _gather(owners, owner_repositories)


def _open_pull_numbers(repo: str, head_sha: str) -> tuple[int, ...]:
    proc = _gh(
        [
            "api",
            f"repos/{repo}/commits/{head_sha}/pulls",
            "--jq",
            '.[] | select(.state == "open") | .number',
        ]
    )
    if proc.returncode != 0:
        return ()
    return tuple(int(line) for line in proc.stdout.split() if line.isdigit())


def _to_run(repo: str, raw: dict) -> WorkflowRun:
    numbers = tuple(pr["number"] for pr in raw["pull_requests"] or [])
    if not numbers and raw["event"].startswith("pull_request"):
        numbers = _open_pull_numbers(repo, raw["head_sha"])
    return WorkflowRun(
        repo=repo,
        run_id=int(raw["id"]),
        workflow=raw["name"],
        event=raw["event"],
        branch=raw["head_branch"],
        pull_requests=numbers,
        actor=raw["actor"]["login"],
        created_at=raw["created_at"],
        url=raw["html_url"],
        head_sha=raw["head_sha"],
        status=raw["status"],
        conclusion=raw["conclusion"],
    )


def pending_runs(repo: str) -> list[WorkflowRun]:
    """
    Args:
        repo: repository as OWNER/REPO.

    Returns:
        Its workflow runs that wait for a maintainer's approval.

    Raises:
        WorkflowRunError: on an invalid ``repo`` or a failed API call.
    """
    validate_repo(repo)
    endpoint = f"repos/{repo}/actions/runs?status={ACTION_REQUIRED}&per_page=100"
    output = _api(
        ["--paginate", endpoint, "--jq", ".workflow_runs[] | tojson"], endpoint
    )
    return [
        _to_run(repo, json.loads(line)) for line in output.splitlines() if line.strip()
    ]


def collect_pending(repos: list[str]) -> tuple[list[WorkflowRun], Failures]:
    """
    Args:
        repos: repositories as OWNER/REPO; a failing one does not stop the rest.

    Returns:
        The pending runs and one (repo, error) pair per failed repository.
    """
    return _gather(repos, pending_runs)


def get_run(repo: str, run_id: str) -> WorkflowRun:
    """
    Args:
        repo: repository as OWNER/REPO.
        run_id: workflow run id, digits only.

    Returns:
        The workflow run.

    Raises:
        WorkflowRunError: on invalid input or a failed API call.
    """
    validate_repo(repo)
    number = validate_run_id(run_id)
    endpoint = f"repos/{repo}/actions/runs/{number}"
    return _to_run(repo, json.loads(_api([endpoint], endpoint)))


def refusal(run: WorkflowRun) -> str:
    """
    Args:
        run: a run that does not wait for approval.

    Returns:
        Why the run cannot be approved here.
    """
    text = (
        f"run {run.run_id} in {run.repo} has status {shown(run.status)} "
        f"(conclusion {shown(run.conclusion)}), not {ACTION_REQUIRED}; "
        "nothing to approve"
    )
    if run.status == "waiting":
        text += (
            "; it waits on an environment protection rule, review that "
            f"deployment on {run.url}"
        )
    return text


def approve_run(run: WorkflowRun) -> None:
    """
    Args:
        run: the run to approve, as fetched by ``get_run``.

    Raises:
        WorkflowRunError: when the run does not wait for approval or the
            API call fails.
    """
    if not run.awaits_approval:
        raise WorkflowRunError(refusal(run))
    endpoint = f"repos/{run.repo}/actions/runs/{run.run_id}/approve"
    _api(["--method", "POST", endpoint], endpoint)
