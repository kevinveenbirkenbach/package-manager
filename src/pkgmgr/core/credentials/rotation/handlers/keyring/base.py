from __future__ import annotations

from typing import Any, ClassVar

from pkgmgr.core.credentials.store_keys import build_keyring_key
from pkgmgr.core.credentials.types import TokenRequest

from ...context import RotationContext
from ...errors import RotationError
from ...steps import browser_step, prompt_secret
from ..base import Handler, StartResult

PREVIOUS_SUFFIX = "_PREVIOUS"


def previous_request(request: TokenRequest) -> TokenRequest:
    return TokenRequest(
        provider_kind=request.provider_kind + PREVIOUS_SUFFIX,
        host=request.host,
        owner=request.owner,
    )


class KeyringTokenHandler(Handler):
    label: ClassVar[str]
    issue_url: ClassVar[str]
    revoke_url: ClassVar[str]
    undo = (
        "The old value stays in the keyring entry ending in _previous and stays "
        "valid upstream until complete; run start --force to replace the new one."
    )
    old_refs = ("previous_digest",)

    def request(self, ctx: RotationContext) -> TokenRequest:
        raise NotImplementedError

    def issue_link(self, ctx: RotationContext) -> str:
        return self.issue_url

    def revoke_link(self, ctx: RotationContext) -> str:
        return self.revoke_url

    def after_store(self, ctx: RotationContext, value: str) -> dict[str, Any]:
        """
        Returns:
            Extra non-secret references for the state file.
        """
        return {}

    def before_revoke(self, ctx: RotationContext) -> None:
        return None

    def start(self, ctx: RotationContext) -> StartResult:
        ctx.step(f"Create the new {self.label}")
        browser_step(ctx, self.issue_link(ctx), f"create a new {self.label}")
        value = prompt_secret(ctx, self.label)
        request = self.request(ctx)
        old = ctx.io.keyring_get(request)
        if value == old or ctx.fingerprint(value) in ctx.old_digests():
            raise RotationError(
                "The pasted value is not new: the keyring holds it already, or this "
                "rotation replaces it. Nothing was stored; run start again and "
                "paste the newly created one."
            )
        ctx.step("Store it in the keyring and keep the old one as _PREVIOUS")
        if "previous_digest" in ctx.refs:
            ctx.say("A rotation was pending: _PREVIOUS keeps the original old value.")
        else:
            if old:
                ctx.io.keyring_set(previous_request(request), old)
                ctx.say(f"Kept the old value {ctx.fingerprint(old)} as _PREVIOUS.")
            ctx.refs["previous_digest"] = ctx.fingerprint(old) if old else None
        ctx.io.keyring_set(request, value)
        ctx.digest = ctx.fingerprint(value)
        key = build_keyring_key(request.provider_kind, request.host, request.owner)
        ctx.say(f"Stored under {key.service} / {key.username}.")
        refs = dict(ctx.refs)
        refs.update(self.after_store(ctx, value))
        return StartResult(ctx.digest, refs)

    def stored_value(self, ctx: RotationContext) -> str | None:
        value = ctx.io.keyring_get(self.request(ctx))
        if not value:
            ctx.say("The keyring holds no value.")
            return None
        held = ctx.fingerprint(value)
        if ctx.digest and held != ctx.digest:
            ctx.say(f"The keyring holds {held}, not the rotated {ctx.digest}.")
            return None
        ctx.say(f"The keyring holds {held}.")
        return value

    def verify(self, ctx: RotationContext) -> bool:
        return self.stored_value(ctx) is not None

    def complete(self, ctx: RotationContext) -> None:
        self.before_revoke(ctx)
        ctx.step(f"Revoke the old {self.label}")
        since = (
            f" created before {ctx.started_at:%Y-%m-%d %H:%M} UTC"
            if ctx.started_at
            else ""
        )
        browser_step(ctx, self.revoke_link(ctx), f"revoke the old {self.label}{since}")
        ctx.io.keyring_delete(previous_request(self.request(ctx)))
        ctx.say("Removed the _PREVIOUS keyring entry.")
