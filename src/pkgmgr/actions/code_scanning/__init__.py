"""Download GitHub code scanning results via the ``gh`` CLI.

Fetches all code scanning alerts (and the analysis metadata) for a
repository and writes them, plus a readable digest, into a timestamped
directory so they can be read and analysed offline. Authentication is
delegated to ``gh`` (credentials from its keyring/login).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from pkgmgr.core.lock import write_atomic
from pkgmgr.github.workflow_runs import WorkflowRunError, validate_repo


class CodeScanningError(RuntimeError):
    """Raised when code scanning results cannot be downloaded."""


@dataclass
class CodeScanningResult:
    repo: str
    output_dir: str
    alert_count: int
    files: list[str] = field(default_factory=list)


def _gh(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["gh", *args], capture_output=True, text=True, check=False)


def _resolve_repo(repo: str | None) -> str:
    if repo:
        try:
            return validate_repo(repo)
        except WorkflowRunError as exc:
            raise CodeScanningError(str(exc)) from exc
    proc = _gh(["repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"])
    name = proc.stdout.strip()
    if proc.returncode != 0 or not name:
        raise CodeScanningError(
            "could not resolve the current repository; run inside a GitHub "
            "repo or pass --repo OWNER/REPO "
            f"({proc.stderr.strip()})"
        )
    return name


def _fetch_json(endpoint: str, params: list[str] | None = None) -> Any:
    args = ["api", endpoint, "--method", "GET", "--paginate"]
    for param in params or []:
        args += ["-f", param]
    proc = _gh(args)
    if proc.returncode != 0:
        raise CodeScanningError(
            f"gh api {endpoint} failed: {proc.stderr.strip() or 'unknown error'}"
        )
    body = proc.stdout.strip()
    return json.loads(body) if body else []


def _alert_row(alert: dict) -> str:
    rule = alert.get("rule") or {}
    instance = alert.get("most_recent_instance") or {}
    location = instance.get("location") or {}
    message = (instance.get("message") or {}).get("text", "").strip().replace("\n", " ")
    severity = rule.get("security_severity_level") or rule.get("severity") or "unknown"
    path = location.get("path", "?")
    line = location.get("start_line", "?")
    state = alert.get("state", "?")
    rule_id = rule.get("id", "?")
    return f"- [{severity}] {rule_id} — {path}:{line} ({state})\n  {message}"


def _build_summary(repo: str, generated_at: str, alerts: list[dict]) -> str:
    by_severity: Counter = Counter()
    by_state: Counter = Counter()
    by_rule: Counter = Counter()
    for alert in alerts:
        rule = alert.get("rule") or {}
        by_severity[
            rule.get("security_severity_level") or rule.get("severity") or "unknown"
        ] += 1
        by_state[alert.get("state", "unknown")] += 1
        by_rule[rule.get("id", "unknown")] += 1

    lines = [
        f"# Code scanning summary — {repo}",
        "",
        f"- Generated: {generated_at}",
        f"- Total alerts: {len(alerts)}",
        "",
        "## By severity",
        "",
    ]
    lines += [f"- {sev}: {count}" for sev, count in by_severity.most_common()] or [
        "- none"
    ]
    lines += ["", "## By state", ""]
    lines += [f"- {state}: {count}" for state, count in by_state.most_common()] or [
        "- none"
    ]
    lines += ["", "## By rule", ""]
    lines += [f"- {rule}: {count}" for rule, count in by_rule.most_common()] or [
        "- none"
    ]
    lines += ["", "## Alerts", ""]
    lines += [_alert_row(alert) for alert in alerts] or ["- none"]
    return "\n".join(lines) + "\n"


def _write(path: str, content: str) -> None:
    """
    Args:
        path: a file of the report.
        content: its complete text, which only the owner can read.

    Raises:
        CodeScanningError: the file cannot be written; it names path.
    """
    try:
        write_atomic(path, content, mode=0o600)
    except OSError as exc:
        reason = exc.strerror or exc
        raise CodeScanningError(f"cannot write {path}: {reason}") from exc


def download_code_scanning(
    repo: str | None = None,
    output_dir: str | None = None,
    state: str | None = None,
) -> CodeScanningResult:
    if not shutil.which("gh"):
        raise CodeScanningError("the GitHub CLI 'gh' is not installed or not on PATH")

    repo = _resolve_repo(repo)
    repo_name = repo.rstrip("/").split("/")[-1]

    if output_dir is None:
        timestamp = datetime.now(UTC).strftime("%Y%m%d%H%M%S")
        try:
            output_dir = tempfile.mkdtemp(
                prefix=f"{repo_name}-code-scanner-{timestamp}-"
            )
        except OSError as exc:
            raise CodeScanningError(
                f"cannot make a directory for the output (check TMPDIR): {exc}"
            ) from exc
    output_dir = os.path.abspath(os.path.expanduser(output_dir))
    os.makedirs(output_dir, exist_ok=True)
    generated_at = datetime.now(UTC).isoformat(timespec="seconds")

    alerts = _fetch_json(
        f"repos/{repo}/code-scanning/alerts",
        params=[f"state={state}"] if state else None,
    )

    names = ("alerts.json", "summary.md", "analyses.json")
    files = [os.path.join(output_dir, name) for name in names]
    alerts_file, summary_file, analyses_file = files
    _write(alerts_file, json.dumps(alerts, indent=2, ensure_ascii=False) + "\n")
    _write(summary_file, _build_summary(repo, generated_at, alerts))

    try:
        analyses = _fetch_json(f"repos/{repo}/code-scanning/analyses")
    except CodeScanningError as exc:
        _write(analyses_file, json.dumps({"error": str(exc)}, indent=2) + "\n")
        raise CodeScanningError(f"{exc}; the alerts are in {output_dir}") from exc
    _write(analyses_file, json.dumps(analyses, indent=2, ensure_ascii=False) + "\n")

    return CodeScanningResult(
        repo=repo,
        output_dir=output_dir,
        alert_count=len(alerts),
        files=files,
    )
