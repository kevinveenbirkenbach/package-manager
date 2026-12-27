from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch
from urllib.parse import urlsplit

from pkgmgr.core.remote_provisioning.http.client import HttpClient, HttpResponse
from pkgmgr.core.remote_provisioning.http.errors import HttpError
from tests.support.cli import context_of, run_cli
from tests.support.git_sandbox import git, isolated_root


def pypi_checkout(path: Path) -> None:
    """
    Args:
        path: where to create a repository that is published on PyPI under the
            name of its directory, with the version tag v1.0.0.
    """
    path.mkdir(parents=True)
    mirrors = f"https://pypi.org/project/{path.name}/\n"
    Path(path, "MIRRORS").write_text(mirrors, encoding="utf-8")
    for command in (
        ("init", "-b", "main"),
        ("add", "MIRRORS"),
        ("commit", "-m", "init"),
        ("tag", "v1.0.0"),
    ):
        git(str(path), *command)


class FakeGitHub:
    """
    The REST API of github.com, called with a token of the user `me`.

    Attributes:
        private: Whether each repository is private, by OWNER/NAME.
        refused: The status that answers every request about a repository, by
            OWNER/NAME.
        requests: Every request so far, as its method and path.
    """

    def __init__(self) -> None:
        self.private: dict[str, bool] = {}
        self.refused: dict[str, int] = {}
        self.requests: list[str] = []

    def request_json(
        self,
        method: str,
        url: str,
        headers: dict[str, str] | None = None,
        payload: dict[str, Any] | None = None,
    ) -> HttpResponse:
        path = urlsplit(url).path
        self.requests.append(f"{method} {path}")
        if path == "/user":
            return HttpResponse(200, "", {"login": "me"})
        if path == "/user/repos":
            name = f"me/{payload['name']}"
            self.private[name] = payload["private"]
            return HttpResponse(201, "", {"html_url": f"https://github.com/{name}"})
        name = path.replace("/repos/", "", 1)
        found = 200 if name in self.private else 404
        status = {name: found, **self.refused}[name]
        if status != 200:
            raise HttpError(status=status, message="refused by the test", body="")
        if method == "PATCH":
            self.private[name] = payload["private"]
        return HttpResponse(200, "", {"private": self.private[name]})


class MirrorCase(unittest.TestCase):
    """
    A config with repositories `me/<name>` of github.com and checkouts of them.

    No git command leaves the machine: a `git@github.com:` address leads to a
    directory below `remotes`, and every other host does not answer.
    """

    def setUp(self) -> None:
        env = {
            "GIT_SSH_COMMAND": "false",
            "GIT_ALLOW_PROTOCOL": "file:ssh",
            "PKGMGR_GITHUB_TOKEN": "not-a-token",
        }
        self.root = Path(isolated_root(self, env))
        self.base = self.root / "base"
        self.config = self.root / "home" / ".config" / "pkgmgr" / "config.yaml"
        self.config.parent.mkdir(parents=True)
        self.repos: list[dict[str, Any]] = []
        self.github = FakeGitHub()
        api = patch.object(HttpClient, "request_json", self.github.request_json)
        api.start()
        self.addCleanup(api.stop)
        rewrite = f"url.{self.root}/remotes/.insteadOf"
        git(str(self.root), "config", "--global", rewrite, "git@github.com:")

    def add(self, name: str, mirrors: dict[str, str] | None = None) -> dict[str, Any]:
        entry: dict[str, Any] = {
            "provider": "github.com",
            "account": "me",
            "repository": name,
        }
        if mirrors is not None:
            entry["mirrors"] = mirrors
        self.repos.append(entry)
        return entry

    def checkout(self, name: str) -> Path:
        path = self.base / "github.com" / "me" / name
        path.mkdir(parents=True)
        git(str(path), "init", "-b", "main")
        return path

    def serve(self, name: str) -> None:
        remote = self.root / "remotes" / "me" / f"{name}.git"
        git(str(self.root), "init", "--bare", "-b", "main", str(remote))

    def pkgmgr(self, *argv: str, typed: str = "") -> tuple[int, str, str]:
        ctx = context_of(self.repos, self.base, self.config.parent)
        return run_cli(list(argv), ctx, typed)
