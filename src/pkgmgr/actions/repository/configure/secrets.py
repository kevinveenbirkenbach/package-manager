from __future__ import annotations

import getpass
import os
import sys
import warnings
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

from .declaration import DeclarationError
from .live import LiveError, Unreadable, gh_get, gh_list, run_tool
from .sources import SOURCES_KEY, SourcePolicy, read_allowed, refusal


@dataclass(frozen=True)
class SecretWrite:
    """
    Attributes:
        environment: Environment the secret belongs to, or None for the
            repository scope.
        item: The declared secret entry: name, source and its keys.
    """

    environment: str | None
    item: dict

    @property
    def part(self) -> str:
        if self.environment is None:
            return "secrets"
        return f"environments[{self.environment}].secrets"

    def __str__(self) -> str:
        scope = (
            "repository"
            if self.environment is None
            else f"environment {self.environment}"
        )
        return f"secret {self.item['name']} ({scope})"


@dataclass(frozen=True)
class Rotation:
    """
    Attributes:
        selectors: --rotate values: NAME, ENV:NAME, or :NAME for the
            repository scope.
        everything: --rotate-all was given.
    """

    selectors: tuple[str, ...]
    everything: bool

    def picks(self, environment: str | None, name: str) -> bool:
        scoped = f"{environment or ''}:{name}".upper()
        return self.everything or any(
            selector.upper() in (name.upper(), scoped) for selector in self.selectors
        )


def check_rotation(declaration: dict[str, Any], rotation: Rotation) -> None:
    """
    Args:
        declaration: The merged declaration that load() returned.
        rotation: The --rotate selectors to validate.

    Raises:
        DeclarationError: A selector names a secret or scope the
            declaration does not declare.
    """
    declared = declared_secrets(declaration)
    for selector in rotation.selectors:
        only = Rotation((selector,), False)
        if not any(only.picks(one.environment, one.item["name"]) for one in declared):
            raise DeclarationError(f"--rotate {selector}: no such declared secret")


def declared_secrets(declaration: dict[str, Any]) -> list[SecretWrite]:
    """
    Args:
        declaration: The merged declaration that load() returned.

    Returns:
        Every declared secret of every scope, whether GitHub has it or not.
    """
    found = [SecretWrite(None, item) for item in _list(declaration, "secrets")]
    for environment in _list(declaration, "environments"):
        found += [
            SecretWrite(environment["name"], item)
            for item in _list(environment, "secrets")
        ]
    return found


def check_sources(secrets: list[SecretWrite], policy: SourcePolicy) -> None:
    """
    Args:
        secrets: Every declared secret, before any value is read.
        policy: What the user config allows declared sources to read.

    Raises:
        DeclarationError: A declared pass entry or file lies outside the
            allow-list; every such secret is named.
    """
    refused = [
        f"{secret}: {reason}"
        for secret in secrets
        if (reason := refusal(secret.item, policy)) is not None
    ]
    if refused:
        raise DeclarationError(
            f"not allowed by {SOURCES_KEY} in the user config: " + "; ".join(refused)
        )


def _list(mapping: dict[str, Any], key: str) -> list[dict]:
    if key not in mapping:
        return []
    return mapping[key]


def secret_writes(
    declaration: dict[str, Any],
    slug: str,
    rotation: Rotation,
    waiting: frozenset[str],
) -> tuple[list[SecretWrite], list[tuple[str, str]]]:
    """
    Args:
        declaration: The merged declaration that load() returned.
        slug: owner/name of the GitHub repository.
        rotation: Which existing secrets to send again.
        waiting: Environments whose own write this run cannot make; their
            secrets wait for them.

    Returns:
        One write per declared secret that is missing by name or picked
        by rotation, and the part and reason of every scope that cannot
        be planned; only GET requests are made.

    Raises:
        LiveError: A secret picked by rotation lies in a scope that cannot
            be planned.
    """
    writes: list[SecretWrite] = []
    held: list[tuple[str, str]] = []
    for name, part, path, declared in _scopes(declaration, slug):
        if name in waiting:
            reason = "waits for its environment"
        else:
            try:
                writes += _scope(name, path, declared, rotation)
                continue
            except Unreadable:
                reason = "the token may not read it"
        if any(rotation.picks(name, item["name"]) for item in declared):
            raise LiveError(f"--rotate: {part} {reason}")
        held.append((part, reason))
    return writes, held


