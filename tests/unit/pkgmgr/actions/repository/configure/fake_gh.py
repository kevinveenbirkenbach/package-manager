from __future__ import annotations

import json
import subprocess
from typing import Any

from pkgmgr.actions.repository.configure.live import GH_API, GH_GET

FORBIDDEN = 403
GITHUB_ORIGIN = "https://github.com/o/r.git"


class FakeGh:
    """
    Args:
        routes: REST path -> JSON body, or FORBIDDEN; a missing path is a 404.
        origin: URL that `git remote get-url origin` prints.
        writable: Record write requests in writes instead of failing the test.
    """

    def __init__(
        self, routes: dict[str, Any], origin: str, *, writable: bool = False
    ) -> None:
        self.routes = routes
        self.origin = origin
        self.writable = writable
        self.calls: list[list[str]] = []
        self.writes: list[tuple[str, str, Any]] = []
        self.secrets: list[tuple[str, str | None, str]] = []

    def __call__(self, args: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        self.calls.append(list(args))
        if args[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(args, 0, "GIT_DIR\n", "")
        if args[:2] == ["git", "remote"]:
            return subprocess.CompletedProcess(args, 0, f"{self.origin}\n", "")
        if self.writable and args[:3] == ["gh", "secret", "set"]:
            return self._secret(args, kwargs)
        if self.writable and tuple(args[:4]) == GH_API and args[5] != "GET":
            return self._write(args, kwargs)
        if tuple(args[:6]) != GH_GET:
            raise AssertionError(f"not a GET request to github.com: {args}")
        return self._read(args)

    def _write(self, args: list[str], kwargs: dict) -> subprocess.CompletedProcess:
        body = json.loads(kwargs["input"]) if "input" in kwargs else None
        self.writes.append((args[5], args[6], body))
        return subprocess.CompletedProcess(args, 0, "{}", "")

    def _secret(self, args: list[str], kwargs: dict) -> subprocess.CompletedProcess:
        environment = args[args.index("--env") + 1] if "--env" in args else None
        self.secrets.append((args[3], environment, kwargs["input"]))
        return subprocess.CompletedProcess(args, 0, "", "")

    def _read(self, args: list[str]) -> subprocess.CompletedProcess:
        body = self.routes.get(args[6])
        if body is None:
            return subprocess.CompletedProcess(args, 1, "", "Not Found (HTTP 404)")
        if body == FORBIDDEN:
            return subprocess.CompletedProcess(args, 1, "", "Forbidden (HTTP 403)")
        if "--slurp" in args:
            body = [body]
        return subprocess.CompletedProcess(args, 0, json.dumps(body), "")
