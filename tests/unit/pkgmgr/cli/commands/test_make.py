from __future__ import annotations

import os
import unittest

from tests.support.cli import CheckoutCase
from tests.support.programs import needs_programs


class MakeTests(CheckoutCase):
    def setUp(self) -> None:
        super().setUp()
        with open(os.path.join(self.checkout, "Makefile"), "w") as makefile:
            makefile.write("install deinstall:\n\ttouch $@\n")

    def _made(self) -> list[str]:
        return sorted(set(os.listdir(self.checkout)) - {"Makefile"})

    def test_a_dry_run_behind_the_target_runs_nothing(self) -> None:
        for argv in (
            ("install", "demo", "--preview"),
            ("deinstall", "--preview", "demo"),
        ):
            with self.subTest(argv=argv):
                code, out, _ = self._run("make", *argv)

                self.assertEqual((code, self._made()), (0, []))
                self.assertIn(f"make {argv[0]}", out)

    @needs_programs("make")
    def test_without_the_flag_make_runs_for_real(self) -> None:
        self.assertEqual(self._run("make", "install", "demo")[0], 0)

        self.assertEqual(self._made(), ["install"])

    def test_outside_every_repository_make_runs_nothing_and_fails(self) -> None:
        code, out, err = self._run("make", "install")

        self.assertEqual((code, out, self._made()), (1, "", []))
        self.assertIn(self.root, err)


if __name__ == "__main__":
    unittest.main()
