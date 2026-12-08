from __future__ import annotations

import re
from pathlib import Path

from ...context import RotationContext
from ...errors import RotationError
from ...state import digest
from ...steps import browser_step, set_github_secret
from ..base import StartResult

APPS_URL = "https://github.com/settings/apps"
CLIENT_ID_SECRET = "BOT_APP_CLIENT_ID"
PRIVATE_KEY_SECRET = "BOT_APP_PRIVATE_KEY"
APP_SECRETS = (CLIENT_ID_SECRET, PRIVATE_KEY_SECRET)
CLIENT_ID = re.compile(r"^[A-Za-z0-9.]+$")


def app_url(ctx: RotationContext) -> str:
    return ctx.options.app_url or ctx.refs.get("app_url") or APPS_URL


def _read_private_key(ctx: RotationContext) -> str:
    path = Path(ctx.io.ask("  Path of the downloaded .pem file: ")).expanduser()
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise RotationError(f"Cannot read {path}.") from exc
    if "PRIVATE KEY-----" not in text:
        raise RotationError(f"{path} holds no PEM private key.")
    ctx.say(f"Read the private key: {digest(text)}")
    return text


def start(ctx: RotationContext) -> StartResult:
    url = app_url(ctx)
    ctx.step("Generate a new private key for the GitHub App")
    browser_step(ctx, url, "click 'Generate a private key' and save the .pem file")
    client_id = ctx.io.ask("  Client ID of the App: ")
    if not CLIENT_ID.match(client_id):
        raise RotationError("That is no GitHub App client ID.")
    key = _read_private_key(ctx)
    ctx.step(f"Set {CLIENT_ID_SECRET} and {PRIVATE_KEY_SECRET} in {len(ctx.repos)} repositories")
    set_github_secret(ctx, CLIENT_ID_SECRET, client_id)
    set_github_secret(ctx, PRIVATE_KEY_SECRET, key)
    ctx.say("Delete the downloaded .pem file once complete has run.")
    return StartResult(digest(key), {"repos": list(ctx.repos), "app_url": url})


def complete(ctx: RotationContext) -> None:
    ctx.step("Delete the old private key of the GitHub App")
    since = f"{ctx.started_at:%Y-%m-%d}" if ctx.started_at else "the last start"
    browser_step(ctx, app_url(ctx), f"delete every private key but the one generated on {since}")
