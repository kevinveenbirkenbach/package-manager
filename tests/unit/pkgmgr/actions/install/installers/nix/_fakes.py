from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class FakeRunResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


class FakeRunner:
    """
    Minimal runner stub compatible with:
      - CommandRunner.run(ctx, cmd, allow_failure=...)
      - Generic runner.run(ctx, cmd, allow_failure=...)
    """

    def __init__(self, default: Any = None):
        self.default = default if default is not None else FakeRunResult(0, "", "")
        self.calls: list[tuple[Any, str, bool]] = []

    def run(self, ctx, cmd: list[str], allow_failure: bool = False):
        self.calls.append((ctx, " ".join(cmd), allow_failure))
        return self.default


class FakeRetry:
    """
    Mimics GitHubRateLimitRetry.run_with_retry(ctx, runner, cmd)
    """

    def __init__(self, results: list[FakeRunResult]):
        self._results = list(results)
        self.calls: list[list[str]] = []

    def run_with_retry(self, ctx, runner, cmd: list[str]):
        self.calls.append(cmd)
        if self._results:
            return self._results.pop(0)
        return FakeRunResult(0, "", "")
