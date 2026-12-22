from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from importlib import metadata
from types import SimpleNamespace
from unittest.mock import PropertyMock, patch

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
            for name in ("alpha", "beta", "gamma", "delta")
        ]
        self.ctx = CLIContext(
            config_merged={},
            repositories_base_dir=self._tmp.name,
            all_repositories=self.repos,
            binaries_dir="",
            user_config_path="",
        )

    def test_the_environment_is_read_once_for_all_repositories(self) -> None:
        names = PropertyMock(return_value={"Name": "python-gamma"})
        dist = type("Dist", (), {"metadata": names, "version": "7.8.9"})()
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
            patch.object(metadata, "distributions", return_value=[dist]) as scan,
            patch("pkgmgr.cli.commands.version.get_tags", return_value=[]),
            redirect_stdout(out),
        ):
            handle_version(SimpleNamespace(json=False), self.ctx, self.repos)

        self.assertEqual(run_nix.call_count, 2)
        self.assertEqual((scan.call_count, names.call_count), (1, 1))
        installed_lines = [
            line for line in out.getvalue().splitlines() if line.startswith("Installed")
        ]
        self.assertEqual(
            installed_lines,
            [
                "Installed (Python env):  <not installed>",
                "Installed (Nix profile): 1.2.3 (match: alpha)",
                "Installed (Python env):  <not installed>",
                "Installed (Nix profile): 4.5.6 (match: beta)",
                "Installed (Python env):  7.8.9 (dist: python-gamma)",
                "Installed (Nix profile): <not installed>",
                "Installed (Python env):  <not installed>",
                "Installed (Nix profile): <not installed>",
            ],
        )


if __name__ == "__main__":
    unittest.main()
