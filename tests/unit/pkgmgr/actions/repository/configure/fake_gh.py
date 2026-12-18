from __future__ import annotations

import json
import subprocess
from typing import Any

from pkgmgr.actions.repository.configure.live import GH_GET

FORBIDDEN = 403
GITHUB_ORIGIN = "https://github.com/o/r.git"


class FakeGh:
    """
    Args:
        routes: REST path -> JSON body, or FORBIDDEN; a missing path is a 404.
        origin: URL that `git remote get-url origin` prints.
    """

    def __init__(self, routes: dict[str, Any], origin: str) -> None:
        self.routes = routes
        self.origin = origin
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str], **_kwargs: Any) -> subprocess.CompletedProcess:
        self.calls.append(list(args))
        if args[:2] == ["git", "rev-parse"]:
            return subprocess.CompletedProcess(args, 0, "GIT_DIR\n", "")
        if args[:2] == ["git", "remote"]:
            return subprocess.CompletedProcess(args, 0, f"{self.origin}\n", "")
        if tuple(args[:6]) != GH_GET:
            raise AssertionError(f"not a GET request to github.com: {args}")
        body = self.routes.get(args[6])
        if body is None:
            return subprocess.CompletedProcess(args, 1, "", "Not Found (HTTP 404)")
        if body == FORBIDDEN:
            return subprocess.CompletedProcess(args, 1, "", "Forbidden (HTTP 403)")
        if "--slurp" in args:
            body = [body]
        return subprocess.CompletedProcess(args, 0, json.dumps(body), "")
