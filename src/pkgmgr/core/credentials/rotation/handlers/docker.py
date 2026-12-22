from __future__ import annotations

from ..context import RotationContext
from ..errors import RotationAborted
from ..steps import browser_step, prompt_secret, run_checked
from .base import Handler, StartResult

TOKEN_URLS = {
    "docker.io": "https://app.docker.com/settings/personal-access-tokens",
    "ghcr.io": "https://github.com/settings/tokens",
}


class DockerHandler(Handler):
    kind = "docker"
    summary = "Container registry login token (docker.io, ghcr.io)"
    undo = (
        "The old token stays valid until complete: log in with it again via "
        "`docker login --password-stdin`."
    )
    target_hint = "REGISTRY"
    target_choices = tuple(TOKEN_URLS)

    def start(self, ctx: RotationContext) -> StartResult:
        registry = str(ctx.target)
        ctx.step(f"Create a new {registry} token")
        browser_step(
            ctx,
            TOKEN_URLS[registry],
            "create a new access token with push and pull scope",
        )
        user = ctx.io.ask(f"  {registry} user name: ")
        if not user:
            raise RotationAborted("No user name entered.")
        value = prompt_secret(ctx, f"{registry} token")
        ctx.step(f"Log in to {registry}")
        run_checked(
            ctx,
            ["docker", "login", registry, "--username", user, "--password-stdin"],
            stdin=value,
        )
        return StartResult(ctx.fingerprint(value), {"user": user})

    def verify(self, ctx: RotationContext) -> bool:
        code = ctx.io.run(["docker", "login", str(ctx.target)], stdin="").returncode
        ctx.say(f"docker login {ctx.target} with the stored credentials: exit {code}.")
        return code == 0

    def complete(self, ctx: RotationContext) -> None:
        ctx.step(f"Revoke the old {ctx.target} token")
        since = f" created before {ctx.started_at:%Y-%m-%d}" if ctx.started_at else ""
        browser_step(ctx, TOKEN_URLS[str(ctx.target)], f"revoke the old token{since}")
