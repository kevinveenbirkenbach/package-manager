from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from importlib import metadata
from types import SimpleNamespace
from unittest.mock import patch

from pkgmgr.cli.commands.version import handle_version
from pkgmgr.cli.context import CLIContext
from pkgmgr.core.version import installed

_JSON = json.dumps({"elements": {"alpha": {"version": "1.2.3"}}})
_TEXT = "Store paths: /nix/store/hphzdqzcmzgv2lnx4lrci09l8jcp1krq-beta-4.5.6\n"


class TestVersionOfManyRepositories(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.repos = [
            {"repository": name, "directory": self._tmp.name}
            for name in ("alpha", "beta", "gamma")
        ]
        self.ctx = CLIContext(
            config_merged={},
            repositories_base_dir=self._tmp.name,
            all_repositories=self.repos,
            binaries_dir="",
            user_config_path="",
        )

    def test_the_nix_profile_is_read_once_for_all_repositories(self) -> None:
        out = io.StringIO()
        with (
            patch.object(installed.shutil, "which", return_value="/usr/bin/nix"),
            patch.object(
                installed,
                "_run_nix",
                side_effect=lambda args: (0, _JSON if "--json" in args else _TEXT, ""),
            ) as run_nix,
            patch.object(
                metadata, "version", side_effect=metadata.PackageNotFoundError
            ),
            patch("pkgmgr.cli.commands.version.get_tags", return_value=[]),
            redirect_stdout(out),
        ):
            handle_version(SimpleNamespace(json=False), self.ctx, self.repos)

        self.assertEqual(run_nix.call_count, 2)
        profile_lines = [
            line
            for line in out.getvalue().splitlines()
            if line.startswith("Installed (Nix profile)")
        ]
        self.assertEqual(
            profile_lines,
            [
                "Installed (Nix profile): 1.2.3 (match: alpha)",
                "Installed (Nix profile): 4.5.6 (match: beta)",
                "Installed (Nix profile): <not installed>",
            ],
        )


if __name__ == "__main__":
    unittest.main()
