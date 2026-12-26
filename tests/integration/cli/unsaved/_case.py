from __future__ import annotations

import json
import os
from typing import Any

from tests.integration.repository.test_repository_delete import DeleteCase, write
from tests.support.cli import run_cli
from tests.support.git_sandbox import git

EXCLUDE = ".git/info/exclude"


class UnsavedCase(DeleteCase):
    def _unsaved(self, *argv: str) -> tuple[int, list[str]]:
        code, out, _ = run_cli(["unsaved", *argv], self.ctx)
        return code, out.splitlines()

    def _json(self, *argv: str) -> dict[str, dict[str, Any]]:
        _, out, _ = run_cli(["unsaved", "--json", *argv], self.ctx)
        found = json.loads(out)["repositories"]
        return {entry["identifier"].rpartition("/")[2]: entry for entry in found}

    def _states(self, *argv: str) -> dict[str, str]:
        return {name: entry["state"] for name, entry in self._json(*argv).items()}

    def _refused(self, name: str) -> str:
        """
        Args:
            name: a repository that delete has to refuse.

        Returns:
            What delete says about it.
        """
        _, _, err = run_cli(["delete", name, "--list"], self.ctx)
        self.assertIn(f"/{name}' of {name}. It may hold work", err)
        return err

    def _linked(self, repo: str, place: str, *how: str) -> str:
        """
        Args:
            repo: a working copy that is set up to ignore `.worktrees`.
            place: the folder of the new worktree, below repo when relative.
            how: more arguments of `git worktree add`, such as `-b`, `topic`.

        Returns:
            The absolute path of the worktree.
        """
        write(repo, EXCLUDE, ".worktrees/\n")
        git(repo, "worktree", "add", *how, place)
        return os.path.join(repo, place)

    def _submodule(self, repo: str) -> None:
        head = git(repo, "rev-parse", "HEAD")
        git(repo, "update-index", "--add", "--cacheinfo", f"160000,{head},sub")
        git(repo, "commit", "-m", "sub")
        git(repo, "push", "origin", "main")

    def _stopped_rebase(self, repo: str) -> None:
        self._commit(repo, "main.txt")
        git(repo, "push", "origin", "main")
        git(repo, "-c", "sequence.editor=sed -i 1ibreak", "rebase", "-i", "HEAD~1")
