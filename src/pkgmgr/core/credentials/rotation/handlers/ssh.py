from __future__ import annotations

from pathlib import Path

from ..context import RotationContext
from ..errors import RotationError
from ..steps import gh_json, run_checked, run_tty
from .base import Handler, StartResult

DEFAULT_OLD_KEY = "~/.ssh/id_ed25519.pub"
NEW_KEY_TEMPLATE = "~/.ssh/id_ed25519_{today}"
GITHUB_AUTHENTICATED_EXIT = 1


def _material(text: str) -> str:
    return " ".join(text.split()[:2])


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
        try:
            material = _material(old_pub.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            ctx.say(f"Cannot read {old_pub}; complete will delete no GitHub key.")
            return None
        for key in gh_json(ctx, ["gh", "api", "user/keys"]):
            if _material(str(key.get("key", ""))) == material:
                ctx.say(f"Old key on GitHub: id {key.get('id')} ({key.get('title')}).")
                return int(key["id"])
        ctx.say(f"No GitHub key matches {old_pub}; complete will delete none.")
        return None

    def start(self, ctx: RotationContext) -> StartResult:
        today = ctx.io.now().strftime("%Y%m%d")
        path = self._new_path(ctx, today)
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
        run_checked(ctx, ["gh", "ssh-key", "delete", str(old_id), "--yes"])
        ctx.say(
            f"Deleted GitHub key {old_id}; remove the old private key file once nothing uses it."
        )
