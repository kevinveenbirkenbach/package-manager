from __future__ import annotations

import os
import shlex
import shutil
from itertools import chain
from typing import TYPE_CHECKING

from pkgmgr.actions.install.installers.base import BaseInstaller

from .conflicts import NixConflictResolver
from .profile import NixProfileInspector
from .retry import GitHubRateLimitRetry, RetryPolicy
from .runner import CommandRunner

if TYPE_CHECKING:
    from pkgmgr.actions.install.context import RepoContext

    from .types import RunResult


class NixFlakeInstaller(BaseInstaller):
    layer = "nix"
    FLAKE_FILE = "flake.nix"

    def __init__(self, policy: RetryPolicy | None = None) -> None:
        self._runner = CommandRunner()
        self._retry = GitHubRateLimitRetry(policy=policy)
        self._profile = NixProfileInspector()
        self._conflicts = NixConflictResolver(self._runner, self._retry, self._profile)

    def supports(self, ctx: RepoContext) -> bool:
        if os.environ.get("PKGMGR_DISABLE_NIX_FLAKE_INSTALLER") == "1":
            if not ctx.quiet:
                print(
                    "[INFO] PKGMGR_DISABLE_NIX_FLAKE_INSTALLER=1 – "
                    "skipping NixFlakeInstaller."
                )
            return False

        if shutil.which("nix") is None:
            return False

        return os.path.exists(os.path.join(ctx.repo_dir, self.FLAKE_FILE))

    def _profile_outputs(self, ctx: RepoContext) -> list[tuple[str, bool]]:
        # (output_name, allow_failure)
        if ctx.identifier in {"pkgmgr", "package-manager"}:
            return [("pkgmgr", False), ("default", True)]
        return [("default", False)]

    def run(self, ctx: RepoContext) -> None:
        if not self.supports(ctx):
            return

        outputs = self._profile_outputs(ctx)

        if not ctx.quiet:
            msg = (
                "[nix] flake detected in "
                f"{ctx.identifier}, ensuring outputs: "
                + ", ".join(name for name, _ in outputs)
            )
            print(msg)

        upgraded = self._upgrade_installed(ctx, outputs) if ctx.force_update else set()
        for output, allow_failure in outputs:
            if output not in upgraded:
                self._install_output(ctx, output, allow_failure)

    def _own_names(
        self, ctx: RepoContext, outputs: list[tuple[str, bool]]
    ) -> dict[str, list[str]]:
        """
        Args:
          ctx: the repository being updated.
          outputs: the flake outputs, each with whether its failure is
            tolerated.

        Returns:
          Per output that the profile holds under a name, the names of its
          entries.
        """
        found = {
            output: self._profile.find_keys_for_output(ctx, self._runner, output)
            for output, _ in outputs
        }
        return {
            output: keys
            for output, keys in found.items()
            if keys and not keys[0].isdigit()
        }

    def _upgrade_installed(
        self, ctx: RepoContext, outputs: list[tuple[str, bool]]
    ) -> set[str]:
        """
        Args:
          ctx: the repository being updated.
          outputs: the flake outputs, each with whether its failure is
            tolerated.

        Returns:
          The outputs that the profile holds under a name. One command
          upgraded their entries in place, because entries of one flake that
          ship the same files cannot be replaced one after the other. A
          failed upgrade keeps the old builds.

        Raises:
          SystemExit: the upgrade failed and one of these outputs is required.
        """
        names = self._own_names(ctx, outputs)
        if not names:
            return set()
        entries = list(chain.from_iterable(names.values()))
        cmd = ["nix", "profile", "upgrade", "--refresh", "--", *entries]
        res = self._retry.run_with_retry(ctx, self._runner, cmd)
        res = self._conflicts.resolve(ctx, cmd, res, upgraded=entries)
        tolerated = all(allow for output, allow in outputs if output in names)
        if res.returncode != 0 and not tolerated:
            failed = ", ".join(entries)
            print(f"[ERROR] Failed to upgrade {failed} (exit {res.returncode})")
            raise SystemExit(res.returncode)
        return set(names)

    def _installable(self, ctx: RepoContext, output: str) -> str:
        return f"{ctx.repo_dir}#{output}"

    def _renew_numbered(
        self, ctx: RepoContext, output: str, install: list[str]
    ) -> RunResult | None:
        """
        Args:
          ctx: the repository being installed.
          output: the flake output.
          install: the nix command that installs it.

        Returns:
          The result of upgrading the entries that a nix before 2.20 knows by
          number, or of installing the output in their place when that fails; the
          old build stays when both fail. None when there are none.
        """
        keys = self._profile.find_keys_for_output(ctx, self._runner, output)
        numbers = [key for key in keys if key.isdigit()]
        if not numbers:
            return None
        upgrade = ["nix", "profile", "upgrade", "--refresh", *numbers]
        res = self._retry.run_with_retry(ctx, self._runner, upgrade)
        if res.returncode == 0:
            return res
        return self._conflicts.replace(ctx, numbers, install)

    def _nix_install(self, ctx: RepoContext, output: str) -> RunResult:
        """
        Args:
          ctx: the repository being installed.
          output: the flake output.

        Returns:
          How nix ended after every way to make room for the output.
        """
        cmd = ["nix", "profile", "install", self._installable(ctx, output)]
        renewed = self._renew_numbered(ctx, output, cmd) if ctx.force_update else None
        if renewed is not None:
            return self._conflicts.resolve(ctx, cmd, renewed)

        if not ctx.quiet:
            print(f"[nix] install: {shlex.join(cmd)}")
        res = self._retry.run_with_retry(ctx, self._runner, cmd)
        res = self._conflicts.resolve(ctx, cmd, res)
        if res.returncode == 0 or ctx.force_update:
            return res
        return self._renew_numbered(ctx, output, cmd) or res

    def _install_output(
        self, ctx: RepoContext, output: str, allow_failure: bool
    ) -> None:
        """
        Args:
          ctx: the repository being installed.
          output: the flake output.
          allow_failure: only warn when it cannot be installed.

        Raises:
          SystemExit: with the exit code of nix, when that is not tolerated.
        """
        res = self._nix_install(ctx, output)
        if res.returncode == 0:
            if not ctx.quiet:
                print(f"[nix] output '{output}' successfully installed.")
            return

        print(
            f"[ERROR] Failed to install Nix flake output '{output}' (exit {res.returncode})"
        )
        if not allow_failure:
            raise SystemExit(res.returncode)

        print(f"[WARNING] Continuing despite failure of optional output '{output}'.")
