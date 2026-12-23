from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

from pkgmgr.core.credentials.rotation.context import RotateOptions, RotationContext
from pkgmgr.core.credentials.rotation.io import RunResult
from pkgmgr.core.credentials.store_keys import build_keyring_key
from pkgmgr.core.credentials.types import TokenRequest

NOW = datetime(2026, 12, 7, 10, 0, tzinfo=timezone.utc)
OK = RunResult(0, "")
DIGEST_KEY = b"k" * 32


@dataclass
class Call:
    argv: list[str]
    stdin: str | None
    env: dict[str, str]


@dataclass
class FakeIO:
    """
    Args:
        secrets: values the hidden prompt returns, in order.
        answers: values the plain prompt returns, in order; "" once empty.
        confirms: answers to confirm prompts, in order; True once empty.
        responses: argv prefix -> result, or a list of results consumed in
            order whose last one repeats; unmatched commands exit 0.
        interactive_codes: argv prefix -> exit code of an interactive command.
        http_code: the status every HTTP probe returns.
        http: the URL and basic auth of every HTTP probe.
        http_headers: the headers of every HTTP probe.
    """

    secrets: list[str] = field(default_factory=list)
    answers: list[str] = field(default_factory=list)
    confirms: list[bool] = field(default_factory=list)
    responses: dict[tuple[str, ...], RunResult | list[RunResult]] = field(
        default_factory=dict
    )
    interactive_codes: dict[tuple[str, ...], int] = field(default_factory=dict)
    clock: datetime = NOW
    calls: list[Call] = field(default_factory=list)
    interactive: list[list[str]] = field(default_factory=list)
    opened: list[str] = field(default_factory=list)
    said: list[str] = field(default_factory=list)
    keyring: dict[tuple[str, str], str] = field(default_factory=dict)
    http_code: int = 200
    http: list[tuple[str, tuple[str, str] | None]] = field(default_factory=list)
    http_headers: list[dict[str, str]] = field(default_factory=list)

    def say(self, text: str) -> None:
        self.said.append(text)

    def ask(self, prompt: str) -> str:
        self.said.append(prompt)
        return self.answers.pop(0) if self.answers else ""

    def confirm(self, prompt: str) -> bool:
        self.said.append(prompt)
        return self.confirms.pop(0) if self.confirms else True

    def secret(self, prompt: str) -> str:
        self.said.append(prompt)
        return self.secrets.pop(0)

    @staticmethod
    def _match(
        table: Mapping[tuple[str, ...], object], argv: Sequence[str]
    ) -> object | None:
        best = None
        for prefix in table:
            if tuple(argv[: len(prefix)]) == prefix and (
                best is None or len(prefix) > len(best)
            ):
                best = prefix
        return table[best] if best is not None else None

    def run(
        self,
        argv: Sequence[str],
        *,
        stdin: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> RunResult:
        self.calls.append(Call(list(argv), stdin, dict(env or {})))
        found = self._match(self.responses, argv)
        if isinstance(found, list):
            return found.pop(0) if len(found) > 1 else found[0]
        return found if isinstance(found, RunResult) else OK

    def run_interactive(self, argv: Sequence[str]) -> int:
        self.interactive.append(list(argv))
        found = self._match(self.interactive_codes, argv)
        return found if isinstance(found, int) else 0

    def open_url(self, url: str) -> None:
        self.opened.append(url)

    def http_status(
        self,
        url: str,
        basic_auth: tuple[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> int:
        self.http.append((url, basic_auth))
        self.http_headers.append(dict(headers or {}))
        return self.http_code

    @staticmethod
    def _key(request: TokenRequest) -> tuple[str, str]:
        key = build_keyring_key(request.provider_kind, request.host, request.owner)
        return key.service, key.username

    def keyring_get(self, request: TokenRequest) -> str | None:
        return self.keyring.get(self._key(request))

    def keyring_set(self, request: TokenRequest, value: str) -> None:
        self.keyring[self._key(request)] = value

    def keyring_delete(self, request: TokenRequest) -> None:
        self.keyring.pop(self._key(request), None)

    def now(self) -> datetime:
        return self.clock

    def argvs(self) -> list[list[str]]:
        return [call.argv for call in self.calls] + self.interactive

    def commands(self, *prefix: str) -> list[Call]:
        return [
            call for call in self.calls if tuple(call.argv[: len(prefix)]) == prefix
        ]


def context(io: FakeIO, target: str | None = None, **options) -> RotationContext:
    return RotationContext(
        io=io,
        options=RotateOptions(**options),
        target=target,
        digest_key=DIGEST_KEY,
        started_at=io.clock,
    )


def assert_never_leaked(test, io: FakeIO, value: str, *files: Path) -> None:
    """
    Args:
        test: the running TestCase.
        io: the fake whose argv, output and prompts are checked.
        value: the credential value that must appear in none of them.
        files: extra files, e.g. the state file, that must not hold it.
    """
    for argv in io.argvs():
        test.assertFalse(any(value in part for part in argv), argv)
    test.assertFalse(any(value in text for text in io.said))
    for path in files:
        test.assertNotIn(value, path.read_text(encoding="utf-8"))
