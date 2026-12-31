from __future__ import annotations

import io
import os
import subprocess
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.publish import PublishError
from pkgmgr.actions.publish.workflow import publish
from tests.support.git_sandbox import git, isolated_root

MODULE = "pkgmgr.actions.publish.workflow"
TAGGED = {"module.py": "VALUE = 1\n", ".gitignore": "ignored.py\n"}


class TestPublishCheckout(unittest.TestCase):
    """
    Attributes:
        built: per build the files it was started on, with their content.
        version: the version of the package that the build makes.
    """

    def setUp(self) -> None:
        self.root = Path(isolated_root(self, {"GIT_CONFIG_NOSYSTEM": "1"}))
        self.repo = self._repository("app", TAGGED)
        self._git("tag", "-a", "v1.0.0", "-m", "v1.0.0")
        (self.repo / "MIRRORS").write_text("https://pypi.org/project/example/\n")
        self.built: list[dict[str, str]] = []
        self.version = "1.0.0"

    def _repository(self, name: str, files: dict[str, str]) -> Path:
        path = self.root / name
        path.mkdir(parents=True)
        git(str(path), "init", "-q", "-b", "main")
        for file, text in files.items():
            (path / file).write_text(text)
            git(str(path), "add", file)
        git(str(path), "commit", "-q", "-m", "init")
        return path

    def _git(self, *argv: str) -> None:
        git(str(self.repo), *argv)

    def _publish(self, preview: bool) -> None:
        real_run = subprocess.run

        def run(argv, **kwargs):
            if argv[0] != sys.executable:
                return real_run(argv, **kwargs)
            if "--outdir" in argv:
                source = Path(argv[-1])
                self.built.append(
                    {
                        str(path.relative_to(source)): path.read_text()
                        for path in source.rglob("*")
                        if path.is_file() and ".git" not in path.parts
                    }
                )
                made = Path(argv[argv.index("--outdir") + 1])
                (made / f"example-{self.version}.tar.gz").touch()
            return None

        with (
            patch(f"{MODULE}.subprocess.run", side_effect=run),
            patch(f"{MODULE}.TokenResolver"),
            redirect_stdout(io.StringIO()),
        ):
            publish(repo={}, repo_dir=str(self.repo), preview=preview)

    def test_only_the_files_of_the_tagged_commit_are_built(self) -> None:
        (self.repo / "module.py").write_text("VALUE = 2\n")
        self._git("update-index", "--assume-unchanged", "module.py")
        for name in ("untracked.py", "ignored.py"):
            (self.repo / name).write_text("VALUE = 3\n")

        self._publish(preview=False)

        self.assertEqual(self.built, [TAGGED])
        self.assertEqual((self.repo / "module.py").read_text(), "VALUE = 2\n")

    def test_a_submodule_that_the_server_has_is_built_too(self) -> None:
        config = '[protocol "file"]\nallow = always\n'
        config += "[clone]\ndefaultRemoteName = server\n"
        (self.root / "home" / ".gitconfig").write_text(config)
        self._repository("server/lib", {"lib.py": "LIB = 1\n"})
        self._git("remote", "add", "server", str(self.root / "server" / "app"))
        beside_the_server = ("-c", "branch.main.remote=server")
        self._git(*beside_the_server, "submodule", "--quiet", "add", "../lib", "lib")
        self._git("commit", "-q", "-m", "lib")
        self._git("tag", "-a", "v1.1.0", "-m", "v1.1.0")
        self.version = "1.1.0"
        (self.repo / "lib" / "lib.py").write_text("LIB = 2\n")

        self._publish(preview=False)

        self._git("remote", "rename", "server", "origin")
        self._git("remote", "add", "another", str(self.root / "elsewhere" / "app"))
        self._publish(preview=False)

        for built in self.built:
            self.assertEqual(built[os.path.join("lib", "lib.py")], "LIB = 1\n")
        self.assertEqual(len(self.built), 2)

    def test_a_link_may_only_lead_to_files_of_the_commit(self) -> None:
        notes = self.root / "notes.txt"
        notes.write_text("not part of the project")
        for version, target, builds in (
            ("1.1.0", "module.py", 1),
            ("1.2.0", str(notes), 1),
        ):
            with self.subTest(target=target):
                link = self.repo / "link.py"
                link.unlink(missing_ok=True)
                link.symlink_to(target)
                self._git("add", "link.py")
                self._git("commit", "-q", "-m", "link")
                self._git("tag", "-a", f"v{version}", "-m", version)
                self.version = version
                if target == str(notes):
                    with self.assertRaisesRegex(PublishError, "link.py"):
                        self._publish(preview=False)
                else:
                    self._publish(preview=False)

                self.assertEqual(len(self.built), builds)

    def test_no_program_of_the_repository_configuration_runs(self) -> None:
        marker = self.root / "ran"
        program = self.repo / ".git" / "program.sh"
        program.write_text(f"#!/bin/sh\ntouch {marker}\ncat\n")
        program.chmod(0o700)
        self._git("config", "core.fsmonitor", str(program))
        self._git("config", "filter.any.clean", str(program))
        self._git("config", "filter.any.smudge", str(program))
        (self.repo / ".git" / "info" / "attributes").write_text("* filter=any\n")

        for preview, builds in ((True, []), (False, [TAGGED])):
            with self.subTest(preview=preview):
                self._publish(preview)

                self.assertEqual(self.built, builds)
                self.assertFalse(marker.exists())


if __name__ == "__main__":
    unittest.main()
