from __future__ import annotations

from collections.abc import Callable, Iterable
from contextlib import suppress
from dataclasses import dataclass
from importlib import import_module
from pkgutil import walk_packages
from typing import Any

import pkgmgr
from pkgmgr.actions.update.overlap import earlier_ones
from pkgmgr.actions.update.system_updater import SystemUpdater
from pkgmgr.actions.update.workers import side_by_side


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


def _load_pkgmgr() -> None:
    for module in walk_packages(pkgmgr.__path__, "pkgmgr."):
        if not module.name.endswith(".__main__"):
            with suppress(ImportError):
                import_module(module.name)


def _joined(
    results: list[tuple[list[str], bool] | None], repos: list[Any], all_repos: Any
) -> tuple[list[str], bool]:
    """
    Args:
        results: what _update_each returned for each repository alone, None where
            its process ended before.
        repos: the repositories.
        all_repos: as _update_each takes them.

    Returns:
        What _update_each returns for all of them together.
    """
    from pkgmgr.core.repository.identifier import get_repo_identifier

    failures: list[str] = []
    unsigned = False
    for repo, result in zip(repos, results, strict=True):
        if result is None:
            identifier = get_repo_identifier(repo, all_repos)
            failures.append(f"{identifier}: update ended without a result")
            continue
        failures += result[0]
        unsigned |= result[1]
    return failures, unsigned


@dataclass(frozen=True)
class _Batch:
    """
    Attributes:
        repos: the repositories to update.
        base_dir: the folder of all repositories.
        all_repos: as _update_each takes them.
        steps: as _update_each takes them.
        quiet: print no progress and no warning.
    """

    repos: list[Any]
    base_dir: str
    all_repos: Any
    steps: dict[str, Callable[[Any], object]]
    quiet: bool

    def _one_by_one(self, repos: list[Any]) -> tuple[list[str], bool]:
        return _update_each(repos, self.all_repos, self.steps, self.quiet)

    def update(self, jobs: int) -> tuple[list[str], bool]:
        """
        Args:
            jobs: how many repositories are updated at the same time.

        Returns:
            What _update_each returns for all of them together.
        """
        from pkgmgr.core.repository.identifier import get_repo_identifier

        repos = self.repos
        jobs = min(jobs, len(repos))
        if jobs > 1:
            if not self.quiet:
                print(f"[UPDATE] {len(repos)} repositories, up to {jobs} at once...")
            _load_pkgmgr()
            results = side_by_side(
                lambda number: self._one_by_one([repos[number]]),
                earlier_ones(repos, self.base_dir, self.all_repos),
                jobs,
                [f"[UPDATE] {get_repo_identifier(r, self.all_repos)}" for r in repos],
            )
            failures, unsigned = _joined(results, repos, self.all_repos)
        else:
            failures, unsigned = self._one_by_one(repos)
        if failures and not self.quiet:
            lines = "".join(f"\n  - {failure}" for failure in failures)
            print(f"\n[pkgmgr] Update finished with warnings:{lines}")
        return failures, unsigned


class UpdateManager:
    """
    Orchestrates:
      - repository pull + installation
      - optional system update
    """

    def __init__(self, jobs: int) -> None:
        """
        Args:
            jobs: how many repositories are updated at the same time.
        """
        self._jobs = jobs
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
        work = _Batch([*selected_repos], repositories_base_dir, all_repos, steps, quiet)
        failures, unsigned = work.update(self._jobs)
        if failures and not silent:
            raise SystemExit(1)
        if system_update:
            self._system_updater.run(preview=preview)
        if unsigned:
            raise UnsignedExit
