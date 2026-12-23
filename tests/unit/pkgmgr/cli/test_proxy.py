from __future__ import annotations

import unittest

from tests.support.cli import CheckoutCase


class ProxySelectionTests(CheckoutCase):
    def test_outside_every_repository_the_error_is_on_stderr(self) -> None:
        for command in ("status", "pull", "push", "clone", "up"):
            with self.subTest(command=command):
                code, out, err = self._run(command)

                self.assertEqual((code, out), (1, ""))
                self.assertIn(self.root, err)

    def test_a_name_picks_the_directory_and_the_arguments_go_on_as_typed(self) -> None:
        code, out, err = self._run("commit", "demo", "--preview", "-a", "-m", "a b")

        self.assertEqual((code, err), (0, ""))
        self.assertIn("git commit -m 'a b'", out)
        self.assertIn(self.checkout, out)


if __name__ == "__main__":
    unittest.main()
