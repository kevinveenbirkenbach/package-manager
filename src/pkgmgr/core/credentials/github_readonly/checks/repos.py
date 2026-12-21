from __future__ import annotations

from pathlib import Path

from ..direct_probe import DENIED, request
from ..gh import api
from ..report import Report

RUNS_PROBED = 5
JOBS_PER_RUN = 30
ARTIFACTS_PROBED = 30
READABLE = (200, 302)
REMEDY = (
    "use a fine-grained PAT with Actions: read; a classic token without scopes "
    "cannot download it"
)


def _entries(body: dict, key: str) -> list[dict] | None:
    """
    Returns:
        The list of objects under key, None when body holds no such list
        or one of its objects lacks an integer id.
    """
    entries = body.get(key)
    if not isinstance(entries, list):
        return None
    if not all(isinstance(entry, dict) and _id(entry) for entry in entries):
        return None
    return entries


def _id(entry: dict) -> str:
    value = entry.get("id")
    return str(value) if type(value) is int else ""


def _listing(config_dir: Path, path: str, key: str) -> tuple[int, str, list[dict]]:
    """
    Returns:
        The HTTP status of GET path, why it gave no list of objects with
        ids under key (empty when it did), and that list.
    """
    status, _, body = api(config_dir, "GET", path)
    if status != 200:
        return status, f"HTTP {status}", []
    entries = _entries(body, key)
    if entries is None:
        return status, f"HTTP 200 without a list of objects with ids in '{key}'", []
    return status, "", entries


def newest_job(config_dir: Path, repo: str) -> tuple[str, str]:
    """
    Args:
        config_dir: the owner's gh config dir.
        repo: the repository as OWNER/REPO.

    Returns:
        Why the run listing or a job listing answered unusably (empty when
        none did; a job listing without HTTP 200 is skipped) and the id of
        the newest finished, not skipped job among the newest completed
        runs ("" when none).
    """
    runs_path = f"/repos/{repo}/actions/runs?status=completed&per_page={RUNS_PROBED}"
    _, problem, runs = _listing(config_dir, runs_path, "workflow_runs")
    if problem:
        return problem, ""
    for run in runs:
        jobs_path = (
            f"/repos/{repo}/actions/runs/{_id(run)}/jobs?per_page={JOBS_PER_RUN}"
        )
        status, unusable, jobs = _listing(config_dir, jobs_path, "jobs")
        if status == 200 and unusable:
            return f"jobs of run {_id(run)}: {unusable}", ""
        for job in jobs:
            if job.get("status") == "completed" and job.get("conclusion") != "skipped":
                return "", _id(job)
    return "", ""


def newest_artifact(config_dir: Path, repo: str) -> tuple[str, str]:
    """
    Args:
        config_dir: the owner's gh config dir.
        repo: the repository as OWNER/REPO.

    Returns:
        Why the artifact listing failed (empty when it did not) and the id
        of the newest artifact that has not expired ("" when none).
    """
    path = f"/repos/{repo}/actions/artifacts?per_page={ARTIFACTS_PROBED}"
    _, problem, artifacts = _listing(config_dir, path, "artifacts")
    for artifact in artifacts:
        if not artifact.get("expired"):
            return "", _id(artifact)
    return problem, ""


def check_download(report: Report, token: str, label: str, path: str) -> None:
    """
    Args:
        report: the report receiving the line.
        token: the stored token, sent by direct HTTPS only.
        label: what is downloaded, for the line.
        path: the API path whose redirect (not followed) or body proves read.
    """
    answer = request(token, "GET", path)
    remedy = f": {REMEDY}" if answer.status == DENIED else ""
    report.check(
        answer.status in READABLE,
        f"{label}: {answer.describe()} (302 or 200 is readable){remedy}",
    )


def check_repo(report: Report, config_dir: Path, token: str, repo: str) -> None:
    """
    Args:
        report: the report receiving the lines.
        config_dir: the owner's gh config dir.
        token: the token its hosts.yml holds.
        repo: the repository as OWNER/REPO.
    """
    status, _, _ = api(config_dir, "GET", f"/repos/{repo}")
    report.check(status == 200, f"read {repo}: HTTP {status}")
    problem, job = newest_job(config_dir, repo)
    if problem:
        report.check(False, f"list {repo} workflow runs: {problem}")
    elif not job:
        report.line(
            "WARN",
            f"{repo}: no finished job in its {RUNS_PROBED} newest completed runs, "
            "log access unproven",
        )
    else:
        logs = f"/repos/{repo}/actions/jobs/{job}/logs"
        check_download(report, token, f"{repo} job {job} log download", logs)
    problem, artifact = newest_artifact(config_dir, repo)
    if problem:
        report.check(False, f"list {repo} artifacts: {problem}")
    elif not artifact:
        report.line("WARN", f"{repo}: no artifact to probe, artifact download unproven")
    else:
        archive = f"/repos/{repo}/actions/artifacts/{artifact}/zip"
        check_download(report, token, f"{repo} artifact {artifact} download", archive)
