from __future__ import annotations

import unittest

from tests.integration.install.skills._refusals import (
    CLONED,
    FRESH,
    REFRESH,
    RefusalCase,
)
from tests.support.git_sandbox import git
from tests.support.gpg_sandbox import needs_gpg


@needs_gpg
class EmptyRepositoryTests(RefusalCase):
    CASE = "no signed version yet"

    def test_the_owner_has_not_committed_anything(self) -> None:
        self._refused(FRESH)
        self._clone()

        self._refused(("install",))


@needs_gpg
class LostBranchTests(RefusalCase):
    CASE = "branch of your own"

    def test_the_folder_is_on_no_branch(self) -> None:
        self._release()
        self._clone()
        git(str(self.tool), "checkout", "--detach")
        self._refused_with_and_without_a_pin()

        self._solved(*CLONED)

    def _renamed(self, branch: str) -> None:
        self._release()
        self._clone()
        git(self.owner.repo, "branch", "-m", "main", branch)
        git(self.owner.repo, "push", "origin", branch)
        server = str(self.root / "remotes" / "me" / "tool.git")
        git(server, "symbolic-ref", "HEAD", f"refs/heads/{branch}")
        git(server, "update-ref", "-d", "refs/heads/main")
        self._refused_with_and_without_a_pin()

        self._solved(*CLONED, main=branch)

    def test_the_owner_renamed_the_branch(self) -> None:
        self._renamed("trunk")

    def test_the_owner_chose_an_unusual_name(self) -> None:
        self._renamed("main;touch${IFS}ran")

        self.assertFalse((self.root / "ran").exists())


@needs_gpg
class TakenFolderTests(RefusalCase):
    CASE = "folder cannot be judged"

    def setUp(self) -> None:
        super().setUp()
        self._release()
        self.tool.parent.mkdir(parents=True)

    def test_a_file_lies_there(self) -> None:
        self.tool.write_text("", encoding="utf-8")
        self._refused(CLONED)

        self._solved(*CLONED)

    def test_something_else_lies_where_the_address_belongs(self) -> None:
        self.repos.clear()
        self.name = "https://github.com/me/tool"
        self.tool.mkdir()
        self._refused(("clone",))
        git(str(self.tool), "init")
        self._refused(("clone",))
        elsewhere = "https://github.com/you/tool.git"
        git(str(self.tool), "remote", "add", "origin", elsewhere)
        self._refused(("clone",))

        self._solved("clone")


@needs_gpg
class ReplacedHistoryTests(RefusalCase):
    def _replace_all(self) -> None:
        git(self.owner.repo, "update-ref", "-d", "HEAD")
        self._serve(self.key)

    def test_server_took_commits_back(self) -> None:
        self._release()
        self._clone()
        self._replace_all()
        git(str(self.root), "config", "--global", "pull.rebase", "false")
        self._refused_with_and_without_a_pin()

        self._solved(*CLONED)

    def test_changes_of_your_own(self) -> None:
        self._release()
        self._clone()
        self._replace_all()
        self._refused(REFRESH)

        self._solved(*CLONED)


if __name__ == "__main__":
    unittest.main()
