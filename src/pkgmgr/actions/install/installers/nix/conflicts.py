from __future__ import annotations

from collections.abc import Collection
from typing import TYPE_CHECKING

from .profile import NixProfileInspector
from .profile.matcher import entry_from_same_repository
from .retry import GitHubRateLimitRetry
from .runner import CommandRunner
from .textparse import conflicting_store_paths

if TYPE_CHECKING:
    from pkgmgr.actions.install.context import RepoContext

    from .types import RunResult


class NixConflictResolver:
    """
    Makes room in the profile for a package of the same repository. Packages of
    other repositories stay, and so does the old build when the new one fails.
    """

    def __init__(
        self,
        runner: CommandRunner,
        retry: GitHubRateLimitRetry,
        profile: NixProfileInspector,
    ) -> None:
        self._runner = runner
        self._retry = retry
        self._profile = profile

    def replace(self, ctx: RepoContext, keys: list[str], cmd: list[str]) -> RunResult:
        """
        Args:
          ctx: the repository being installed.
          keys: the profile entries that make room for it.
          cmd: the nix command that installs or upgrades it.

        Returns:
          The result of that command. When it fails, the entries are back.
        """
        remove = ["nix", "profile", "remove", "--", *keys]
        removed = self._runner.run(ctx, remove, allow_failure=True)
        result = self._retry.run_with_retry(ctx, self._runner, cmd)
        if result.returncode != 0 and removed.returncode == 0:
            back = ["nix", "profile", "rollback"]
            self._runner.run(ctx, back, allow_failure=True)
        return result

    def _older_entries(
        self, ctx: RepoContext, failed: RunResult, upgraded: Collection[str]
    ) -> list[str]:
        """
        Args:
          ctx: the repository being installed.
          failed: the result of the nix command that failed.
          upgraded: the profile entries that this command upgrades.

        Returns:
          The other entries of the same repository that ship the reported file.
          An entry of another repository is only named to the user.
        """
        paths = conflicting_store_paths(f"{failed.stdout}\n{failed.stderr}")
        if not paths:
            return []
        older = []
        for entry in self._profile.find_entries_for_store_paths(
            ctx, self._runner, paths
        ):
            if entry.key in upgraded:
                continue
            if entry_from_same_repository(entry, ctx.repo_dir, ctx.repo):
                older.append(entry.key)
            else:
                origin = entry.origin or "a store path"
                print(
                    f"[nix] {entry.key} from {origin} ships the same file and "
                    f"stays. If it may go, run 'nix profile remove {entry.key}' and "
                    "repeat."
                )
        return older

    def resolve(
        self,
        ctx: RepoContext,
        cmd: list[str],
        result: RunResult,
        upgraded: Collection[str] = (),
    ) -> RunResult:
        """
        Args:
          ctx: the repository being installed.
          cmd: the nix command that installs or upgrades it.
          result: what the command returned.
          upgraded: the profile entries that the command upgrades.

        Returns:
          The same result, or that of a repetition without the entries that an
          older origin of the repository left, such as a moved checkout, when
          they ship the same file. After a failure every entry is there.
        """
        keys: list[str] = []
        while result.returncode != 0:
            older = self._older_entries(ctx, result, upgraded)
            found = [key for key in older if key not in keys]
            if not found:
                break
            keys += found
            print(f"[nix] replacing the older entries {', '.join(keys)}")
            result = self.replace(ctx, keys, cmd)
        return result
