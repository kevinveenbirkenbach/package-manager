from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pkgmgr.core.credentials.github_readonly.checks.repos import (
    ARTIFACTS_PROBED,
    JOBS_PER_RUN,
    RUNS_PROBED,
)
from pkgmgr.core.credentials.github_readonly.readonly_proof import PER_PAGE
from pkgmgr.core.credentials.github_readonly.write_probes import (
    PAT_DENIED,
    WRITE_PROBES,
    WriteProbe,
    probes,
)

REPO_ROOT = Path(__file__).resolve().parents[6]
SRC = REPO_ROOT / "src"
SUPPORT = REPO_ROOT / "tests" / "support" / "github_readonly"
FAKE = SUPPORT / "fake_gh.py"
LAUNCHER = SUPPORT / "launcher.py"
AGENT = "github_pat_" + "A" * 40
CLASSIC = "ghp_" + "C" * 36
OPERATOR = "gho_" + "B" * 36
OWNER = "octo"
REPO = f"{OWNER}/demo"
JOB = 77
ARTIFACT = 55
RUN = 9
LINE_LEVELS = ("OK ", "WARN ", "FAIL ")
FULL_LIMIT = 5000
USER_REPOS = f"GET /user/repos?per_page={PER_PAGE}&page=1&sort=full_name"
LOGS = f"GET /repos/{REPO}/actions/jobs/{JOB}/logs"
ZIP = f"GET /repos/{REPO}/actions/artifacts/{ARTIFACT}/zip"
ARTIFACTS = f"GET /repos/{REPO}/actions/artifacts?per_page={ARTIFACTS_PROBED}"
JOBS = f"GET /repos/{REPO}/actions/runs/{RUN}/jobs?per_page={JOBS_PER_RUN}"
RUNS = f"GET /repos/{REPO}/actions/runs?status=completed&per_page={RUNS_PROBED}"
OWNER_TYPE = f"GET /users/{OWNER}"
COMMAND = ("credentials", "github-readonly")


def expires_in(days: float) -> str:
    moment = datetime.now(timezone.utc) + timedelta(days=days)
    return moment.strftime("%Y-%m-%d %H:%M:%S UTC")


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def write_routes(repo: str, organization: bool = False) -> list[str]:
    """
    Args:
        repo: the repository the write probes target.
        organization: whether its owner is an organization.

    Returns:
        The "METHOD /path" route of every production write probe sent for
        such an owner.
    """
    return [probe_route(probe, repo) for probe in probes(organization)]


def account(kind: str) -> dict:
    """
    Args:
        kind: the account type GET /users/OWNER names, User or Organization.

    Returns:
        That answer.
    """
    return {"status": 200, "body": {"type": kind}}


def probe_route(probe: WriteProbe, repo: str) -> str:
    """
    Args:
        probe: the production write probe meant.
        repo: the repository the probe targets.

    Returns:
        The "METHOD /path" route of that probe.
    """
    return f"{probe.method} {probe.path(repo)}"


def denied(probe: WriteProbe) -> dict:
    """
    Args:
        probe: the production write probe answered.

    Returns:
        GitHub's answer to a fine-grained token lacking its permission.
    """
    headers = (
        {"X-Accepted-GitHub-Permissions": f"{probe.slug}=write"} if probe.slug else {}
    )
    return {"status": 403, "headers": headers, "body": {"message": PAT_DENIED}}


def administered(repo: str) -> dict:
    """
    Args:
        repo: the repository as OWNER/REPO.

    Returns:
        GET /repos/{repo} for an active private repository the user
        administers.
    """
    body = {
        "full_name": repo,
        "private": True,
        "archived": False,
        "disabled": False,
        "permissions": {"admin": True, "push": True, "pull": True},
    }
    return {"status": 200, "body": body}


def probe_routes(repo: str) -> dict:
    """
    Args:
        repo: the repository the write probes target.

    Returns:
        The https routes of a token proven to lack every probed write
        permission on repo, an active private repository the user
        administers, and on its owner, a user.
    """
    routes = {
        f"GET /repos/{repo}": administered(repo),
        f"GET /users/{repo.split('/')[0]}": account("User"),
    }
    routes.update({probe_route(probe, repo): denied(probe) for probe in WRITE_PROBES})
    return routes


def rate_limit(headers: dict) -> dict:
    """
    Args:
        headers: the response headers of the fake /rate_limit answer.

    Returns:
        An authenticated /rate_limit answer for the fake gh state.
    """
    body = {"resources": {"core": {"limit": FULL_LIMIT}}}
    return {"status": 200, "headers": headers, "body": body}


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]


