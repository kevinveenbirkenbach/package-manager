from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

from pkgmgr.actions.repository import _trusted
from pkgmgr.actions.repository import push as push_module
from pkgmgr.core.git import GitRunError
from pkgmgr.core.git.queries import get_config_values
from tests.support.programs import needs_programs

GIT = shutil.which("git")
CREDENTIAL = "pw-value"
OID = "a" * 40


def _target(branch: str) -> _trusted.Target:
    return _trusted.Target(
        repo_dir="/nonexistent/repo",
        tdir="/nonexistent/tdir",
        branch=branch,
        head=OID,
        remote="origin",
        fetch_url="t@localhost:canonical.git",
        push_urls=("t@localhost:canonical.git",),
    )


class TestTrustedReviewFixes(unittest.TestCase):
    @needs_programs("git")
    def test_config_value_with_a_newline_stays_one_value(self) -> None:
        value = "https://a.example/x\nhttps://b.example/y"
        env = {
            key: val
            for key, val in os.environ.items()
            if key not in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE")
        }
        with tempfile.TemporaryDirectory() as repo:
            subprocess.run([GIT, "init", "-q", repo], check=True, env=env)
            subprocess.run(
                [GIT, "config", "--add", "remote.origin.pushurl", value],
                cwd=repo,
                check=True,
                env=env,
            )

            values = get_config_values("remote.origin.pushurl", cwd=repo)

        self.assertEqual(values, [value])

    def test_file_url_percent_encodes_the_path(self) -> None:
        self.assertEqual(
            _trusted.file_url("/srv/repo%20name"), "file:///srv/repo%2520name"
        )

    def test_failed_trusted_call_redacts_url_userinfo(self) -> None:
        failed = subprocess.CompletedProcess([], 128, b"", b"fatal: refused")
        url = f"https://user:{CREDENTIAL}@example.org/x.git"

        with (
            patch.object(_trusted.subprocess, "run", return_value=failed),
            self.assertRaises(GitRunError) as cm,
        ):
            _trusted.tgit("/nonexistent/tdir", "ls-remote", "--", url)

        self.assertNotIn(CREDENTIAL, str(cm.exception))
        self.assertIn("https://***@example.org/x.git", str(cm.exception))

    def test_failed_mirror_line_redacts_url_userinfo(self) -> None:
        plan = push_module._Push((), (), False, False, None)
        url = f"https://user:{CREDENTIAL}@example.org/mirror.git"
        refused = _trusted.PushRefusedError("lease failed")

        with (
            patch.object(push_module, "_lease", side_effect=refused),
            redirect_stdout(io.StringIO()) as out,
        ):
            pushed = push_module._push_url(_target("main"), plan, 1, url)

        self.assertFalse(pushed)
        self.assertNotIn(CREDENTIAL, out.getvalue())

    def test_ls_remote_line_without_a_tab_lists_no_ref(self) -> None:
        with patch.object(
            _trusted, "tgit", return_value=f"{OID} refs/heads/main"
        ) as fake:
            tips = _trusted.fetch_heads(
                _target("main"), "t@localhost:x.git", ["main"], "refs/x"
            )

        self.assertEqual(tips, {})
        fake.assert_called_once()

    def test_track_uses_the_validated_branch(self) -> None:
        run = MagicMock(return_value="")
        target = _target("feature")

        with (
            patch.object(push_module, "run", run),
            patch.object(push_module, "try_git", return_value=None) as probe,
        ):
            push_module._track(target)

        probe.assert_called_once_with(
            target.repo_dir, "rev-parse", "--abbrev-ref", "feature@{upstream}"
        )
        self.assertEqual(
            run.call_args_list[-1].args[0],
            ["branch", "--set-upstream-to=origin/feature", "feature"],
        )


if __name__ == "__main__":
    unittest.main()
