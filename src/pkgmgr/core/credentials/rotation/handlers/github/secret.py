from __future__ import annotations

import re

from ...context import RotationContext
from ...errors import RotationError
from ...steps import (
    browser_step,
    confirm_done,
    github_secret_updated,
    prompt_secret,
    set_github_secret,
)
from ..base import Handler, StartResult
from ..docker import TOKEN_URLS
from . import app as github_app

NAME_PATTERN = re.compile(r"^[A-Z_][A-Z0-9_]*$")
ISSUER_URLS = (
    ("DOCKERHUB_TOKEN", TOKEN_URLS["docker.io"]),
    ("CI_SYNC_MAIN_TOKEN", "https://github.com/settings/personal-access-tokens"),
    ("SCORECARD_TOKEN", "https://github.com/settings/tokens"),
)


def issuer_url(name: str) -> str | None:
    return next((url for secret, url in ISSUER_URLS if secret == name), None)


class GithubSecretHandler(Handler):
    kind = "github-secret"
    summary = (
        "GitHub Actions secret set in every --repo; BOT_APP_* rotates a GitHub App key"
    )
    undo = (
        "The old value stays valid where it was issued until complete; set it "
        "again with start, or restore it at its issuer."
    )
    target_hint = "NAME"

    def check_target(self, target: str | None) -> None:
        super().check_target(target)
        if not NAME_PATTERN.match(str(target)):
            raise RotationError(f"'{target}' is no GitHub secret name (A-Z, 0-9, _).")

    def _require_repos(self, ctx: RotationContext) -> None:
        if not ctx.repos:
            raise RotationError("github-secret needs at least one --repo OWNER/REPO.")

    def _is_app(self, ctx: RotationContext) -> bool:
        return ctx.target in github_app.APP_SECRETS

    def tries(self, target: str | None) -> bool:
        return False

    def start(self, ctx: RotationContext) -> StartResult:
        self._require_repos(ctx)
        if self._is_app(ctx):
            return github_app.start(ctx)
        name = str(ctx.target)
        ctx.step(f"Create the new {name}")
        url = issuer_url(name)
        if url:
            browser_step(ctx, url, f"create a new value for {name}")
        else:
            ctx.say(
                f"No issuer URL is known for {name}; create the new value where the old one came from."
            )
            confirm_done(ctx, f"create a new value for {name}")
        value = prompt_secret(ctx, name)
        ctx.step(f"Set {name} in {len(ctx.repos)} repositories")
        set_github_secret(ctx, name, value)
        return StartResult(ctx.fingerprint(value), {"repos": list(ctx.repos)})

    def verify(self, ctx: RotationContext) -> bool:
        self._require_repos(ctx)
        names = github_app.APP_SECRETS if self._is_app(ctx) else (str(ctx.target),)
        results = [github_secret_updated(ctx, name) for name in names]
        return all(results)

    def complete(self, ctx: RotationContext) -> None:
        if self._is_app(ctx):
            github_app.complete(ctx)
            return
        name = str(ctx.target)
        ctx.step(f"Revoke the old {name}")
        url = issuer_url(name)
        since = f" created before {ctx.started_at:%Y-%m-%d}" if ctx.started_at else ""
        if url:
            browser_step(ctx, url, f"revoke the old value{since}")
            return
        ctx.say(f"Revoke the old value of {name}{since} where it was issued.")
        confirm_done(ctx, f"revoke the old {name}")
