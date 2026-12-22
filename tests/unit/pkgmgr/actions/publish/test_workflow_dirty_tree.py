from __future__ import annotations

import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from pkgmgr.actions.publish.workflow import publish

GIT = shutil.which("git")
MODULE = "pkgmgr.actions.publish.workflow"


@unittest.skipUnless(GIT, "git builds the repository under test")
class TestPublishDirtyTree(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(os.path.realpath(tmp.name))
        identity = {
            f"GIT_{role}_{field}": value
            for role in ("AUTHOR", "COMMITTER")
            for field, value in (("NAME", "t"), ("EMAIL", "t@example.org"))
        }
        scrubbed = patch.dict(
            os.environ,
            {**identity, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"},
        )
        scrubbed.start()
        self.addCleanup(scrubbed.stop)
        self._git("init", "-q", "-b", "main")
        (self.repo / "module.py").write_text("VALUE = 1\n")
        self._git("add", "module.py")
        self._git("commit", "-q", "--no-gpg-sign", "-m", "init")
        self._git("tag", "--no-sign", "-a", "v1.0.0", "-m", "v1.0.0")
        (self.repo / "MIRRORS").write_text("https://pypi.org/project/example/\n")

    def _git(self, *argv: str) -> None:
        subprocess.run([GIT, *argv], cwd=self.repo, check=True, capture_output=True)

    def _built(self) -> bool:
        """
        Returns:
          Whether publish started a build of the repository.
        """

        real_run = subprocess.run

        def run(argv, *args, **kwargs):
            if argv[0] != sys.executable:
                return real_run(argv, *args, **kwargs)
            if argv[2] == "build" and "--outdir" in argv:
                out = argv[argv.index("--outdir") + 1]
                Path(out, "example-1.0.0.tar.gz").write_bytes(b"")
            return None

        with (
            patch(f"{MODULE}.subprocess.run", side_effect=run) as mock_run,
            patch(f"{MODULE}.TokenResolver") as resolver,
            redirect_stdout(io.StringIO()),
        ):
            resolver.return_value.get_token.return_value = MagicMock(token="t")
            try:
                publish(
                    repo={},
                    repo_dir=str(self.repo),
                    interactive=False,
                    allow_prompt=False,
                )
            except RuntimeError:
                pass
        return any(
            call.args[0][0] == sys.executable and "--outdir" in call.args[0]
            for call in mock_run.call_args_list
        )

    def _name_a_program(self) -> Path:
        """
        Returns:
          The file that exists once git has run the program which the
          repository's own configuration names as monitor and as filter.
        """
        marker = self.repo.parent / f"{self.repo.name}.ran"
        self.addCleanup(marker.unlink, missing_ok=True)
        program = self.repo / ".git" / "program.sh"
        program.write_text(f"#!/bin/sh\ntouch {marker}\ncat\n")
        program.chmod(0o755)
        self._git("config", "core.fsmonitor", str(program))
        self._git("config", "filter.any.clean", str(program))
        (self.repo / ".git" / "info" / "attributes").write_text("* filter=any\n")
        return marker

    def test_a_preview_runs_no_program_the_repository_names(self) -> None:
        marker = self._name_a_program()
        (self.repo / "module.py").write_text("VALUE = 2\n")

        with redirect_stdout(io.StringIO()):
            publish(repo={}, repo_dir=str(self.repo), preview=True)

        self.assertFalse(marker.exists())

    def test_the_check_runs_no_monitor_the_repository_names(self) -> None:
        marker = self._name_a_program()
        self._git("config", "--unset", "filter.any.clean")

        self.assertTrue(self._built())
        self.assertFalse(marker.exists())

    def test_the_tagged_commit_is_built(self) -> None:
        self.assertTrue(self._built())

    def test_a_tree_that_differs_from_the_tagged_commit_is_not_built(self) -> None:
        (self.repo / "module.py").write_text("VALUE = 2\n")

        self.assertFalse(self._built())


if __name__ == "__main__":
    unittest.main()
