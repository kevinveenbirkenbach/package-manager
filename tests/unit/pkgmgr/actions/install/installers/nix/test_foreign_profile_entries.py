from __future__ import annotations

import json
import unittest

from pkgmgr.actions.install.installers.nix import NixFlakeInstaller
from pkgmgr.actions.install.installers.nix.profile import NixProfileInspector

from ._fakes import FakeRunResult


def _element(url: str) -> dict:
    return {
        "active": True,
        "attrPath": "packages.x86_64-linux.default",
        "originalUrl": url,
        "outputs": None,
        "priority": 5,
        "storePaths": [],
        "url": f"{url}?ref=refs/heads/main&rev=0000000",
    }


class FakeProfile:
    """
    Attributes:
      elements: the profile as nix profile list --json reports it.
      installable: the flake reference whose install succeeds, if any.
    """

    def __init__(self, elements: dict, installable: str | None = None) -> None:
        self.elements = dict(elements)
        self.installable = installable

    def run(self, ctx, cmd: str, allow_failure: bool = False) -> FakeRunResult:
        if cmd == "nix profile list --json":
            return FakeRunResult(0, json.dumps({"elements": self.elements}))
        if cmd.startswith("nix profile remove "):
            self.elements.pop(cmd.rsplit(" ", 1)[1], None)
            return FakeRunResult(0)
        if cmd == f"nix profile install {self.installable}":
            return FakeRunResult(0)
        return FakeRunResult(1, "", "error: builder for 'broken-1.0.drv' failed")


class Ctx:
    identifier = "broken"
    repo_dir = "/repos/broken"
    preview = False
    quiet = True
    force_update = False


class TestForeignProfileEntries(unittest.TestCase):
    def _installer(self, profile: FakeProfile) -> NixFlakeInstaller:
        installer = NixFlakeInstaller()
        installer.supports = lambda _ctx: True
        installer._runner = profile
        installer._conflicts._runner = profile
        return installer

    def test_a_failed_install_keeps_the_packages_of_other_flakes(self) -> None:
        profile = FakeProfile(
            {
                "alpha": _element("git+file:///repos/alpha"),
                "beta": _element("path:/repos/beta"),
                "tool": _element("github:owner/tool"),
            }
        )

        with self.assertRaises(SystemExit):
            self._installer(profile).run(Ctx())

        self.assertEqual(sorted(profile.elements), ["alpha", "beta", "tool"])

    def test_an_update_keeps_the_packages_of_other_flakes(self) -> None:
        profile = FakeProfile(
            {
                "alpha": _element("git+file:///repos/alpha"),
                "broken-1": _element("git+file:///repos/broken-1"),
            }
        )
        ctx = Ctx()
        ctx.force_update = True
        installer = self._installer(profile)
        installer._indices_supported = False

        with self.assertRaises(SystemExit):
            installer.run(ctx)

        self.assertEqual(sorted(profile.elements), ["alpha", "broken-1"])

    def test_the_own_entry_is_still_replaced(self) -> None:
        profile = FakeProfile(
            {
                "alpha": _element("git+file:///repos/alpha"),
                "broken": _element("git+file:///repos/broken"),
            }
        )

        tokens = NixProfileInspector().find_remove_tokens_for_output(
            Ctx(), profile, "default"
        )

        self.assertIn("broken", tokens)
        self.assertNotIn("alpha", tokens)


if __name__ == "__main__":
    unittest.main()
