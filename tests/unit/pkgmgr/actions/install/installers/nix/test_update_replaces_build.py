from __future__ import annotations

import json
import unittest

from pkgmgr.actions.install.installers.nix import NixFlakeInstaller

from ._fakes import FakeRunResult

INSTALL = "nix profile install "
UPGRADE = "nix profile upgrade --refresh "


class FakeNix:
    """
    Attributes:
      elements: the profile as nix profile list --json reports it.
      builds: what each flake builds right now.
    """

    def __init__(self, elements: dict, builds: dict[str, str]) -> None:
        self.elements = dict(elements)
        self.builds = builds

    def _install(self, installable: str) -> FakeRunResult:
        repo_dir = installable.split("#", 1)[0]
        url = f"git+file://{repo_dir}"
        if any(e["originalUrl"] == url for e in self.elements.values()):
            return FakeRunResult(0, "", f"warning: '{url}' is already added")
        if repo_dir not in self.builds:
            return FakeRunResult(1, "", "error: builder failed")
        self.elements[repo_dir.rsplit("/", 1)[1]] = _element(url, self.builds[repo_dir])
        return FakeRunResult(0)

    def _upgrade(self, name: str) -> FakeRunResult:
        element = self.elements[name]
        repo_dir = element["originalUrl"].removeprefix("git+file://")
        if repo_dir not in self.builds:
            return FakeRunResult(1, "", "error: builder failed")
        element["storePaths"] = [self.builds[repo_dir]]
        return FakeRunResult(0)

    def _answer(self, cmd: str) -> FakeRunResult:
        if cmd == "nix profile list --json":
            return FakeRunResult(0, json.dumps({"elements": self.elements}))
        if cmd.startswith("nix profile remove "):
            self.elements.pop(cmd.rsplit(" ", 1)[1], None)
            return FakeRunResult(0)
        if cmd.startswith(UPGRADE):
            return self._upgrade(cmd[len(UPGRADE) :])
        if cmd.startswith(INSTALL):
            return self._install(cmd[len(INSTALL) :])
        return FakeRunResult(1, "", "error: unknown command")

    def run(self, ctx, cmd: str, allow_failure: bool = False) -> FakeRunResult:
        result = self._answer(cmd)
        if result.returncode != 0 and not allow_failure:
            raise SystemExit(result.returncode)
        return result


def _element(url: str, store_path: str) -> dict:
    return {
        "attrPath": "packages.x86_64-linux.default",
        "originalUrl": url,
        "storePaths": [store_path],
        "url": f"{url}?ref=refs/heads/main&rev=0000000",
    }


class Ctx:
    identifier = "alpha"
    repo_dir = "/repos/alpha"
    preview = False
    quiet = True
    force_update = True


class TestUpdateReplacesBuild(unittest.TestCase):
    def _update(self, nix: FakeNix) -> None:
        installer = NixFlakeInstaller()
        installer.supports = lambda _ctx: True
        installer._runner = nix
        installer._conflicts._runner = nix
        installer.run(Ctx())

    def test_an_update_installs_the_new_build(self) -> None:
        nix = FakeNix(
            {
                "alpha": _element("git+file:///repos/alpha", "/nix/store/old-alpha"),
                "beta": _element("git+file:///repos/beta", "/nix/store/old-beta"),
            },
            builds={"/repos/alpha": "/nix/store/new-alpha"},
        )

        self._update(nix)

        self.assertEqual(nix.elements["alpha"]["storePaths"], ["/nix/store/new-alpha"])
        self.assertEqual(nix.elements["beta"]["storePaths"], ["/nix/store/old-beta"])

    def test_a_failed_update_is_reported_and_keeps_the_old_build(self) -> None:
        nix = FakeNix(
            {"alpha": _element("git+file:///repos/alpha", "/nix/store/old-alpha")},
            builds={},
        )

        with self.assertRaises(SystemExit):
            self._update(nix)

        self.assertEqual(nix.elements["alpha"]["storePaths"], ["/nix/store/old-alpha"])

    def test_an_update_installs_what_the_profile_lacks(self) -> None:
        nix = FakeNix({}, builds={"/repos/alpha": "/nix/store/new-alpha"})

        self._update(nix)

        self.assertEqual(nix.elements["alpha"]["storePaths"], ["/nix/store/new-alpha"])


if __name__ == "__main__":
    unittest.main()
