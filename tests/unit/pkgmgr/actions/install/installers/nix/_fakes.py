from __future__ import annotations

import json
import os
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from pkgmgr.actions.install.installers.nix import NixFlakeInstaller

LOCAL = "git+file://"
CONFLICT = """error: An existing package already provides the following file:

         "{old}/bin/{name}"

       This is the conflicting file from the new package:

         "{new}/bin/{name}"

       To remove the existing package:

         nix profile remove {name}
"""
UPGRADE_CONFLICT = """error: Unable to build profile. There is a conflict for the following files:

         {old}/bin/{name}
         {new}/bin/{name}
"""


@dataclass
class FakeRunResult:
    returncode: int
    stdout: str = ""
    stderr: str = ""


class FakeRunner:
    """
    Minimal runner stub compatible with:
      - CommandRunner.run(ctx, cmd, allow_failure=...)
      - Generic runner.run(ctx, cmd, allow_failure=...)
    """

    def __init__(self, default: Any = None):
        self.default = default if default is not None else FakeRunResult(0, "", "")
        self.calls: list[tuple[Any, str, bool]] = []

    def run(self, ctx, cmd: list[str], allow_failure: bool = False):
        self.calls.append((ctx, " ".join(cmd), allow_failure))
        return self.default


class FakeRetry:
    """
    Mimics GitHubRateLimitRetry.run_with_retry(ctx, runner, cmd)
    """

    def __init__(self, results: list[FakeRunResult]):
        self._results = list(results)
        self.calls: list[list[str]] = []

    def run_with_retry(self, ctx, runner, cmd: list[str]):
        self.calls.append(cmd)
        if self._results:
            return self._results.pop(0)
        return FakeRunResult(0, "", "")


def element(url: str, store_path: str, output: str) -> dict:
    """
    Args:
      url: the flake reference the entry was installed from.
      store_path: the build the entry holds.
      output: the flake output.

    Returns:
      A profile entry as nix profile list --json reports it.
    """
    return {
        "active": True,
        "attrPath": f"packages.x86_64-linux.{output}",
        "originalUrl": url,
        "outputs": None,
        "priority": 5,
        "storePaths": [store_path],
        "url": f"{url}?ref=refs/heads/main&rev=0000000",
    }


class FakeNix:
    """
    Attributes:
      elements: the profile as nix profile list --json reports it.
      builds: per repository directory the store path it builds right now;
        a repository without one fails to build.
      programs: per flake reference the program its package ships; the name
        of the repository when none is given.
      rate_limited: how many upgrades GitHub still refuses.
      numbered: whether this is a nix that knows its entries by number.
    """

    def __init__(
        self, elements: dict, builds: dict[str, str], numbered: bool = False
    ) -> None:
        self.elements = dict(elements)
        self.builds = builds
        self.programs: dict[str, str] = {}
        self.rate_limited = 0
        self.numbered = numbered
        self._before = [self.elements]

    def _program(self, url: str) -> str:
        if url in self.programs:
            return self.programs[url]
        return os.path.basename(url)

    def _conflict(self, report: str, url: str, new: str, replaced: list[str]) -> str:
        for name, entry in self.elements.items():
            program = self._program(entry["originalUrl"])
            if name not in replaced and program == self._program(url):
                [old] = entry["storePaths"]
                return report.format(old=old, new=new, name=program)
        return ""

    def _install(self, installable: str) -> FakeRunResult:
        repo_dir, output = installable.split("#", 1)
        url, name = LOCAL + repo_dir, os.path.basename(repo_dir)
        urls = [entry["originalUrl"] for entry in self.elements.values()]
        if url in urls and not self.numbered:
            return FakeRunResult(0, "", f"warning: '{url}' is already added")
        if repo_dir not in self.builds:
            return FakeRunResult(1, "", "error: builder failed")
        new = self.builds[repo_dir]
        conflict = self._conflict(CONFLICT, url, new, [])
        if conflict:
            return FakeRunResult(1, "", conflict)
        name = str(len(self.elements)) if self.numbered else name
        self.elements[name] = element(url, new, output)
        return FakeRunResult(0)

    def _upgrade_error(self, names: list[str], urls: set[str]) -> str:
        if any(url.removeprefix(LOCAL) not in self.builds for url in urls):
            return "error: builder failed"
        for name, entry in self.elements.items():
            if entry["originalUrl"] in urls and name not in names:
                return "error: Unable to build profile."
        conflicts = (
            self._conflict(
                UPGRADE_CONFLICT, url, self.builds[url.removeprefix(LOCAL)], names
            )
            for url in urls
        )
        return next(filter(None, conflicts), "")

    def _upgrade(self, names: list[str]) -> FakeRunResult:
        if self.rate_limited:
            self.rate_limited -= 1
            return FakeRunResult(1, "", "error: HTTP error 403: rate limit exceeded")
        urls = {self.elements[name]["originalUrl"] for name in names}
        error = self._upgrade_error(names, urls)
        if error:
            return FakeRunResult(1, "", error)
        for name in names:
            url = self.elements[name]["originalUrl"]
            self.elements[name]["storePaths"] = [self.builds[url.removeprefix(LOCAL)]]
        return FakeRunResult(0)

    def _remove(self, names: list[str]) -> FakeRunResult:
        self._before.append(self.elements)
        self.elements = {
            name: entry for name, entry in self.elements.items() if name not in names
        }
        return FakeRunResult(0)

    def _rollback(self, _names: list[str]) -> FakeRunResult:
        self.elements = self._before.pop()
        return FakeRunResult(0)

    def _list(self, _names: list[str]) -> FakeRunResult:
        listed = list(self.elements.values()) if self.numbered else self.elements
        return FakeRunResult(0, json.dumps({"elements": listed}))

    def run(self, ctx, cmd: list[str], allow_failure: bool = False) -> FakeRunResult:
        actions = {
            "list": self._list,
            "install": lambda words: self._install(*words),
            "upgrade": self._upgrade,
            "remove": self._remove,
            "rollback": self._rollback,
        }
        words = [word for word in cmd[3:] if not word.startswith("--")]
        result = actions[cmd[2]](words)
        if result.returncode != 0 and not allow_failure:
            raise SystemExit(result.returncode)
        return result


def installer_on(nix: FakeNix) -> NixFlakeInstaller:
    """
    Args:
      nix: the fake that answers every nix command.

    Returns:
      An installer that sees a flake and talks only to that fake.
    """
    installer = NixFlakeInstaller()
    installer.supports = lambda _ctx: True
    installer._runner = nix
    installer._conflicts._runner = nix
    return installer


def repo_ctx(repo_dir: str, force_update: bool = False) -> SimpleNamespace:
    """
    Args:
      repo_dir: the checkout of the repository.
      force_update: whether the run is an update.

    Returns:
      The context of a quiet real run for that repository.
    """
    return SimpleNamespace(
        repo={"account": "owner", "repository": os.path.basename(repo_dir)},
        identifier=os.path.basename(repo_dir),
        repo_dir=repo_dir,
        preview=False,
        quiet=True,
        force_update=force_update,
    )
