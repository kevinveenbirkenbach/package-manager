# src/pkgmgr/actions/install/pipeline.py

"""
Installation pipeline orchestration for repositories.
"""

from __future__ import annotations

import os
import shutil
from collections.abc import Sequence
from dataclasses import dataclass

from pkgmgr.actions.install.context import RepoContext
from pkgmgr.actions.install.installers.base import BaseInstaller
from pkgmgr.actions.install.layers import (
    CliLayer,
    classify_command_layer,
    layer_priority,
)
from pkgmgr.core.command.ink import create_ink, venv_link
from pkgmgr.core.command.resolve import command_names, resolve_command_for_repo


@dataclass
class CommandState:
    command: str | None
    layer: CliLayer | None


def _forget_command(repo: dict) -> None:
    """
    Args:
        repo: the repository entry; its unresolved command is dropped so the
            next resolve auto-detects it, but an explicit command: null stays,
            as it declares the repository has no command at all.
    """
    if "command" in repo and repo["command"] is not None:
        del repo["command"]


class CommandResolver:
    def __init__(self, ctx: RepoContext) -> None:
        self._ctx = ctx

    def _venv_link(self) -> str | None:
        return venv_link(self._ctx.repo, self._ctx.identifier, self._ctx.bin_dir)

    def resolve(self) -> CommandState:
        repo = self._ctx.repo
        identifier = self._ctx.identifier
        repo_dir = self._ctx.repo_dir

        try:
            cmd = resolve_command_for_repo(
                repo=repo,
                repo_identifier=identifier,
                repo_dir=repo_dir,
            )
        except SystemExit:
            cmd = None

        if not cmd or cmd == self._venv_link():
            return CommandState(command=None, layer=None)

        layer = classify_command_layer(cmd, repo_dir)
        return CommandState(command=cmd, layer=layer)

    def resolve_after(self, installer: BaseInstaller) -> CommandState:
        """
        Args:
            installer: the hook that has just installed the repository.

        Returns:
            The command it brought. An older link into the repository's own
            virtual environment would hide that one, so it goes first. It comes
            back when there is no other command, for example because the hook
            wrote through the link.
        """
        link = self._venv_link()
        old = os.readlink(link) if link and not self._ctx.preview else ""
        if old:
            os.remove(link)
        state = self.resolve()
        if state.command:
            return state
        command = installer.program(self._ctx)
        ctx = self._ctx
        names = command_names(ctx.repo, ctx.identifier, ctx.repo_dir)
        works = shutil.which(old) and not command
        if works and not any(map(shutil.which, names)):
            os.symlink(old, link)
        return CommandState(command=command, layer=None)


class InstallationPipeline:
    def __init__(self, installers: Sequence[BaseInstaller]) -> None:
        self._installers = list(installers)

    def run(self, ctx: RepoContext) -> None:
        repo = ctx.repo
        repo_dir = ctx.repo_dir
        identifier = ctx.identifier
        repositories_base_dir = ctx.repositories_base_dir
        bin_dir = ctx.bin_dir
        all_repos = ctx.all_repos
        quiet = ctx.quiet
        preview = ctx.preview

        resolver = CommandResolver(ctx)
        state = resolver.resolve()

        if state.command:
            repo["command"] = state.command
            create_ink(
                repo,
                repositories_base_dir,
                bin_dir,
                all_repos,
                quiet=quiet,
                preview=preview,
            )
        else:
            _forget_command(repo)

        attempted: list[str] = []

        for installer in self._installers:
            layer_name = getattr(installer, "layer", None)

            if layer_name is None:
                if self._run_installer(installer, ctx, identifier, repo_dir, quiet):
                    return
                attempted.append(installer.__class__.__name__)
                continue

            try:
                installer_layer = CliLayer(layer_name)
            except ValueError:
                installer_layer = None

            if state.layer is not None and installer_layer is not None:
                current_prio = layer_priority(state.layer)
                installer_prio = layer_priority(installer_layer)

                if current_prio < installer_prio:
                    if not quiet:
                        print(
                            "[pkgmgr] Skipping installer "
                            f"{installer.__class__.__name__} for {identifier} – "
                            f"CLI already provided by layer {state.layer.value!r}."
                        )
                    continue

                if current_prio == installer_prio and not ctx.force_update:
                    if not quiet:
                        print(
                            "[pkgmgr] Skipping installer "
                            f"{installer.__class__.__name__} for {identifier} – "
                            f"layer {installer_layer.value!r} is already loaded."
                        )
                    continue

            if not installer.supports(ctx):
                continue

            if not quiet:
                if (
                    ctx.force_update
                    and state.layer is not None
                    and installer_layer == state.layer
                ):
                    print(
                        f"[pkgmgr] Running installer {installer.__class__.__name__} "
                        f"for {identifier} in '{repo_dir}' (upgrade requested)..."
                    )
                else:
                    print(
                        f"[pkgmgr] Running installer {installer.__class__.__name__} "
                        f"for {identifier} in '{repo_dir}'..."
                    )

            if not self._run_installer(installer, ctx, identifier, repo_dir, quiet):
                attempted.append(installer.__class__.__name__)
                if not quiet:
                    print(
                        f"[pkgmgr] {installer.__class__.__name__} installed nothing "
                        f"for {identifier}; falling back to the next hook."
                    )
                continue

            new_state = resolver.resolve_after(installer)
            if new_state.command:
                repo["command"] = new_state.command
                create_ink(
                    repo,
                    repositories_base_dir,
                    bin_dir,
                    all_repos,
                    quiet=quiet,
                    preview=preview,
                )
            else:
                _forget_command(repo)

            return

        if attempted:
            raise SystemExit(
                f"every installation hook failed for {identifier}: "
                f"{', '.join(attempted)}"
            )

    @staticmethod
    def _run_installer(
        installer: BaseInstaller,
        ctx: RepoContext,
        identifier: str,
        repo_dir: str,
        quiet: bool,
    ) -> bool:
        """Run one hook. Returns whether it installed anything."""
        try:
            installer.run(ctx)
            return True
        except SystemExit as exc:
            exit_code = exc.code if isinstance(exc.code, int) else str(exc.code)
            print(
                f"[ERROR] Installer {installer.__class__.__name__} failed "
                f"for repository {identifier} (dir: {repo_dir}) "
                f"with exit code {exit_code}."
            )
            print(
                "[ERROR] This usually means an underlying command failed "
                "(e.g. 'make install', 'nix build', 'pip install', ...)."
            )
            print(
                "[ERROR] Check the log above for the exact command output. "
                "You can also run this repository in isolation via:\n"
                f"        pkgmgr install {identifier} "
                "--clone-mode shallow --no-verification"
            )
            return False
