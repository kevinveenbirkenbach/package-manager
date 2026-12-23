from __future__ import annotations

from pathlib import Path

from ..context import RotationContext
from ..errors import RotationError
from ..steps import gh_json, run_checked, run_tty
from .base import Handler, StartResult

DEFAULT_OLD_KEY = "~/.ssh/id_ed25519.pub"
NEW_KEY_TEMPLATE = "~/.ssh/id_ed25519_{today}"
GITHUB_AUTHENTICATED_EXIT = 1
KEYS_URL = "https://github.com/settings/keys"


def _material(text: str) -> str:
    return " ".join(text.split()[:2])


def _read_material(public_key: Path) -> str | None:
    try:
        return _material(public_key.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError):
        return None


def _github_keys(ctx: RotationContext) -> list[dict]:
    return gh_json(ctx, ["gh", "api", "user/keys?per_page=100"])


def _github_key(ctx: RotationContext, material: str) -> dict | None:
    for key in _github_keys(ctx):
        if _material(str(key.get("key", ""))) == material:
            return key
    return None


class SshHandler(Handler):
    kind = "ssh"
    summary = "SSH key registered on GitHub (ed25519)"
    undo = (
        "The old key stays on GitHub until complete: point IdentityFile back at it "
        "and remove the new one with `gh ssh-key delete`."
    )
    old_refs = ("old_key_id",)

    def _new_path(self, ctx: RotationContext, today: str) -> Path:
        path = Path(
            ctx.options.key_path or NEW_KEY_TEMPLATE.format(today=today)
        ).expanduser()
        if path.exists() or Path(f"{path}.pub").exists():
            raise RotationError(f"{path} exists; pass another --key-path.")
        return path

    def _old_key_id(self, ctx: RotationContext) -> int | None:
        old_pub = Path(ctx.options.old_key or DEFAULT_OLD_KEY).expanduser()
        material = _read_material(old_pub)
        if material is None:
            ctx.say(f"Cannot read {old_pub}; complete will delete no GitHub key.")
            return None
        key = _github_key(ctx, material)
        if key is None:
            ctx.say(f"No GitHub key matches {old_pub}; complete will delete none.")
            return None
        ctx.say(f"Old key on GitHub: id {key.get('id')} ({key.get('title')}).")
        return int(key["id"])

    def _name_abandoned(self, ctx: RotationContext) -> None:
        path = ctx.superseded_refs.get("key_path")
        if not path:
            return
        ctx.step("Find the new key of the abandoned start on GitHub")
        material = _read_material(Path(f"{path}.pub"))
        key = _github_key(ctx, material) if material else None
        if key:
            ctx.say(
                f"{path} still has access: once nothing uses it, remove it with "
                f"`gh ssh-key delete {key['id']}`."
            )
        else:
            ctx.say(
                f"Cannot find {path} there: if `gh ssh-key list` shows it, remove it "
                "with `gh ssh-key delete ID`."
            )

    def start(self, ctx: RotationContext) -> StartResult:
        today = ctx.io.now().strftime("%Y%m%d")
        path = self._new_path(ctx, today)
        self._name_abandoned(ctx)
        ctx.step(f"Generate {path}")
        ctx.say("ssh-keygen asks for a passphrase in your terminal.")
        run_tty(
            ctx,
            [
                "ssh-keygen",
                "-t",
                "ed25519",
                "-f",
                str(path),
                "-C",
                f"pkgmgr-rotate-{today}",
            ],
        )
        ctx.step("Find the old key on GitHub")
        old_id = self._old_key_id(ctx)
        ctx.step("Add the new public key to GitHub")
        run_checked(
            ctx, ["gh", "ssh-key", "add", f"{path}.pub", "--title", f"pkgmgr-{today}"]
        )
        ctx.say(f"Point IdentityFile in ~/.ssh/config at {path} once verify passes.")
        return StartResult(None, {"key_path": str(path), "old_key_id": old_id})

    def verify(self, ctx: RotationContext) -> bool:
        key = ctx.options.key_path or ctx.refs.get("key_path")
        argv = ["ssh", "-T"]
        if key:
            argv += ["-i", str(Path(key).expanduser()), "-o", "IdentitiesOnly=yes"]
        code = ctx.io.run_interactive([*argv, "git@github.com"])
        ctx.say(
            f"ssh -T git@github.com: exit {code} (1 means authenticated, 255 refused)."
        )
        return code == GITHUB_AUTHENTICATED_EXIT

    def complete(self, ctx: RotationContext) -> None:
        ctx.step("Delete the old key on GitHub")
        old_id = ctx.refs.get("old_key_id")
        if old_id is None:
            ctx.say("No old GitHub key id was recorded; nothing deleted.")
            return
        gone = ctx.io.run(["gh", "ssh-key", "delete", str(old_id), "--yes"])
        if gone.returncode == 0:
            ctx.say(f"Deleted GitHub key {old_id}.")
        elif any(key.get("id") == old_id for key in _github_keys(ctx)):
            raise RotationError(
                f"GitHub still has the old key {old_id}: delete it on {KEYS_URL} and "
                "run complete again."
            )
        else:
            ctx.say(f"GitHub has no key {old_id} any more; nothing deleted.")
        ctx.say("Remove the old private key file once nothing uses it.")
