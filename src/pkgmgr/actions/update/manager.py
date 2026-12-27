from __future__ import annotations

from collections.abc import Callable, Iterable
from typing import Any

from pkgmgr.actions.update.system_updater import SystemUpdater


def _attempt(step: Callable[[Any], object], repo: Any) -> tuple[str, bool]:
    """
    Args:
        step: what to do with one repository.
        repo: the repository.

    Returns:
        How it failed, as the end of a sentence, "" when it did not, and
        whether that was for want of a signed state.
    """
    from pkgmgr.actions.repository.guards.signed import UnsignedExit
    from pkgmgr.core.git.errors import told

    try:
        step(repo)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else str(exc.code)
        return f" (exit={code})", isinstance(exc, UnsignedExit)
    except Exception as exc:  # noqa: BLE001 - batch boundary: one repository must never abort the run
        return f": {told(exc)}", False
    return "", False


def _update_each(
    repos: list[Any],
    all_repos: Any,
    steps: dict[str, Callable[[Any], object]],
    quiet: bool,
) -> tuple[list[str], bool]:
    """
    Args:
        repos: the repositories to update.
        all_repos: every repository of the config, for their names.
        steps: what to do with each of them, in this order; one that fails ends
            it for that repository.
        quiet: print no warning.

    Returns:
        The failures, one line each, and whether a signed state was missing.
    """
    from pkgmgr.core.repository.identifier import get_repo_identifier

    failures: list[str] = []
    unsigned = False
    for repo in repos:
        identifier = get_repo_identifier(repo, all_repos)
        for name, step in steps.items():
            failure, missing = _attempt(step, repo)
            if not failure:
                continue
            unsigned |= missing
            failures.append(f"{identifier}: {name} failed{failure}")
            if not quiet:
                print(
                    f"[Warning] update: {name} failed for {identifier}{failure}. "
                    "Continuing..."
                )
            break
    return failures, unsigned


class UpdateManager:
    """
    Orchestrates:
      - repository pull + installation
      - optional system update
    """

    def __init__(self) -> None:
        self._system_updater = SystemUpdater()

    def run(
        self,
        selected_repos: Iterable[Any],
        repositories_base_dir: str,
        bin_dir: str,
        all_repos: Any,
        no_verification: bool,
        system_update: bool,
        preview: bool,
        quiet: bool,
        update_dependencies: bool,
        clone_mode: str | None,
        silent: bool = False,
        force_update: bool = True,
    ) -> None:
        from pkgmgr.actions.install import install_repos
        from pkgmgr.actions.repository.guards.signed import UnsignedExit
        from pkgmgr.actions.repository.pull import PullOptions, pull_with_verification

        options = PullOptions([], no_verification, preview, jobs=1, silent=silent)

        def pull(repo: Any) -> None:
            pull_with_verification([repo], repositories_base_dir, all_repos, options)

        def install(repo: Any) -> None:
            install_repos(
                [repo],
                repositories_base_dir,
                bin_dir,
                all_repos,
                no_verification,
                preview,
                quiet,
                clone_mode,
                update_dependencies,
                force_update=force_update,
                silent=silent,
                emit_summary=False,
            )

        steps = {"pull": pull, "install": install}
        failures, unsigned = _update_each([*selected_repos], all_repos, steps, quiet)
        if failures and not quiet:
            lines = "".join(f"\n  - {failure}" for failure in failures)
            print(f"\n[pkgmgr] Update finished with warnings:{lines}")
        if failures and not silent:
            raise SystemExit(1)
        if system_update:
            self._system_updater.run(preview=preview)
        if unsigned:
            raise UnsignedExit
