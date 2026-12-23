from __future__ import annotations

from pathlib import Path
from tempfile import TemporaryDirectory

from ..context import RotationContext
from ..errors import RotationError
from ..steps import gh_json, run_checked, run_tty
from .base import Handler, StartResult

KEY_ALGORITHM = "ed25519"
KEY_EXPIRY = "2y"
LONG_KEY_ID_CHARS = 16
GITHUB_GPG_KEYS = "user/gpg_keys?per_page=100"


def newest_fingerprint(listing: str) -> str | None:
    """
    Args:
        listing: output of gpg --list-secret-keys --with-colons.

    Returns:
        The primary key fingerprint with the latest creation time.
    """
    newest, newest_created, created = None, -1, None
    for line in listing.splitlines():
        fields = line.split(":")
        if fields[0] == "sec" and len(fields) > 5:
            created = int(fields[5]) if fields[5].isdigit() else 0
        elif fields[0] == "fpr" and created is not None and len(fields) > 9:
            if created > newest_created:
                newest, newest_created = fields[9], created
            created = None
    return newest


class GpgHandler(Handler):
    kind = "gpg"
    summary = "GPG signing key: GitHub upload and git user.signingkey"
    undo = (
        "The old key is neither revoked nor removed from GitHub until complete: "
        "set git config --global user.signingkey back to it."
    )
    old_refs = ("old_fingerprint",)

    def _git_config(self, ctx: RotationContext, key: str) -> str:
        return ctx.io.run(["git", "config", "--global", key]).stdout.strip()

    def _uid(self, ctx: RotationContext) -> str:
        name, email = (
            self._git_config(ctx, "user.name"),
            self._git_config(ctx, "user.email"),
        )
        default = f"{name} <{email}>" if name and email else ""
        uid = ctx.io.ask(f"  User ID of the new key [{default}]: ") or default
        if not uid:
            raise RotationError("A user ID is needed for the new key.")
        return uid

    def _uploaded_id(self, ctx: RotationContext, key: str) -> str | None:
        """
        Args:
            ctx: the running rotation.
            key: a fingerprint or long key ID; a trailing ! is ignored.

        Returns:
            The ID of the GitHub key that is key or has it as a subkey, None
            without one.
        """
        wanted = key.rstrip("!")[-LONG_KEY_ID_CHARS:].upper()
        for row in gh_json(ctx, ["gh", "api", GITHUB_GPG_KEYS]):
            held = (row, *(row.get("subkeys") or ()))
            if any(str(item.get("key_id")).upper() == wanted for item in held):
                return str(row["key_id"])
        return None

    def _delete_abandoned(self, ctx: RotationContext) -> None:
        abandoned = ctx.superseded_refs.get("new_fingerprint")
        if not abandoned or abandoned == ctx.refs.get("old_fingerprint"):
            return
        ctx.step("Delete the new key of the abandoned start on GitHub")
        key_id = self._uploaded_id(ctx, abandoned)
        if key_id:
            run_checked(ctx, ["gh", "gpg-key", "delete", key_id, "--yes"])
            ctx.say(f"Deleted {abandoned} from GitHub.")
        else:
            ctx.say(f"{abandoned} is not on GitHub; nothing deleted.")
        ctx.say(
            f"The secret key of {abandoned} stays in the local gpg keyring; "
            "remove it there once nothing signs with it."
        )

    def start(self, ctx: RotationContext) -> StartResult:
        old = self._git_config(ctx, "user.signingkey")
        if old == ctx.superseded_refs.get("new_fingerprint"):
            old = ""
        self._delete_abandoned(ctx)
        uid = self._uid(ctx)
        ctx.step("Generate the new signing key")
        ctx.say("gpg asks for a passphrase through pinentry.")
        run_tty(ctx, ["gpg", "--quick-gen-key", uid, KEY_ALGORITHM, "sign", KEY_EXPIRY])
        listing = run_checked(
            ctx, ["gpg", "--list-secret-keys", "--with-colons", "--", uid]
        ).stdout
        fingerprint = newest_fingerprint(listing)
        if not fingerprint:
            raise RotationError("gpg lists no key for the new user ID.")
        ctx.step("Upload the public key to GitHub")
        public = run_checked(ctx, ["gpg", "--armor", "--export", fingerprint]).stdout
        title = f"pkgmgr-{ctx.io.now():%Y%m%d}"
        run_checked(ctx, ["gh", "gpg-key", "add", "-", "--title", title], stdin=public)
        ctx.step("Switch git to the new key")
        run_checked(ctx, ["git", "config", "--global", "user.signingkey", fingerprint])
        ctx.say(f"git signs with {fingerprint} from now on.")
        return StartResult(
            None, {"old_fingerprint": old or None, "new_fingerprint": fingerprint}
        )

    def verify(self, ctx: RotationContext) -> bool:
        fingerprint = ctx.refs.get("new_fingerprint") or self._git_config(
            ctx, "user.signingkey"
        )
        if not fingerprint:
            ctx.say("No signing key is configured.")
            return False
        with TemporaryDirectory(prefix="pkgmgr-gpg-check-") as repo:
            run_checked(ctx, ["git", "init", "-q", repo])
            code = ctx.io.run_interactive(
                [
                    "git",
                    "-C",
                    repo,
                    "-c",
                    "user.name=pkgmgr",
                    "-c",
                    "user.email=pkgmgr@localhost",
                    "-c",
                    f"user.signingkey={fingerprint}",
                    "commit",
                    "--allow-empty",
                    "-S",
                    "-q",
                    "-m",
                    "pkgmgr gpg rotation check",
                ]
            )
            verified = (
                code == 0
                and ctx.io.run(["git", "-C", repo, "verify-commit", "HEAD"]).returncode
                == 0
            )
        ctx.say(f"Signed throwaway commit verified: {'yes' if verified else 'no'}.")
        return verified

    def complete(self, ctx: RotationContext) -> None:
        old = ctx.refs.get("old_fingerprint")
        ctx.step("Revoke the old signing key")
        if not old:
            ctx.say("No old signing key was recorded; nothing revoked.")
            return
        uploaded = self._uploaded_id(ctx, old)
        with TemporaryDirectory(prefix="pkgmgr-gpg-revoke-") as tmp:
            certificate = str(Path(tmp) / "revoke.asc")
            run_tty(ctx, ["gpg", "--output", certificate, "--gen-revoke", old])
            run_checked(ctx, ["gpg", "--import", certificate])
        ctx.step("Delete the old key on GitHub")
        if uploaded:
            run_checked(ctx, ["gh", "gpg-key", "delete", uploaded, "--yes"])
        else:
            ctx.say(f"No GitHub key matches {old}; nothing deleted.")
        ctx.say(
            f"If the old key is on a keyserver, publish the revocation: gpg --send-keys {old}"
        )
