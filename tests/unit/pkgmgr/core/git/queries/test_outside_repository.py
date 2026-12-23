from __future__ import annotations

import unittest

from pkgmgr.core.git.queries import (
    get_current_branch,
    get_head_commit,
    get_latest_commit,
    get_repo_root,
    get_upstream_ref,
    get_upstream_remote,
)
from tests.support.git_sandbox import isolated_root


class OutsideRepositoryTests(unittest.TestCase):
    def test_a_plain_folder_has_no_root_branch_commit_or_upstream(self) -> None:
        folder = isolated_root(self, {})
        for query in (
            get_current_branch,
            get_head_commit,
            get_latest_commit,
            get_repo_root,
            get_upstream_ref,
            get_upstream_remote,
        ):
            with self.subTest(query=query.__name__):
                self.assertIsNone(query(cwd=folder))


if __name__ == "__main__":
    unittest.main()
