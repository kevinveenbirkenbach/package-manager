from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from pkgmgr.core.git.ssh_host import host_behind
from tests.unit.pkgmgr.core.git.ssh_alias import with_ssh_alias


class HostBehindTests(unittest.TestCase):
    def test_ssh_names_the_server_behind_an_alias(self) -> None:
        with_ssh_alias(self)

        self.assertEqual(host_behind("github-work"), "ssh.github.com")
        self.assertEqual(host_behind("git.example.org"), "git.example.org")

    def test_a_name_that_ssh_cannot_take_never_reaches_it(self) -> None:
        with_ssh_alias(self)

        for name in ("", "-oProxyCommand=x", "a b", "a;b", "[::1]"):
            with (
                self.subTest(name=name),
                patch("subprocess.run", side_effect=AssertionError(name)),
            ):
                self.assertEqual(host_behind(name), name)

    def test_without_ssh_a_name_stays_what_it_is(self) -> None:
        with_ssh_alias(self)
        with (
            tempfile.TemporaryDirectory() as empty,
            patch.dict(os.environ, PATH=empty),
        ):
            self.assertEqual(host_behind("github-work"), "github-work")


if __name__ == "__main__":
    unittest.main()
