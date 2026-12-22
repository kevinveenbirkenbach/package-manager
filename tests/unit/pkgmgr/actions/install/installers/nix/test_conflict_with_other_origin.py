from __future__ import annotations

import json
import unittest

from pkgmgr.actions.install.installers.nix import NixFlakeInstaller

from ._fakes import FakeRunResult

OLD = "/nix/store/dkzp7lxwl8zpji2wkgph9695frv64vk7-one-1"
CONFLICT = f"""error: An existing package already provides the following file:

         "{OLD}/bin/one"

       This is the conflicting file from the new package:

         "/nix/store/l77awz0nrlddj4w90acy9b91il9xqn85-one-2/bin/one"

       To remove the existing package:

         nix profile remove one
"""


def _element(url: str, store_path: str) -> dict:
    return {
        "attrPath": "packages.x86_64-linux.default",
        "originalUrl": url,
        "storePaths": [store_path],
        "url": f"{url}?ref=refs/heads/main&rev=0000000",
    }


class ConflictingProfile:
    """
    Attributes:
      elements: the profile as nix profile list --json reports it; an
        install fails with a file conflict while it holds the entry one.
    """

    def __init__(self, elements: dict) -> None:
        self.elements = dict(elements)

    def run(self, ctx, cmd: str, allow_failure: bool = False) -> FakeRunResult:
        if cmd == "nix profile list --json":
            return FakeRunResult(0, json.dumps({"elements": self.elements}))
        if cmd.startswith("nix profile remove "):
            self.elements.pop(cmd.rsplit(" ", 1)[1], None)
            return FakeRunResult(0)
        if "one" in self.elements:
            return FakeRunResult(1, "", CONFLICT)
        return FakeRunResult(0)


class Ctx:
    identifier = "one"
    repo_dir = "/repos/moved/one"
    preview = False
    quiet = True
    force_update = False


class TestConflictWithOtherOrigin(unittest.TestCase):
    def test_the_entry_that_nix_names_is_replaced_and_no_other(self) -> None:
        profile = ConflictingProfile(
            {
                "one": _element("git+file:///repos/old/one", OLD),
                "other": _element(
                    "github:owner/other",
                    "/nix/store/95f53kz341q0mkajxgli41ml055km1l1-other-1",
                ),
            }
        )
        installer = NixFlakeInstaller()
        installer.supports = lambda _ctx: True
        installer._runner = profile
        installer._conflicts._runner = profile

        installer.run(Ctx())

        self.assertEqual(sorted(profile.elements), ["other"])


if __name__ == "__main__":
    unittest.main()
