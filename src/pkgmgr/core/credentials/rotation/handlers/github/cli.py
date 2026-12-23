from __future__ import annotations

from ...context import RotationContext
from ...envfiles import GhoTokenMatcher
from ...errors import RotationError
from ...steps import browser_step, require_no_stale, run_tty, sweep_env_files
from ..base import Handler, StartResult

HOST = "github.com"
APPLICATIONS_URL = "https://github.com/settings/applications"


class GhCliHandler(Handler):
    kind = "gh-cli"
    summary = "GitHub CLI OAuth token (gho_) and its copies in env files"
    revokes_at_start = True
    undo = (
        "Revoking the GitHub CLI app ends every gh token, so there is no old one to "
        "return to: run `gh auth login --web` again and rerun start (--force once a rotation is pending) to sweep env files."
    )
    old_refs = ("previous_digest",)

    def _token(self, ctx: RotationContext) -> str:
        result = ctx.io.run(["gh", "auth", "token", "--hostname", HOST])
        return result.stdout.strip() if result.returncode == 0 else ""

    def start(self, ctx: RotationContext) -> StartResult:
        old = self._token(ctx)
        if "previous_digest" not in ctx.refs:
            ctx.refs["previous_digest"] = ctx.fingerprint(old) if old else None
        ctx.refs["roots"] = list(ctx.roots)
        ctx.step("Revoke the GitHub CLI authorization")
        ctx.say(
            "GitHub revokes every gh token of the app at once, so this comes first."
        )
        browser_step(
            ctx, APPLICATIONS_URL, "revoke 'GitHub CLI' under Authorized OAuth Apps"
        )
        ctx.step("Log in again; gh opens the browser for the device code")
        run_tty(ctx, ["gh", "auth", "login", "--web", "--hostname", HOST])
        new = self._token(ctx)
        if not new:
            raise RotationError("gh holds no token after the login.")
        ctx.digest = ctx.fingerprint(new)
        ctx.step("Sweep env files for gho_ tokens")
        sweep_env_files(ctx, GhoTokenMatcher(), new)
        return StartResult(ctx.digest, dict(ctx.refs))

    def verify(self, ctx: RotationContext) -> bool:
        code = ctx.io.run(["gh", "auth", "status", "--hostname", HOST]).returncode
        ctx.say(f"gh auth status: exit {code}.")
        return code == 0

    def complete(self, ctx: RotationContext) -> None:
        new = self._token(ctx)
        if not new:
            raise RotationError("gh holds no token; run `gh auth login --web` first.")
        ctx.step("Check env files for revoked gho_ tokens")
        require_no_stale(ctx, *sweep_env_files(ctx, GhoTokenMatcher(), new))
        ctx.say("The old token was revoked at start; nothing else to revoke.")
