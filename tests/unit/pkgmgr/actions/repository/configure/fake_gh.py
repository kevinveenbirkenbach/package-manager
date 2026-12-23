from __future__ import annotations

import json
from typing import Any, NamedTuple

from pkgmgr.actions.repository.configure.live import GH_API, GH_GET

FORBIDDEN = 403
GITHUB_ORIGIN = "https://github.com/o/r.git"


class Result(NamedTuple):
    """
    Attributes:
        args: The command the fake answered.
        returncode: Exit status of the faked command.
        stdout: Its standard output.
        stderr: Its standard error.
    """

    args: list[str]
    returncode: int
    stdout: str
    stderr: str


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

    def __call__(self, args: list[str], **kwargs: Any) -> Result:
        self.calls.append(list(args))
        if args[:2] == ["git", "rev-parse"]:
            return Result(args, 0, "GIT_DIR\n", "")
        if args[:2] == ["git", "remote"]:
            return Result(args, 0, f"{self.origin}\n", "")
        if self.writable and args[:3] == ["gh", "secret", "set"]:
            return self._secret(args, kwargs)
        if self.writable and tuple(args[:4]) == GH_API and args[5] != "GET":
            return self._write(args, kwargs)
        if tuple(args[:6]) != GH_GET:
            raise AssertionError(f"not a GET request to github.com: {args}")
        return self._read(args)

    def _write(self, args: list[str], kwargs: dict) -> Result:
        body = json.loads(kwargs["input"]) if "input" in kwargs else None
        self.writes.append((args[5], args[6], body))
        return Result(args, 0, "{}", "")

    def _secret(self, args: list[str], kwargs: dict) -> Result:
        options, name = args[3:-2], args[-1]
        if args[-2] != "--":
            raise AssertionError(f"secret name not behind --: {args}")
        envs = [
            opt.removeprefix("--env=") for opt in options if opt.startswith("--env=")
        ]
        self.secrets.append((name, envs[0] if envs else None, kwargs["input"]))
        return Result(args, 0, "", "")

    def _read(self, args: list[str]) -> Result:
        body = self.routes.get(args[6])
        if body is None:
            return Result(args, 1, "", "Not Found (HTTP 404)")
        if body == FORBIDDEN:
            return Result(args, 1, "", "Forbidden (HTTP 403)")
        if "--slurp" in args:
            body = [body]
        return Result(args, 0, json.dumps(body), "")


_TOGGLES = (
    "enforce_admins",
    "required_linear_history",
    "allow_force_pushes",
    "allow_deletions",
    "required_conversation_resolution",
)


class SettlingGh(FakeGh):
    """
    Args:
        routes: REST path -> JSON body before the first write; each write
            changes what the next read of its path answers, in the shape
            GitHub answers it.
        origin: URL that `git remote get-url origin` prints.
    """

    def __init__(self, routes: dict[str, Any], origin: str) -> None:
        super().__init__(routes, origin, writable=True)

    def _write(self, args: list[str], kwargs: dict) -> Result:
        done = super()._write(args, kwargs)
        _, path, body = self.writes[-1]
        if not path.endswith("/protection"):
            self.routes[path].update(body)
            return done
        checks = body["required_status_checks"] or {}
        if "contexts" in checks and "checks" in checks:
            return Result(args, 1, "", "Validation Failed (HTTP 422)")
        self.routes[path] = _protection_answer(body)
        return done


def _protection_answer(body: dict) -> dict:
    answer = {key: {"enabled": bool(body.get(key))} for key in _TOGGLES}
    if body["required_status_checks"] is not None:
        answer["required_status_checks"] = _checks_answer(
            body["required_status_checks"]
        )
    if body["required_pull_request_reviews"] is not None:
        reviews = _reviews_answer(body["required_pull_request_reviews"])
        answer["required_pull_request_reviews"] = reviews
    if body["restrictions"] is not None:
        answer["restrictions"] = _actors_answer(body["restrictions"])
    return answer


def _checks_answer(checks: dict) -> dict:
    by_name = [{"context": context} for context in checks.get("contexts", [])]
    bound = [
        {**entry, "app_id": None if entry.get("app_id") == -1 else entry.get("app_id")}
        for entry in [*by_name, *checks.get("checks", [])]
    ]
    contexts = [entry["context"] for entry in bound]
    return {"strict": checks["strict"], "contexts": contexts, "checks": bound}


def _reviews_answer(reviews: dict) -> dict:
    answer = {
        "dismiss_stale_reviews": False,
        "require_code_owner_reviews": False,
        "required_approving_review_count": 1,
        "require_last_push_approval": False,
        **reviews,
    }
    dismissal = answer.pop("dismissal_restrictions", {})
    bypass = answer.pop("bypass_pull_request_allowances", {})
    if dismissal:
        answer["dismissal_restrictions"] = _actors_answer(dismissal)
    if any(bypass.values()):
        answer["bypass_pull_request_allowances"] = _actors_answer(bypass)
    return answer


def _actors_answer(actors: dict) -> dict:
    names = {"users": "login", "teams": "slug", "apps": "slug"}
    return {
        kind: [{key: name.lower()} for name in actors.get(kind, [])]
        for kind, key in names.items()
    }
