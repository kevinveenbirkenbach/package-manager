from __future__ import annotations

import random
import re
import shlex
import time
from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .types import RunResult

if TYPE_CHECKING:
    from pkgmgr.actions.install.context import RepoContext

    from .runner import CommandRunner


DOWNLOAD_PAUSES_S = (5, 15, 30)
_ERROR = re.compile(r"^\s*error: .*", re.MULTILINE)
_FOLLOWS = re.compile(
    r"is required, but there is no substituter"
    r"|^\s*error: some substitutes for the outputs"
)
_BROKEN = re.compile(
    r"unable to download '[^']*': "
    r"(?:(?:Couldn't )?[^']*\((?:7|16|18|28|35|52|55|56|92)\)"
    r"|HTTP error 2\d\d \(curl error: "
    r"(?:Timeout was reached|Transferred a partial file|Failure when receiving"
    r"|[^()]*HTTP/?2 framing layer))"
)


def is_broken_download(errors: str) -> bool:
    """
    Args:
        errors: what a nix that failed printed.

    Returns:
        Whether it ended because the connection of a download timed out or broke
        off. Nix also prints that when it goes on without the cache, so only its
        last error counts.
    """
    causes = [line for line in _ERROR.findall(errors) if not _FOLLOWS.search(line)]
    return bool(causes) and _BROKEN.search(causes[-1]) is not None


@dataclass(frozen=True)
class RetryPolicy:
    max_attempts: int = 7
    base_delay_seconds: int = 30
    jitter_seconds_min: int = 0
    jitter_seconds_max: int = 60


class GitHubRateLimitRetry:
    """
    Retries nix install commands when the error looks like a GitHub API rate limit
    (HTTP 403), with Fibonacci(base, base, ...) + random jitter as the pauses, and a
    few times when the connection of a download broke off.
    """

    def __init__(self, policy: RetryPolicy | None = None) -> None:
        self._policy = policy or RetryPolicy()

    def run_with_retry(
        self,
        ctx: RepoContext,
        runner: CommandRunner,
        install_cmd: list[str],
    ) -> RunResult:
        res = self._past_rate_limit(ctx, runner, install_cmd)
        for pause in DOWNLOAD_PAUSES_S:
            if res.returncode == 0 or not is_broken_download(res.stderr):
                break
            if not getattr(ctx, "quiet", False):
                print(
                    "[nix] The connection of a download broke off. "
                    f"Next try in {pause}s..."
                )
            time.sleep(pause)
            res = self._past_rate_limit(ctx, runner, install_cmd)
        return res

    def _past_rate_limit(
        self,
        ctx: RepoContext,
        runner: CommandRunner,
        install_cmd: list[str],
    ) -> RunResult:
        quiet = bool(getattr(ctx, "quiet", False))
        delays = list(
            self._fibonacci_backoff(
                self._policy.base_delay_seconds, self._policy.max_attempts
            )
        )

        last: RunResult | None = None
        for attempt, base_delay in enumerate(delays, start=1):
            if not quiet:
                print(
                    f"[nix] attempt {attempt}/{self._policy.max_attempts}: "
                    f"{shlex.join(install_cmd)}"
                )

            res = last = runner.run(ctx, install_cmd, allow_failure=True)
            if res.returncode == 0:
                return res

            combined = f"{res.stdout}\n{res.stderr}"
            if not self._is_github_rate_limit_error(combined):
                return res

            if attempt >= self._policy.max_attempts:
                break

            jitter = random.randint(
                self._policy.jitter_seconds_min, self._policy.jitter_seconds_max
            )
            wait_time = base_delay + jitter

            if not quiet:
                print(
                    "[nix] GitHub rate limit detected (403). "
                    f"Retrying in {wait_time}s (base={base_delay}s, jitter={jitter}s)..."
                )

            time.sleep(wait_time)

        return (
            last
            if last is not None
            else RunResult(returncode=1, stdout="", stderr="nix install retry failed")
        )

    @staticmethod
    def _is_github_rate_limit_error(text: str) -> bool:
        t = (text or "").lower()
        return (
            "http error 403" in t
            or "rate limit exceeded" in t
            or "github api rate limit" in t
            or "api rate limit exceeded" in t
        )

    @staticmethod
    def _fibonacci_backoff(base: int, attempts: int) -> Iterable[int]:
        a, b = base, base
        for _ in range(max(1, attempts)):
            yield a
            a, b = b, a + b
