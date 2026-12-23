from __future__ import annotations

from pkgmgr.core.credentials.types import TokenRequest

from ...context import RotationContext
from .base import KeyringTokenHandler


class PypiHandler(KeyringTokenHandler):
    kind = "pypi"
    summary = "PyPI API token that pkgmgr publish reads from the keyring"
    label = "PyPI API token (scope it to the project)"
    issue_url = "https://pypi.org/manage/account/token/"
    revoke_url = "https://pypi.org/manage/account/"

    def request(self, ctx: RotationContext) -> TokenRequest:
        return TokenRequest(provider_kind="pypi", host="pypi.org", owner=None)

    def tries(self, target: str | None) -> bool:
        return False

    def verify(self, ctx: RotationContext) -> bool:
        if not super().verify(ctx):
            return False
        ctx.say(
            "PyPI offers no token check without an upload; the next pkgmgr publish proves it."
        )
        return True
