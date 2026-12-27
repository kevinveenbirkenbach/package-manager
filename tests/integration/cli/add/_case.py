from __future__ import annotations

import unittest
from pathlib import Path
from typing import Any

import yaml

from tests.support.cli import run_main
from tests.support.git_sandbox import AUTHOR, git, isolated_root

SERVERS = {
    "https": "https://github.com/",
    "ssh": "git@github.com:",
    "port": "ssh://git@github.com:2222/",
}
DEFAULT_LIST = """\
repositories:
  - provider: github.com
    account: shipped
    repository: tool
"""


class AddCase(unittest.TestCase):
    """
    Attributes:
        root: a directory of its own, also the current directory. Each kind of
            address leads git to a folder in it, and never to the network.
        home: the home directory.
        base: the directory of the repositories.
        config: the user config, next to a default list with shipped/tool.
    """

    def setUp(self) -> None:
        env = {**AUTHOR, "GIT_SSH_COMMAND": "false", "GIT_ALLOW_PROTOCOL": "file:ssh"}
        self.root = Path(isolated_root(self, env))
        self.home = self.root / "home"
        self.base = self.home / "Repositories"
        self.config = self.home / ".config" / "pkgmgr" / "config.yaml"
        self.config.parent.mkdir(parents=True)
        self.config.with_name("list.yaml").write_text(DEFAULT_LIST, encoding="utf-8")
        for kind, address in SERVERS.items():
            rewrite = f"url.file://{self.root}/{kind}/.insteadOf"
            git(str(self.root), "config", "--global", rewrite, address)

    def _run(self, *argv: str) -> tuple[int, str, str]:
        return run_main(list(argv), self.config)

    def _add(self, *items: str | Path) -> tuple[int, str, str]:
        return self._run("config", "add", *map(str, items))

    def _entries(self) -> list[dict[str, Any]]:
        if not self.config.exists():
            return []
        return yaml.safe_load(self.config.read_text("utf-8"))["repositories"]

    def _serve(self, kind: str, name: str) -> Path:
        """
        Args:
            kind: the server, a key of SERVERS.
            name: account and name of a repository that it gets.

        Returns:
            A working copy whose pushes go there.
        """
        remote = self.root / kind / f"{name}.git"
        work = self.root / "work" / kind / name
        git(str(self.root), "init", "--bare", "-b", "main", str(remote))
        git(str(self.root), "clone", str(remote), str(work))
        self._publish(work)
        return work

    def _publish(self, work: Path) -> str:
        git(str(work), "commit", "--allow-empty", "-m", "change")
        git(str(work), "push", "origin", "HEAD:main")
        return git(str(work), "rev-parse", "HEAD")

    def _folder(self, place: str, origin: str = "") -> Path:
        """
        Args:
            place: where the repository lies, below the home directory.
            origin: the address of its remote, "" for none.

        Returns:
            Its folder.
        """
        folder = self.home / place
        git(str(self.root), "init", "-b", "main", str(folder))
        if origin:
            git(str(folder), "remote", "add", "origin", origin)
        return folder

    def _clone_of(self, name: str) -> Path:
        return self.base / "github.com" / name