def _scopes(
    declaration: dict[str, Any], slug: str
) -> list[tuple[str | None, str, str, list[dict]]]:
    found = [(None, "secrets", f"repos/{slug}/actions", _list(declaration, "secrets"))]
    for environment in _list(declaration, "environments"):
        name = environment["name"]
        path = f"repos/{slug}/environments/{quote(name, safe='')}"
        part = f"environments[{name}].secrets"
        found.append((name, part, path, _list(environment, "secrets")))
    return [scope for scope in found if scope[3]]


def one_stdin_reader(writes: list[SecretWrite]) -> None:
    """
    Args:
        writes: The secret writes this run sends.

    Raises:
        LiveError: More than one of them would read stdin.
    """
    readers = [write for write in writes if _reads_stdin(write.item)]
    if len(readers) > 1:
        names = ", ".join(str(write) for write in readers)
        raise LiveError(f"only one secret per run may read stdin: {names}")


def _reads_stdin(item: dict) -> bool:
    return item["source"] == "stdin" or (
        item["source"] == "file" and "path" not in item
    )


def _scope(
    environment: str | None, path: str, declared: list[dict], rotation: Rotation
) -> list[SecretWrite]:
    if not declared:
        return []
    live = (
        {entry["name"].upper() for entry in gh_list(f"{path}/secrets", "secrets")}
        if environment is None or gh_get(path) is not None
        else set()
    )
    return [
        SecretWrite(environment, item)
        for item in declared
        if item["name"].upper() not in live or rotation.picks(environment, item["name"])
    ]


def read_value(write: SecretWrite, policy: SourcePolicy) -> str:
    """
    Args:
        write: The secret whose value to read from its declared source.
        policy: The allow-list a declared file path is checked against
            again on the open file.

    Returns:
        The value; a trailing newline of stdin, a file or pass is dropped.
        A pass entry yields its first line, as pass keeps metadata below
        the password, or the whole entry when the secret declares
        multiline: true.

    Raises:
        LiveError: The source cannot be read, ends before a value, or
            yields an empty value.
    """
    try:
        value = _read(write, policy)
    except EOFError as exc:
        raise LiveError(f"{write}: input ended before a value was read") from exc
    if not value:
        raise LiveError(f"{write}: empty value")
    return value


def _read(write: SecretWrite, policy: SourcePolicy) -> str:
    item = write.item
    source = item["source"]
    if source == "prompt":
        return _prompt(write)
    if source == "stdin":
        if sys.stdin.isatty():
            raise LiveError(f"{write}: stdin is a terminal; declare source: prompt")
        return sys.stdin.read().rstrip("\n")
    if source == "file":
        return _file(write, policy)
    entry = _pass(item["entry"])
    return entry if item.get("multiline") else entry.split("\n", 1)[0]


def _prompt(write: SecretWrite) -> str:
    with warnings.catch_warnings():
        warnings.simplefilter("error", getpass.GetPassWarning)
        try:
            return getpass.getpass(f"{write}: ")
        except getpass.GetPassWarning as exc:
            raise LiveError(f"{write}: a prompt needs a terminal") from exc


def _file(write: SecretWrite, policy: SourcePolicy) -> str:
    declared = "path" in write.item
    path = write.item["path"] if declared else input(f"{write} file: ")
    try:
        text = (
            read_allowed(path, policy)
            if declared
            else Path(path).expanduser().read_text(encoding="utf-8")
        )
        return text.rstrip("\n")
    except (OSError, UnicodeDecodeError) as exc:
        raise LiveError(f"{write}: cannot read {path}: {type(exc).__name__}") from exc


def _store() -> Path:
    if "PASSWORD_STORE_DIR" in os.environ:
        return Path(os.environ["PASSWORD_STORE_DIR"]).expanduser()
    return Path.home() / ".password-store"


def _pass(entry: str) -> str:
    if not (_store() / f"{entry}.gpg").is_file():
        raise LiveError(f"pass entry {entry} is not a password file")
    proc = run_tool(["pass", "show", "--", entry])
    if proc.returncode != 0:
        raise LiveError(f"pass show {entry} failed with exit {proc.returncode}")
    return proc.stdout.rstrip("\n")
