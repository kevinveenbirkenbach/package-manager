from __future__ import annotations

from ..context import RotationContext
from ..steps import browser_step, confirm_done
from .base import Handler, StartResult

SESSIONS_URL = "https://claude.ai/settings"


class ClaudeHandler(Handler):
    kind = "claude"
    summary = "Claude Code login session"
    undo = "Old sessions stay valid until complete; log in again with `claude`."

    def start(self, ctx: RotationContext) -> StartResult:
        ctx.step("Log out of Claude Code")
        ctx.say("In a terminal, run: claude /logout")
        confirm_done(ctx, "claude /logout")
        ctx.step("Log in again")
        ctx.say("Start `claude` and finish the login in the browser it opens.")
        confirm_done(ctx, "the new claude login")
        return StartResult()

    def verify(self, ctx: RotationContext) -> bool:
        code = ctx.io.run(["claude", "auth", "status"]).returncode
        if code == 0:
            ctx.say("claude auth status: logged in.")
            return True
        ctx.say(f"claude auth status gave exit {code}; checking by hand.")
        return ctx.io.confirm("  Does `claude` show you logged in?")

    def complete(self, ctx: RotationContext) -> None:
        ctx.step("Revoke the old sessions")
        browser_step(ctx, SESSIONS_URL, "log out every other session and device")
