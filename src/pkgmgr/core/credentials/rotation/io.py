from __future__ import annotations

import base64
import http.client
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from getpass import getpass
from typing import Protocol

from pkgmgr.core.credentials.opener import open_with_credential
from pkgmgr.core.credentials.providers.keyring import KeyringTokenProvider
from pkgmgr.core.credentials.types import TokenRequest

from .errors import RotationError

HTTP_TIMEOUT = 15
PROBE_SCHEME = "https"
USER_AGENT = "pkgmgr"
NOT_STARTED = (FileNotFoundError, PermissionError)


@dataclass(frozen=True)
class RunResult:
    returncode: int
    stdout: str


class RotationIO(Protocol):
    def say(self, text: str) -> None:
        pass

    def ask(self, prompt: str) -> str:
        pass

    def confirm(self, prompt: str) -> bool:
        pass

    def secret(self, prompt: str) -> str:
        pass

    def run(
        self,
        argv: Sequence[str],
        *,
        stdin: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> RunResult:
        pass

    def run_interactive(self, argv: Sequence[str]) -> int:
        pass

    def open_url(self, url: str) -> None:
        pass

    def http_status(
        self,
        url: str,
        basic_auth: tuple[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> int:
        pass

    def keyring_get(self, request: TokenRequest) -> str | None:
        pass

    def keyring_set(self, request: TokenRequest, value: str) -> None:
        pass

    def keyring_delete(self, request: TokenRequest) -> None:
        pass

    def now(self) -> datetime:
        pass


class SystemIO:
    def __init__(self) -> None:
        self._keyring = KeyringTokenProvider()

    def say(self, text: str) -> None:
        print(text, flush=True)

    def ask(self, prompt: str) -> str:
        return input(prompt).strip()

    def confirm(self, prompt: str) -> bool:
        return input(f"{prompt} [y/N] ").strip().lower() in ("y", "yes")

    def secret(self, prompt: str) -> str:
        return getpass(prompt).strip()

    def run(
        self,
        argv: Sequence[str],
        *,
        stdin: str | None = None,
        env: Mapping[str, str] | None = None,
    ) -> RunResult:
        """
        Args:
            argv: the command; never carries a credential value.
            stdin: text fed to the command, the only channel for a value.
            env: variables added to the inherited environment of this child only.

        Returns:
            The exit code and captured stdout; stderr is captured and dropped
            so no tool output reaches the terminal unfiltered. A command that is
            missing or may not be started exits 127.
        """
        child_env = {**os.environ, **env} if env else None
        try:
            proc = subprocess.run(
                list(argv),
                input=stdin if stdin is not None else "",
                env=child_env,
                capture_output=True,
                text=True,
                check=False,
            )
        except NOT_STARTED:
            return RunResult(127, "")
        return RunResult(proc.returncode, proc.stdout)

    def run_interactive(self, argv: Sequence[str]) -> int:
        if not sys.stdin.isatty():
            raise RotationError(f"'{argv[0]}' needs the operator's terminal (TTY).")
        try:
            return subprocess.run(list(argv), check=False).returncode
        except NOT_STARTED:
            return 127

    def open_url(self, url: str) -> None:
        try:
            subprocess.Popen(
                ["xdg-open", url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
        except NOT_STARTED:
            self.say("xdg-open is not available; open the URL yourself.")

    def http_status(
        self,
        url: str,
        basic_auth: tuple[str, str] | None = None,
        headers: Mapping[str, str] | None = None,
    ) -> int:
        """
        Args:
            url: the probed URL; it may carry a credential, so it is never
                printed, logged or put into an error message.
            basic_auth: user and password for HTTP basic authentication,
                sent with the first request to the server of url only.
            headers: headers sent to the server of url only; they may carry
                a credential and are as little shown as the URL.

        Returns:
            The HTTP status code, 0 when no response arrived or a header
            holds characters HTTP does not allow; a redirect to another
            server is not followed and returns its 3xx status.

        Raises:
            RotationError: the URL is not https.
        """
        if urllib.parse.urlsplit(url).scheme != PROBE_SCHEME:
            raise RotationError("Credential probes go over https only.")
        request = urllib.request.Request(
            url, headers={"User-Agent": USER_AGENT, **(headers or {})}
        )
        if basic_auth is not None:
            login = base64.b64encode(":".join(basic_auth).encode()).decode()
            request.add_header("Authorization", f"Basic {login}")
        try:
            with open_with_credential(request, HTTP_TIMEOUT) as response:
                return int(response.status)
        except urllib.error.HTTPError as exc:
            return int(exc.code)
        except (OSError, http.client.HTTPException, ValueError):
            return 0

    def keyring_get(self, request: TokenRequest) -> str | None:
        result = self._keyring.get(request)
        return result.token if result else None

    def keyring_set(self, request: TokenRequest, value: str) -> None:
        self._keyring.set(request, value)

    def keyring_delete(self, request: TokenRequest) -> None:
        self._keyring.delete(request)

    def now(self) -> datetime:
        return datetime.now(UTC)
