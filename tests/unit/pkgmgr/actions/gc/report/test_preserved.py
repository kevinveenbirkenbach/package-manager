from __future__ import annotations

import os
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from pkgmgr.actions.branch.sweep import changes
from pkgmgr.actions.gc.report import preserved as module

HEAD_BLOB = "1" * 40
INDEX_BLOB = "2" * 40


class TestPreservedParsing(unittest.TestCase):
    def test_blob_must_sit_at_the_same_path_of_some_tip(self) -> None:
        wanted = [("a", {HEAD_BLOB}), ("b", {HEAD_BLOB, INDEX_BLOB})]
        answer = f"{HEAD_BLOB}\nt2:a missing\n{HEAD_BLOB}\nt2:b missing"

        with patch.object(module, "run", return_value=answer) as run:
            absent = module._absent("/repo", ["t1", "t2"], wanted)

        self.assertEqual(absent, ["b"])
        self.assertEqual(run.call_args.kwargs["input_text"], "t1:a\nt2:a\nt1:b\nt2:b\n")

    def test_special_files_are_never_opened(self) -> None:
        with tempfile.TemporaryDirectory() as tree:
            os.mkfifo(os.path.join(tree, "fifo"))
            os.mkdir(os.path.join(tree, "sub"))

            with patch.object(changes, "run") as run:
                found = changes.hashes(tree, ["fifo", "gone", "sub"])

        run.assert_not_called()
        self.assertEqual(
            found,
            {
                "fifo": changes.SPECIAL,
                "gone": changes.DELETED,
                "sub": changes.DIRECTORY,
            },
        )

    def test_carriage_return_and_quote_paths_hash_their_own_content(self) -> None:
        files = {"cr\r": "one", '"q': "two", "plain": "three"}
        with tempfile.TemporaryDirectory() as tree:
            subprocess.run(["git", "init", "-q", tree], check=True)
            for name, text in files.items():
                with open(os.path.join(tree, name), "w") as handle:
                    handle.write(text)

            found = changes.hashes(tree, list(files))
            expected = {
                name: changes.run(["hash-object", "--stdin"], cwd=tree, input_text=text)
                for name, text in files.items()
            }

        self.assertEqual(found, expected)

    def test_a_carriage_return_path_is_not_found_under_its_plain_twin(self) -> None:
        with tempfile.TemporaryDirectory() as repo:
            subprocess.run(["git", "init", "-q", repo], check=True)
            with open(os.path.join(repo, "foo"), "w") as handle:
                handle.write("x")
            module.run(["add", "foo"], cwd=repo)
            module.run(
                ["-c", "user.name=t", "-c", "user.email=t@t"]
                + ["-c", "commit.gpgsign=false", "commit", "-qm", "c"],
                cwd=repo,
            )
            blob = module.run(["rev-parse", "HEAD:foo"], cwd=repo)

            absent = module._absent(
                repo, ["HEAD"], [("foo\r", {blob}), ("foo", {blob})]
            )
            plain = module._absent(repo, ["HEAD"], [("foo", {blob})])

        self.assertEqual(absent, ["foo\r"])
        self.assertEqual(plain, [])

    def test_no_tips_means_nothing_is_preserved(self) -> None:
        with patch.object(module, "run") as run:
            self.assertEqual(module._absent("/repo", [], [("a", {HEAD_BLOB})]), ["a"])

        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
