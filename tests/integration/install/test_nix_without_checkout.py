from __future__ import annotations

import json
import os
import unittest

from tests.support.cli import context_of, repositories_of, run_cli
from tests.support.git_sandbox import isolated_root
from tests.support.programs import fake_programs

STORE = "/nix/store/3gkfzq7ndvzsdfsv0v5m3bmf9xc8pfrs-demo-1.0"
COMMANDS = (["update", "demo"], ["deinstall", "demo"])


class TestPackageWithoutCheckout(unittest.TestCase):
    def setUp(self) -> None:
        self.root = isolated_root(self, {})
        self.checkout = os.path.join(self.root, "github.com", "me", "demo")
        self.listing = os.path.join(self.root, "profile.json")
        self._profile(self.checkout)
        self.calls = fake_programs(
            self,
            {
                "nix": f'while read -r line; do echo "$line"; done < {self.listing}',
                "git": "exit 128",
            },
        )

    def _profile(self, *checkouts: str) -> None:
        """
        Args:
            checkouts: the directories that the packages in the Nix profile
                were installed from.
        """
        elements = {
            os.path.basename(path): {
                "attrPath": "packages.x86_64-linux.default",
                "originalUrl": f"git+file://{path}",
                "storePaths": [STORE],
            }
            for path in checkouts
        }
        with open(self.listing, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"elements": elements, "version": 3}) + "\n")

    def _run(self, argv: list[str]) -> tuple[int, str]:
        ctx = context_of(repositories_of("me", "demo"), self.root, self.root)
        code, out, err = run_cli(argv, ctx, "n\n")
        return code, out + err

    def test_update_and_deinstall_name_the_package_and_the_next_steps(self) -> None:
        for argv, expected in zip(COMMANDS, (1, 0)):
            with self.subTest(command=argv[0]):
                code, said = self._run(argv)

                self.assertEqual(code, expected, said)
                self.assertIn(f"demo-1.0 from git+file://{self.checkout}", said)
                self.assertIn("'pkgmgr clone demo'", said)
                self.assertIn("'nix profile remove demo'", said)
                self.assertNotIn("Nothing to deinstall", said)

        asked = [call for call in self.calls() if call[0] == "nix"]
        self.assertEqual(asked, [["nix", "profile", "list", "--json"]] * 2)

    def test_deinstall_asks_nix_once_for_all_repositories(self) -> None:
        self._profile(self.checkout, os.path.join(self.root, "github.com/me/tool"))
        repos = repositories_of("me", "demo", "tool")

        _, out, _ = run_cli(
            ["deinstall", "demo", "tool"], context_of(repos, self.root, self.root)
        )

        self.assertIn("nix profile remove demo", out)
        self.assertIn("nix profile remove tool", out)
        self.assertEqual(self.calls(), [["nix", "profile", "list", "--json"]])

    def test_a_nix_that_counts_its_packages_gets_store_paths(self) -> None:
        element = {"originalUrl": f"git+file://{self.checkout}", "storePaths": [STORE]}
        with open(self.listing, "w", encoding="utf-8") as fh:
            fh.write(json.dumps({"elements": [element], "version": 2}) + "\n")

        self.assertIn(
            f"'nix profile remove {STORE}'", self._run(["deinstall", "demo"])[1]
        )

    def test_deinstall_goes_on_when_nix_cannot_list_the_profile(self) -> None:
        for answer in (b"", b"no JSON\n", b"null\n", b"\xff\n"):
            with self.subTest(answer=answer):
                with open(self.listing, "wb") as fh:
                    fh.write(answer)

                code, said = self._run(["deinstall", "demo"])

                self.assertEqual(code, 0, said)
                self.assertIn("Nothing to deinstall", said)

    def test_the_package_of_another_checkout_is_not_named(self) -> None:
        self._profile(os.path.join(self.root, "github.com", "you", "demo"))
        for argv in COMMANDS:
            with self.subTest(command=argv[0]):
                self.assertNotIn("nix profile remove", self._run(argv)[1])

    def test_a_link_goes_as_before_and_the_package_is_named(self) -> None:
        link = os.path.join(self.root, "bin", "demo")
        os.makedirs(os.path.dirname(link))
        os.symlink(os.path.join(self.checkout, "main.sh"), link)
        ctx = context_of(repositories_of("me", "demo"), self.root, self.root)

        code, out, _ = run_cli(["deinstall", "demo"], ctx, "y\n")

        self.assertEqual((code, os.path.lexists(link)), (0, False))
        self.assertIn("nix profile remove demo", out)

    def test_with_a_checkout_nobody_asks_nix(self) -> None:
        os.makedirs(self.checkout)
        self._run(["deinstall", "demo"])

        self.assertEqual(self.calls(), [])


if __name__ == "__main__":
    unittest.main()
