from __future__ import annotations

import base64
import binascii
import hashlib
import re
from pathlib import Path

from ...context import RotationContext
from ...errors import RotationError
from ...steps import browser_step, run_checked, set_github_secret
from ..base import StartResult

APPS_URL = "https://github.com/settings/apps"
CLIENT_ID_SECRET = "BOT_APP_CLIENT_ID"
PRIVATE_KEY_SECRET = "BOT_APP_PRIVATE_KEY"
APP_SECRETS = (CLIENT_ID_SECRET, PRIVATE_KEY_SECRET)
CLIENT_ID = re.compile(r"^[A-Za-z0-9.]+$")
PUBLIC_KEY_PEM = re.compile(
    r"-----BEGIN PUBLIC KEY-----(?P<body>[A-Za-z0-9+/=\s]+)-----END PUBLIC KEY-----"
)


def app_url(ctx: RotationContext) -> str:
    return ctx.options.app_url or ctx.refs.get("app_url") or APPS_URL


def public_key_fingerprint(public_pem: str) -> str:
    """
    Args:
        public_pem: a SubjectPublicKeyInfo PEM, as `openssl pkey -pubout` prints it.

    Returns:
        "SHA256:" plus the base64 SHA-256 of the DER public key, the
        fingerprint GitHub lists beside every private key of an App.

    Raises:
        RotationError: the text holds no public key.
    """
    match = PUBLIC_KEY_PEM.search(public_pem)
    try:
        der = (
            base64.b64decode("".join(match.group("body").split()), validate=True)
            if match
            else b""
        )
    except binascii.Error:
        der = b""
    if not der:
        raise RotationError("openssl printed no public key.")
    return "SHA256:" + base64.b64encode(hashlib.sha256(der).digest()).decode("ascii")


def _read_private_key(ctx: RotationContext) -> str:
    path = Path(ctx.io.ask("  Path of the downloaded .pem file: ")).expanduser()
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        raise RotationError(f"Cannot read {path}.") from exc
    if "PRIVATE KEY-----" not in text:
        raise RotationError(f"{path} holds no PEM private key.")
    ctx.say(f"Read the private key: {ctx.fingerprint(text)}")
    return text


def start(ctx: RotationContext) -> StartResult:
    url = app_url(ctx)
    ctx.step("Generate a new private key for the GitHub App")
    browser_step(ctx, url, "click 'Generate a private key' and save the .pem file")
    client_id = ctx.io.ask("  Client ID of the App: ")
    if not CLIENT_ID.match(client_id):
        raise RotationError("That is no GitHub App client ID.")
    key = _read_private_key(ctx)
    public = run_checked(ctx, ["openssl", "pkey", "-pubout"], stdin=key).stdout
    fingerprint = public_key_fingerprint(public)
    ctx.say(f"GitHub lists this key as {fingerprint}.")
    ctx.step(
        f"Set {CLIENT_ID_SECRET} and {PRIVATE_KEY_SECRET} in {len(ctx.repos)} repositories"
    )
    set_github_secret(ctx, CLIENT_ID_SECRET, client_id)
    set_github_secret(ctx, PRIVATE_KEY_SECRET, key)
    ctx.say("Delete the downloaded .pem file once complete has run.")
    refs = {"repos": list(ctx.repos), "app_url": url, "key_fingerprint": fingerprint}
    return StartResult(ctx.fingerprint(key), refs)


def complete(ctx: RotationContext) -> None:
    ctx.step("Delete the old private key of the GitHub App")
    kept = ctx.refs.get("key_fingerprint")
    if not kept:
        raise RotationError(
            "No fingerprint of the stored key was recorded; run start --force again."
        )
    browser_step(
        ctx, app_url(ctx), f"delete every private key except the one listed as {kept}"
    )