class GithubReadonlyCase(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.home = self.base / "home"
        self.config = self.base / "xdg-config"
        self.store = self.config / "pkgmgr" / "credentials" / "github-readonly"
        self.owner_dir = self.store / OWNER
        self.operator_dir = self.config / "gh"
        self.home.mkdir()
        self.write_hosts(self.operator_dir, OPERATOR)
        bin_dir = self.base / "bin"
        bin_dir.mkdir()
        gh = bin_dir / "gh"
        gh.write_text(
            f'#!/bin/sh\nexec "{sys.executable}" "{FAKE}" "$@"\n', encoding="utf-8"
        )
        gh.chmod(0o755)
        self.state_file = self.base / "state.json"
        self.calls = self.base / "calls.jsonl"
        self.requests = self.base / "requests.jsonl"
        self.browser = self.base / "browser.jsonl"
        self.state = {
            "api": {
                "gh": {"GET /rate_limit": rate_limit({})},
                OWNER: self.healthy_api(),
                "probe": {"GET /rate_limit": rate_limit({})},
            },
            "https": self.healthy_https(),
            "passthrough_exit": 0,
        }
        self.env = {
            "PATH": f"{bin_dir}:/usr/bin:/bin",
            "HOME": str(self.home),
            "XDG_CONFIG_HOME": str(self.config),
            "PYTHONPATH": str(SRC),
            "FAKE_GH_STATE": str(self.state_file),
            "FAKE_GH_LOG": str(self.calls),
            "FAKE_HTTP_LOG": str(self.requests),
            "FAKE_BROWSER_LOG": str(self.browser),
        }

    def healthy_api(self) -> dict:
        expiry = {"github-authentication-token-expiration": expires_in(60)}
        jobs = [
            {"id": 76, "status": "completed", "conclusion": "skipped"},
            {"id": JOB, "status": "completed", "conclusion": "failure"},
        ]
        artifacts = [{"id": 54, "expired": True}, {"id": ARTIFACT, "expired": False}]
        return {
            "GET /rate_limit": rate_limit(expiry),
            f"GET /repos/{REPO}": {"status": 200, "body": {"full_name": REPO}},
            RUNS: {"status": 200, "body": {"workflow_runs": [{"id": RUN}, {"id": 8}]}},
            JOBS: {"status": 200, "body": {"jobs": jobs}},
            ARTIFACTS: {"status": 200, "body": {"artifacts": artifacts}},
        }

    def healthy_https(self) -> dict:
        repos = [{"full_name": "someone-else/tool"}, {"full_name": REPO}]
        routes = {
            "GET /rate_limit": {"status": 200, "headers": {}},
            USER_REPOS: {"status": 200, "body": repos},
            LOGS: {"status": 302, "headers": {"Location": "https://logs.example/x"}},
            ZIP: {"status": 302, "headers": {"Location": "https://blobs.example/y"}},
        }
        routes.update(probe_routes(REPO))
        return routes

    def set_scopes(self, scopes: str) -> None:
        """
        Args:
            scopes: the X-OAuth-Scopes value that GitHub, the probe dir and
                the owner dir answer with.
        """
        headers = {"x-oauth-scopes": scopes}
        self.state["https"]["GET /rate_limit"] = {"status": 200, "headers": headers}
        self.state["api"]["probe"]["GET /rate_limit"] = rate_limit(headers)
        owner = self.state["api"][OWNER]["GET /rate_limit"]
        owner["headers"] = {**owner["headers"], **headers}

    def write_hosts(self, config_dir: Path, token: str) -> None:
        config_dir.mkdir(mode=0o700, parents=True, exist_ok=True)
        config_dir.chmod(0o700)
        hosts = config_dir / "hosts.yml"
        hosts.write_text(f"github.com:\n    oauth_token: {token}\n", encoding="utf-8")
        hosts.chmod(0o600)

    def store_token(self, token: str, owner: str) -> None:
        for directory in (self.config / "pkgmgr", self.store.parent, self.store):
            directory.mkdir(mode=0o700, exist_ok=True)
        self.write_hosts(self.store / owner, token)

    def run_cli(
        self,
        *args: str,
        stdin: str | int = "",
        env: dict | None = None,
        cwd: Path | None = None,
    ) -> subprocess.CompletedProcess[str]:
        """
        Args:
            args: the `pkgmgr credentials github-readonly` arguments.
            stdin: the text fed to standard input, or a file descriptor
                (a terminal) used as standard input.
            env: variables added to the isolated environment.
            cwd: the working directory, default the test's base dir.

        Returns:
            The finished pkgmgr process.
        """
        self.state_file.write_text(json.dumps(self.state), encoding="utf-8")
        feed = {"stdin": stdin} if isinstance(stdin, int) else {"input": stdin}
        return subprocess.run(
            [sys.executable, str(LAUNCHER), *COMMAND, *args],
            capture_output=True,
            text=True,
            env={**self.env, **(env or {})},
            cwd=cwd or self.base,
            check=False,
            timeout=60,
            **feed,
        )

    def gh_calls(self) -> list[dict]:
        return read_jsonl(self.calls)

    def http_requests(self) -> list[dict]:
        return read_jsonl(self.requests)

    def http_routes(self) -> list[str]:
        prefix = "https://api.github.com"
        return [
            f"{entry['method']} {entry['url'].removeprefix(prefix)}"
            for entry in self.http_requests()
        ]

    def fails(self, done: subprocess.CompletedProcess[str]) -> list[str]:
        return [line for line in done.stdout.splitlines() if line.startswith("FAIL")]

    def assert_no_secret(
        self, done: subprocess.CompletedProcess[str], *tokens: str
    ) -> None:
        for token in tokens:
            self.assertNotIn(token, done.stdout + done.stderr)
            self.assertFalse(
                any(token in " ".join(call["args"]) for call in self.gh_calls())
            )
