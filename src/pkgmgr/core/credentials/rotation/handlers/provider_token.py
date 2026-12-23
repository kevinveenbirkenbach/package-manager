from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from ..context import RotationContext
from ..errors import RotationError
from ..inventory import read_value, require_writable, write_value
from ..steps import browser_step, confirm_done, prompt_secret
from .base import Handler, StartResult

BOTFATHER_URL = "https://t.me/BotFather"
TELEGRAM_API = "https://api.telegram.org"
ROBOT_SETTINGS_URL = "https://robot.hetzner.com/preferences/index"
ROBOT_WEBSERVICE_URL = "https://robot-ws.your-server.de/server"
HETZNER_USER_KEY = "HETZNER_ROBOT_USER"
HETZNER_PASSWORD_KEY = "HETZNER_ROBOT_PASSWORD"
HTTP_OK = 200
HTTP_NOT_FOUND = 404


def _verify_telegram(ctx: RotationContext, path: Path, key: str) -> bool:
    token = read_value(path, key)
    status = ctx.io.http_status(f"{TELEGRAM_API}/bot{token}/getMe")
    ctx.say(f"Telegram getMe: HTTP {status}.")
    return status == HTTP_OK


def _verify_hetzner(ctx: RotationContext, path: Path, key: str) -> bool:
    user = read_value(path, key if ctx.target == HETZNER_USER_KEY else HETZNER_USER_KEY)
    password = read_value(
        path, key if ctx.target == HETZNER_PASSWORD_KEY else HETZNER_PASSWORD_KEY
    )
    status = ctx.io.http_status(ROBOT_WEBSERVICE_URL, basic_auth=(user, password))
    ctx.say(
        f"Hetzner Robot webservice: HTTP {status} (200 or 404 means authenticated)."
    )
    return status in (HTTP_OK, HTTP_NOT_FOUND)


@dataclass(frozen=True)
class ProviderGuide:
    label: str
    url: str
    action: str
    verify: Callable[[RotationContext, Path, str], bool]


GUIDES = {
    "TELEGRAM_BOT_TOKEN": ProviderGuide(
        "Telegram bot token",
        BOTFATHER_URL,
        "send /revoke, pick the bot and copy the new token; the old one stops working at once",
        _verify_telegram,
    ),
    HETZNER_PASSWORD_KEY: ProviderGuide(
        "Hetzner Robot webservice password",
        ROBOT_SETTINGS_URL,
        "open 'Webservice and app settings' and set a new password; the old one stops working at once",
        _verify_hetzner,
    ),
    HETZNER_USER_KEY: ProviderGuide(
        "Hetzner Robot webservice user",
        ROBOT_SETTINGS_URL,
        "open 'Webservice and app settings' and create the new webservice user",
        _verify_hetzner,
    ),
}


class ProviderTokenHandler(Handler):
    kind = "provider-token"
    summary = (
        "Provider credential in a YAML inventory file (Telegram bot, Hetzner Robot)"
    )
    undo = "The provider ends the old value at once: issue another one and run start again."
    target_hint = "NAME"
    target_choices = tuple(GUIDES)
    revokes_at_start = True
    old_refs = ("previous_digest",)

    def _location(self, ctx: RotationContext) -> tuple[Path, str]:
        file = ctx.options.inventory_file or ctx.refs.get("inventory_file")
        if not file:
            raise RotationError("provider-token needs --inventory-file PATH.")
        key = ctx.options.key or ctx.refs.get("key") or str(ctx.target)
        return Path(file).expanduser(), key

    def start(self, ctx: RotationContext) -> StartResult:
        path, key = self._location(ctx)
        old = read_value(path, key)
        require_writable(path)
        guide = GUIDES[str(ctx.target)]
        ctx.step(f"Issue the new {guide.label}")
        browser_step(ctx, guide.url, guide.action)
        value = prompt_secret(ctx, guide.label)
        ctx.step(f"Write it to {key} in {path}")
        write_value(path, key, value)
        ctx.say(f"Replaced {key} in place; no other line changed.")
        previous = ctx.fingerprint(old) if old else None
        refs = {"inventory_file": str(path), "key": key, "previous_digest": previous}
        return StartResult(ctx.fingerprint(value), refs)

    def verify(self, ctx: RotationContext) -> bool:
        path, key = self._location(ctx)
        return GUIDES[str(ctx.target)].verify(ctx, path, key)

    def complete(self, ctx: RotationContext) -> None:
        path, _key = self._location(ctx)
        ctx.step("Roll the new value out")
        ctx.say(
            f"The provider ended the old value at start; deploy {path} so every host uses the new one."
        )
        confirm_done(ctx, f"deploying {path}")
