from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any

from pkgmgr.core.credentials.types import CredentialError

from .context import RotateOptions, RotationContext
from .errors import RotationError
from .handlers.base import Handler, StartResult
from .io import RotationIO
from .registry import HANDLERS, credential_key, get_handler
from .state import StateStore

STORED_ONLY = "stored, but nothing tried it"


def iso(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def parse_iso(text: Any) -> datetime | None:
    try:
        return datetime.fromisoformat(str(text)) if text else None
    except ValueError:
        return None


def stamp_name(key: str) -> str:
    return re.sub(r"[^A-Z0-9]+", "_", key.upper()).strip("_") + "_LAST_ROTATED"


def command(action: str, name: str, target: str | None) -> str:
    return " ".join(
        part for part in ("pkgmgr credentials rotate", action, name, target) if part
    )


def carried_refs(handler: Handler, entry: dict[str, Any]) -> dict[str, Any]:
    """
    Args:
        handler: the handler whose old_refs are kept.
        entry: the state entry before this start.

    Returns:
        For a pending entry, its refs naming the original old credential plus
        "superseded_digests", the digests of every new value a start over it
        replaces; for any other entry, nothing. An old ref recorded as None
        was not found then and is left out, so that this start finds it.
    """
    if not entry.get("pending"):
        return {}
    refs = entry.get("refs") or {}
    carried = {
        name: refs[name] for name in handler.old_refs if refs.get(name) is not None
    }
    superseded = [
        item
        for item in (*refs.get("superseded_digests", ()), entry.get("digest"))
        if item
    ]
    if superseded:
        carried["superseded_digests"] = superseded
    return carried


@dataclass(frozen=True)
class RotationRequest:
    """
    Args:
        handler: the handler of the named credential.
        key: the state key, NAME or NAME:TARGET.
        target: the second positional, e.g. a secret name or LLM provider.
        options: the command line options.
        entry: the state entry of the key when the command started.
    """

    handler: Handler
    key: str
    target: str | None
    options: RotateOptions
    entry: dict[str, Any]


class Rotation:
    """
    Args:
        io: every prompt, subprocess, browser and keyring call goes through it.
        store: the state file of names, timestamps and digests.
    """

    def __init__(self, io: RotationIO, store: StateStore) -> None:
        self.io = io
        self.store = store

    def _request(
        self, name: str, target: str | None, options: RotateOptions
    ) -> RotationRequest:
        handler = get_handler(name)
        handler.check_target(target)
        key = credential_key(name, target)
        return RotationRequest(handler, key, target, options, self.store.get(key))

    def _context(self, request: RotationRequest) -> RotationContext:
        entry = request.entry
        return RotationContext(
            io=self.io,
            options=request.options,
            target=request.target,
            digest_key=self.store.digest_key(),
            started_at=parse_iso(entry.get("started_at")),
            refs=dict(entry.get("refs") or {}),
            digest=entry.get("digest") if entry.get("pending") else None,
        )

    def _guarded(self, handler: Handler, action: Callable[[], int]) -> int:
        try:
            return action()
        except (RotationError, CredentialError) as exc:
            self.io.say(f"\nStopped: {exc}")
            self.io.say(f"Undo: {handler.undo}")
            return 1

    def start(self, name: str, target: str | None, options: RotateOptions) -> int:
        request = self._request(name, target, options)
        if request.entry.get("pending") and not options.force:
            self.io.say(
                f"{request.key} has a rotation pending since {request.entry.get('started_at')}; "
                f"run '{command('complete', name, target)}' or start --force."
            )
            return 1
        return self._guarded(request.handler, lambda: self._start(request))

    def _start(self, request: RotationRequest) -> int:
        handler = request.handler
        started = self.io.now()
        carried = carried_refs(handler, request.entry)
        pending = request.entry.get("pending")
        ctx = RotationContext(
            io=self.io,
            options=request.options,
            target=request.target,
            digest_key=self.store.digest_key(),
            started_at=started,
            refs=dict(carried),
            superseded_refs=dict(request.entry.get("refs") or {}) if pending else {},
        )
        self.io.say(f"Rotating {request.key}: {handler.summary}.")
        try:
            result = handler.start(ctx)
        except BaseException:
            if ctx.digest:
                stored = StartResult(ctx.digest, {**ctx.refs, **carried})
                self._record_start(request, started, stored, False)
                self.io.say(
                    f"\nThe new value was already stored, so the rotation stays pending: "
                    f"fix the cause and run '{command('verify', handler.kind, request.target)}', "
                    "or start --force."
                )
            raise
        result = StartResult(result.digest, {**result.refs, **carried})
        ctx.refs, ctx.digest = dict(result.refs), result.digest
        ctx.step("Verify the new credential")
        try:
            verified = handler.verify(ctx)
        except (RotationError, CredentialError) as exc:
            self.io.say(f"  Verification stopped: {exc}")
            verified = False
        grace_until = self._record_start(request, started, result, verified)
        return self._report_start(request, verified, grace_until)

    def _record_start(
        self,
        request: RotationRequest,
        started: datetime,
        result: StartResult,
        verified: bool,
    ) -> datetime:
        grace_until = started + timedelta(hours=request.options.grace_hours)
        self.store.put(
            request.key,
            {
                "last_rotated": request.entry.get("last_rotated"),
                "pending": True,
                "started_at": iso(started),
                "grace_until": iso(grace_until),
                "digest": result.digest,
                "refs": result.refs,
                "verified_at": iso(self.io.now()) if verified else None,
            },
        )
        return grace_until

    def _report_start(
        self, request: RotationRequest, verified: bool, grace_until: datetime
    ) -> int:
        handler, target = request.handler, request.target
        if not verified:
            self.io.say(
                f"\nVerification failed. Fix it and run '{command('verify', handler.kind, target)}'."
            )
            self.io.say(f"Undo: {handler.undo}")
            return 1
        complete = command("complete", handler.kind, target)
        state = "works" if handler.tries(target) else f"is {STORED_ONLY}"
        self.io.say(f"\nDone: the new {request.key} {state}.")
        if handler.revokes_at_start:
            self.io.say(
                f"Run '{complete}' from {iso(grace_until)} to confirm no copy of the old one is left."
            )
        else:
            self.io.say(
                f"The old one stays usable until '{complete}', allowed from {iso(grace_until)}."
            )
        return 0

    def verify(self, name: str, target: str | None, options: RotateOptions) -> int:
        handler = get_handler(name)
        handler.check_target(target)
        return self._guarded(
            handler, lambda: self._verify(self._request(name, target, options))
        )

    def _verify(self, request: RotationRequest) -> int:
        verified = request.handler.verify(self._context(request))
        if request.entry:
            request.entry["verified_at"] = iso(self.io.now()) if verified else None
            self.store.put(request.key, request.entry)
        if not verified:
            self.io.say(f"{request.key}: verification FAILED.")
            return 1
        tried = request.handler.tries(request.target)
        self.io.say(f"{request.key}: {'verified' if tried else STORED_ONLY}.")
        return 0

    def complete(self, name: str, target: str | None, options: RotateOptions) -> int:
        request = self._request(name, target, options)
        if not request.entry.get("pending"):
            self.io.say(
                f"{request.key} has no pending rotation; run '{command('start', name, target)}' first."
            )
            return 1
        if not request.entry.get("verified_at") and not options.force:
            self.io.say(
                f"{request.key} was never verified, so the old credential stays; run "
                f"'{command('verify', name, target)}' first, or pass --force."
            )
            return 1
        deadline = parse_iso(request.entry.get("grace_until"))
        if deadline and self.io.now() < deadline and not options.force:
            self.io.say(
                f"{request.key} is in its grace window until {iso(deadline)}; complete then, or pass --force."
            )
            return 1
        return self._guarded(request.handler, lambda: self._complete(request))

    def _complete(self, request: RotationRequest) -> int:
        request.handler.complete(self._context(request))
        now = iso(self.io.now())
        self.store.put(
            request.key,
            {
                "last_rotated": now,
                "pending": False,
                "digest": request.entry.get("digest"),
            },
        )
        self.io.say(f"\nDone: {stamp_name(request.key)}={now}")
        return 0

    def rows(self) -> list[dict[str, Any]]:
        entries = self.store.load()
        now = self.io.now()
        rows: list[dict[str, Any]] = []
        for name, handler in HANDLERS.items():
            keys = sorted(
                key for key in entries if key == name or key.startswith(f"{name}:")
            )
            if not keys:
                label = (
                    f"{name} <{handler.target_hint}>" if handler.target_hint else name
                )
                rows.append(_row(label, handler, {}, now))
            rows.extend(_row(key, handler, entries[key], now) for key in keys)
        return rows


def _row(key: str, handler: Handler, entry: dict, now: datetime) -> dict[str, Any]:
    deadline = parse_iso(entry.get("grace_until"))
    if not entry.get("pending"):
        state = "idle"
    elif deadline and now < deadline:
        state = f"pending, complete from {iso(deadline)}"
    else:
        state = "pending, complete due"
    return {
        "name": key,
        "summary": handler.summary,
        "last_rotated": entry.get("last_rotated"),
        "pending": bool(entry.get("pending")),
        "grace_until": entry.get("grace_until") if entry.get("pending") else None,
        "verified_at": entry.get("verified_at"),
        "state": state,
        "stamp": stamp_name(key.split(" ")[0]),
    }
