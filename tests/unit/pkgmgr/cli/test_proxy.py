from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout

from pkgmgr.cli.context import CLIContext
from pkgmgr.cli.dispatch import dispatch_command
from pkgmgr.cli.parser import create_parser
from tests.support.git_sandbox import isolated_root


class PushOutsideACheckoutTests(unittest.TestCase):
    def test_push_says_that_the_current_directory_is_no_checkout(self) -> None:
        root = isolated_root(self, {})
        ctx = CLIContext(
            config_merged={},
            repositories_base_dir=root,
            all_repositories=[],
            binaries_dir=root,
            user_config_path=f"{root}/config.yaml",
        )
        out = io.StringIO()

        with redirect_stdout(out), self.assertRaises(SystemExit) as raised:
            dispatch_command(create_parser("pkgmgr").parse_args(["push"]), ctx)

        self.assertEqual(raised.exception.code, 1)
        self.assertIn("not inside a git checkout", out.getvalue())


if __name__ == "__main__":
    unittest.main()
