from __future__ import annotations

import json
from types import SimpleNamespace

_ENDPOINT_PREFIXES = ("repos/", "orgs/", "user")


def ok(stdout: str) -> tuple[int, str, str]:
    return 0, stdout, ""


def json_lines(items: list) -> tuple[int, str, str]:
    return ok("".join(json.dumps(item) + "\n" for item in items))


def http_error(status: int, message: str) -> tuple[int, str, str]:
    body = json.dumps({"message": message, "status": str(status)})
    return 1, body, f"gh: {message} (HTTP {status})"


def _endpoint(args: list[str]) -> str:
    return next(a for a in args if a.startswith(_ENDPOINT_PREFIXES))


class FakeGh:
    """
    Args:
        routes: maps a ``gh api`` endpoint to (returncode, stdout, stderr);
            an unrouted endpoint fails like a 404.
    """

    def __init__(self, routes: dict[str, tuple[int, str, str]]) -> None:
        self.routes = routes
        self.calls: list[list[str]] = []

    def __call__(self, args: list[str]) -> SimpleNamespace:
        self.calls.append(list(args))
        endpoint = _endpoint(args)
        if endpoint in self.routes:
            returncode, stdout, stderr = self.routes[endpoint]
        else:
            returncode, stdout, stderr = http_error(404, "Not Found")
        return SimpleNamespace(returncode=returncode, stdout=stdout, stderr=stderr)

    def endpoints(self) -> list[str]:
        return [_endpoint(call) for call in self.calls]

    def posts(self) -> list[list[str]]:
        return [call for call in self.calls if "POST" in call]
