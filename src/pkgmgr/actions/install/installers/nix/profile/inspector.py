from __future__ import annotations

from collections.abc import Collection
from typing import TYPE_CHECKING, Any

from .matcher import entry_from_other_flake, entry_matches_output
from .models import NixProfileEntry
from .normalizer import normalize_elements
from .parser import parse_profile_list_json
from .result import extract_stdout_text

if TYPE_CHECKING:
    # Keep these as TYPE_CHECKING-only to avoid runtime import cycles.
    from pkgmgr.actions.install.context import RepoContext
    from pkgmgr.core.command.runner import CommandRunner


class NixProfileInspector:
    """
    Reads the user's Nix profile. Its entries are named by their key: a name,
    or a number in the profile of a nix before 2.20.
    """

    def list_json(self, ctx: RepoContext, runner: CommandRunner) -> dict[str, Any]:
        cmd = ["nix", "profile", "list", "--json"]
        res = runner.run(ctx, cmd, allow_failure=False)
        raw = extract_stdout_text(res)
        return parse_profile_list_json(raw) if raw else {}

    def find_keys_for_output(
        self, ctx: RepoContext, runner: CommandRunner, output: str
    ) -> list[str]:
        """
        Args:
          ctx: the repository being installed.
          runner: runs the nix command.
          output: the flake output.

        Returns:
          The keys of the entries for output that came from this checkout.
        """
        return [
            entry.key
            for entry in normalize_elements(self.list_json(ctx, runner))
            if not entry_from_other_flake(entry, ctx.repo_dir)
            and entry_matches_output(entry, output)
        ]

    def find_entries_for_store_paths(
        self, ctx: RepoContext, runner: CommandRunner, paths: Collection[str]
    ) -> list[NixProfileEntry]:
        """
        Args:
          ctx: the repository being installed.
          runner: runs the nix command.
          paths: store paths, as a conflict report names them.

        Returns:
          The entries that hold one of these builds, whatever their origin.
        """
        return [
            entry
            for entry in normalize_elements(self.list_json(ctx, runner))
            if not set(paths).isdisjoint(entry.store_paths)
        ]
