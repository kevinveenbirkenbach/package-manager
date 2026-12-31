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
from pkgmgr.core.command.turn import wait_for_turn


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


def _link_command(ctx: RepoContext, command: str | None) -> None:
    """
    Args:
        ctx: the repository, whose entry remembers the command.
        command: the command to link, or None when there is none to link.
    """
    if not command:
        _forget_command(ctx.repo)
        return
    ctx.repo["command"] = command
    create_ink(
        ctx.repo,
        ctx.repositories_base_dir,
        ctx.bin_dir,
        ctx.all_repos,
        quiet=ctx.quiet,
        preview=ctx.preview,
    )


def _layer_of(installer: BaseInstaller) -> CliLayer | None:
    """
    Args:
        installer: a hook that names a layer.

    Returns:
        That layer, or None when it is none of the known ones.
    """
    try:
        return CliLayer(installer.layer)
    except ValueError:
        return None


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
        resolver = CommandResolver(ctx)
        state = resolver.resolve()
        _link_command(ctx, state.command)

        attempted: list[str] = []

        for installer in self._installers:
            if installer.layer is None:
                if self._run_installer(installer, ctx):
                    return
                attempted.append(installer.__class__.__name__)
                continue

            if self._is_covered(installer, ctx, state) or not installer.supports(ctx):
                continue

            if self._run_announced(installer, ctx, state):
                _link_command(ctx, resolver.resolve_after(installer).command)
                return
            attempted.append(installer.__class__.__name__)

        if attempted:
            raise SystemExit(
                f"every installation hook failed for {ctx.identifier}: "
                f"{', '.join(attempted)}. The output above names the cause; repair "
                f"it, then run: pkgmgr install {ctx.identifier}"
            )

    @staticmethod
    def _is_covered(
        installer: BaseInstaller, ctx: RepoContext, state: CommandState
    ) -> bool:
        """
        Args:
            installer: the hook whose turn it is.
            ctx: the repository to install.
            state: the command the repository already has.

        Returns:
            Whether that command makes the hook needless, which is printed.
        """
        offered = _layer_of(installer)
        if state.layer is None or offered is None:
            return False
        current_prio = layer_priority(state.layer)
        offered_prio = layer_priority(offered)
        if current_prio < offered_prio:
            reason = f"CLI already provided by layer {state.layer.value!r}."
        elif current_prio == offered_prio and not ctx.force_update:
            reason = f"layer {offered.value!r} is already loaded."
        else:
            return False
        if not ctx.quiet:
            print(
                f"[pkgmgr] Skipping installer {installer.__class__.__name__} "
                f"for {ctx.identifier} – {reason}"
            )
        return True

    def _run_announced(
        self, installer: BaseInstaller, ctx: RepoContext, state: CommandState
    ) -> bool:
        """
        Args:
            installer: the hook to run.
            ctx: the repository to install.
            state: the command the repository had before.

        Returns:
            Whether the hook installed anything; its start and its failure are
            printed.
        """
        name = installer.__class__.__name__
        same_layer = state.layer is not None and _layer_of(installer) == state.layer
        upgrade = " (upgrade requested)" if ctx.force_update and same_layer else ""
        if not ctx.quiet:
            print(
                f"[pkgmgr] Running installer {name} "
                f"for {ctx.identifier} in '{ctx.repo_dir}'{upgrade}..."
            )
        installed = self._run_installer(installer, ctx)
        if not installed and not ctx.quiet:
            print(
                f"[pkgmgr] {name} installed nothing "
                f"for {ctx.identifier}; falling back to the next hook."
            )
        return installed

    @staticmethod
    def _run_installer(installer: BaseInstaller, ctx: RepoContext) -> bool:
        if installer.is_shared(ctx):
            wait_for_turn()
        try:
            installer.run(ctx)
            return True
        except SystemExit as exc:
            exit_code = exc.code if isinstance(exc.code, int) else str(exc.code)
            print(
                f"[ERROR] Installer {installer.__class__.__name__} failed "
                f"for repository {ctx.identifier} (dir: {ctx.repo_dir}) "
                f"with exit code {exit_code}."
            )
            print(
                "[ERROR] This usually means an underlying command failed "
                "(e.g. 'make install', 'nix build', 'pip install', ...)."
            )
            print(
                "[ERROR] Check the log above for the exact command output. "
                "You can also run this repository in isolation via:\n"
                f"        pkgmgr install {ctx.identifier}"
            )
            return False
