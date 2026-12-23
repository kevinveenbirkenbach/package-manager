from __future__ import annotations

import os
from typing import Any

from pkgmgr.core.credentials.store_keys import env_var_candidates
from pkgmgr.core.credentials.types import TokenRequest

from ...context import RotationContext
from .base import KeyringTokenHandler

GH_ENV_NAMES = ("GH_TOKEN", "GITHUB_TOKEN")


class PkgmgrTokenHandler(KeyringTokenHandler):
    kind = "pkgmgr-token"
    summary = "GitHub token pkgmgr keeps in the keyring (PKGMGR_TOKEN, GITHUB_TOKEN, GH_TOKEN)"
    label = "GitHub personal access token"
    issue_url = "https://github.com/settings/personal-access-tokens/new"
    revoke_url = "https://github.com/settings/personal-access-tokens"

    def request(self, ctx: RotationContext) -> TokenRequest:
        return TokenRequest(provider_kind="github", host="github.com", owner=None)

    def after_store(self, ctx: RotationContext, value: str) -> dict[str, Any]:
        names = (*env_var_candidates("github", "github.com", None), *GH_ENV_NAMES)
        overriding = [name for name in names if os.environ.get(name)]
        if overriding:
            ctx.say(
                "Set in this shell and read before the keyring: "
                + ", ".join(overriding)
                + "; update or unset them."
            )
        return {}

    def verify(self, ctx: RotationContext) -> bool:
        value = self.stored_value(ctx)
        if value is None:
            return False
        code = ctx.io.run(
            ["gh", "api", "user", "--hostname", "github.com", "--silent"],
            env={"GH_TOKEN": value},
        ).returncode
        ctx.say(f"gh api user on github.com with the new token: exit {code}.")
        return code == 0
