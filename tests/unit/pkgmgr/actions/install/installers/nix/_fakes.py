from __future__ import annotations

import json
import os
import shlex
from dataclasses import dataclass
from types import SimpleNamespace
from typing import Any

from pkgmgr.actions.install.installers.nix import NixFlakeInstaller

INSTALL = "nix profile install "
UPGRADE = "nix profile upgrade --refresh "
LOCAL = "git+file://"
CONFLICT = """error: An existing package already provides the following file:

         "{old}/bin/{name}"

       This is the conflicting file from the new package:

         "{new}/bin/{name}"

       To remove the existing package:

         nix profile remove {name}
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

    def __init__(self, mapping: dict[str, Any] | None = None, default: Any = None):
        self.mapping = mapping or {}
        self.default = default if default is not None else FakeRunResult(0, "", "")
        self.calls: list[tuple[Any, str, bool]] = []

    def run(self, ctx, cmd: str, allow_failure: bool = False):
        self.calls.append((ctx, cmd, allow_failure))
        return self.mapping.get(cmd, self.default)


class FakeRetry:
    """
    Mimics GitHubRateLimitRetry.run_with_retry(ctx, runner, cmd)
    """

    def __init__(self, results: list[FakeRunResult]):
        self._results = list(results)
        self.calls: list[str] = []

    def run_with_retry(self, ctx, runner, cmd: str):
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
      rate_limited: how many upgrades GitHub still refuses.
    """

    def __init__(self, elements: dict, builds: dict[str, str]) -> None:
        self.elements = dict(elements)
        self.builds = builds
        self.rate_limited = 0

    def _install(self, installable: str) -> FakeRunResult:
        repo_dir, output = installable.split("#", 1)
        url, name = LOCAL + repo_dir, os.path.basename(repo_dir)
        if any(e["originalUrl"] == url for e in self.elements.values()):
            return FakeRunResult(0, "", f"warning: '{url}' is already added")
        if repo_dir not in self.builds:
            return FakeRunResult(1, "", "error: builder failed")
        new = self.builds[repo_dir]
        if name in self.elements:
            old = self.elements[name]["storePaths"][0]
            return FakeRunResult(1, "", CONFLICT.format(old=old, new=new, name=name))
        self.elements[name] = element(url, new, output)
        return FakeRunResult(0)

    def _upgrade_error(self, names: list[str], urls: set[str]) -> str:
        if any(url.removeprefix(LOCAL) not in self.builds for url in urls):
            return "error: builder failed"
        left = [
            name
            for name, entry in self.elements.items()
            if entry["originalUrl"] in urls and name not in names
        ]
        return "error: Unable to build profile." if left else ""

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

    def _answer(self, cmd: str) -> FakeRunResult:
        if cmd == "nix profile list --json":
            return FakeRunResult(0, json.dumps({"elements": self.elements}))
        if cmd.startswith("nix profile remove "):
            self.elements.pop(cmd.rsplit(" ", 1)[1], None)
            return FakeRunResult(0)
        if cmd.startswith(UPGRADE):
            return self._upgrade(shlex.split(cmd.removeprefix(UPGRADE)))
        if cmd.startswith(INSTALL):
            return self._install(cmd.removeprefix(INSTALL))
        return FakeRunResult(1, "", "error: unknown command")

    def run(self, ctx, cmd: str, allow_failure: bool = False) -> FakeRunResult:
        result = self._answer(cmd)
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
        identifier=os.path.basename(repo_dir),
        repo_dir=repo_dir,
        preview=False,
        quiet=True,
        force_update=force_update,
    )
