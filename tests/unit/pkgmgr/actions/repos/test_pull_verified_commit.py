from __future__ import annotations

import io
import os
import re
import shutil
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from pkgmgr.actions.repository.pull import PullOptions, pull_with_verification
from tests.support.git_sandbox import AUTHOR, git, isolated_root, origin_and_repo
from tests.support.gpg_sandbox import gpg_home, make_key, needs_gpg


class Remote:
    def __init__(self, root: str, name: str) -> None:
        self.name = name
        folder = os.path.join(root, name)
        os.makedirs(folder)
        self.origin, self.writer = origin_and_repo(folder)
        self.checkout = os.path.join(root, "base", "host", "owner", name)
        git(root, "clone", self.origin, self.checkout)
        self.entry = {"provider": "host", "account": "owner", "repository": name}

    def head(self) -> str:
        return git(self.checkout, "rev-parse", "HEAD")

    def pin(self, commit: str) -> None:
        self.entry["verified"] = {"commit": commit}

    def push(self, text: str) -> str:
        return self.push_to("main", text)

    def push_to(self, branch: str, text: str) -> str:
        Path(self.writer, f"{branch}.txt").write_text(text, encoding="utf-8")
        git(self.writer, "add", ".")
        git(self.writer, "commit", "-m", text)
        git(self.writer, "push", "origin", f"HEAD:{branch}")
        return git(self.writer, "rev-parse", "HEAD")

    def commit_locally(self) -> str:
        Path(self.checkout, "local.txt").write_text("local", encoding="utf-8")
        git(self.checkout, "add", "local.txt")
        git(self.checkout, "commit", "-m", "local")
        return self.head()

    def parents(self) -> list[str]:
        return git(self.checkout, "rev-parse", "HEAD^@").split()


class PullFixture(unittest.TestCase):
    environment = AUTHOR

    def setUp(self) -> None:
        self.root = isolated_root(self, self.environment)
        self.remote = Remote(self.root, "tool")

    def pull(self, *extra: str, **settings):
        """
        Args:
            extra: arguments for `git pull`.
            settings: `answer` at the prompt, which must not appear without one,
                the `remotes` to pull from and the number of `jobs`.

        Returns:
            The exit code, the output and how often it asked.
        """
        given = {"answer": self.fail, "remotes": [self.remote], "jobs": 1, **settings}
        entries = [remote.entry for remote in given["remotes"]]
        options = PullOptions([*extra], False, preview=False, jobs=given["jobs"])
        out = io.StringIO()
        code = 0
        with (
            redirect_stdout(out),
            patch("builtins.input", side_effect=given["answer"]) as asked,
        ):
            try:
                pull_with_verification(
                    entries, os.path.join(self.root, "base"), entries, options
                )
            except SystemExit as exc:
                code = exc.code
        return code, out.getvalue(), asked.call_count


class PullVerifiedCommitTests(PullFixture):
    def test_the_branch_being_pulled_is_checked_not_the_remotes_default(self) -> None:
        git(self.remote.checkout, "checkout", "-b", "dev")
        git(self.remote.checkout, "push", "-u", "origin", "dev")
        before = self.remote.head()
        self.remote.pin(before)
        pushed = self.remote.push_to("dev", "not the pinned commit")

        code, out, asked = self.pull(answer=["n"])

        self.assertEqual((code, asked, self.remote.head()), (1, 1, before))
        self.assertIn(pushed, out)

    def test_a_commit_pushed_after_the_check_stays_out(self) -> None:
        self.remote.pin(self.remote.head())
        checked = self.remote.push("shown to the user")

        def push_meanwhile(_prompt: str) -> str:
            self.remote.push("pushed meanwhile")
            return "y"

        code, _, asked = self.pull(answer=push_meanwhile)

        self.assertEqual((code, asked, self.remote.head()), (0, 1, checked))

    def test_the_pinned_commit_comes_in_without_a_question(self) -> None:
        self.remote.pin(self.remote.push("pinned"))

        code, _, asked = self.pull()

        self.assertEqual(
            (code, asked, self.remote.head()),
            (0, 0, self.remote.entry["verified"]["commit"]),
        )

    def test_a_shallow_checkout_follows_its_remote(self) -> None:
        checkout = self.remote.checkout
        self.remote.push("second")
        shutil.rmtree(checkout)
        url = f"file://{self.remote.origin}"
        git(self.root, "clone", "--depth", "1", "--single-branch", url, checkout)
        self.remote.pin(self.remote.push("pinned"))

        code, out, asked = self.pull()

        self.assertEqual((code, asked), (0, 0), out)
        self.assertEqual(self.remote.head(), self.remote.entry["verified"]["commit"])
        self.assertEqual(git(checkout, "rev-parse", "--is-shallow-repository"), "true")

    def test_an_annotated_tag_stands_for_the_commit_it_names(self) -> None:
        pinned = self.remote.push("tagged")
        self.remote.pin(pinned)
        git(self.remote.writer, "tag", "-a", "-m", "v1", "v1")
        git(self.remote.writer, "push", "origin", "v1")

        code, _, asked = self.pull("origin", "tag", "v1")

        self.assertEqual((code, asked, self.remote.head()), (0, 0, pinned))

    def test_diverged_branches_follow_the_users_rebase_setting(self) -> None:
        for extra, setting in ((["--rebase"], None), ([], "true")):
            with self.subTest(extra=extra, setting=setting):
                remote = Remote(self.root, f"rebase{len(extra)}")
                if setting:
                    git(remote.checkout, "config", "pull.rebase", setting)
                remote.commit_locally()
                remote.pin(remote.push("upstream"))

                code, out, _ = self.pull(*extra, remotes=[remote])

                self.assertEqual(code, 0, out)
                self.assertEqual(remote.parents(), [remote.entry["verified"]["commit"]])

    def test_diverged_branches_merge_when_the_user_asks_for_it(self) -> None:
        local = self.remote.commit_locally()
        self.remote.pin(self.remote.push("upstream"))

        code, out, _ = self.pull("--no-rebase", "-s", "ort")

        self.assertEqual(code, 0, out)
        self.assertEqual(
            self.remote.parents(), [local, self.remote.entry["verified"]["commit"]]
        )

    def test_diverged_branches_fail_under_a_fast_forward_only_setting(self) -> None:
        git(self.remote.checkout, "config", "pull.ff", "only")
        local = self.remote.commit_locally()
        self.remote.pin(self.remote.push("upstream"))

        code, _, _ = self.pull()

        self.assertEqual((code, self.remote.head()), (1, local))

    def test_options_for_the_fetch_reach_it(self) -> None:
        writer = self.remote.writer
        self.remote.push_to("gone", "to be deleted")
        git(self.remote.checkout, "fetch")
        git(writer, "push", "origin", ":gone")
        loose = git(writer, "commit-tree", "HEAD^{tree}", "-m", "on no branch")
        git(writer, "tag", "loose", loose)
        git(writer, "push", "origin", "loose")
        self.remote.pin(self.remote.push("upstream"))

        code, out, _ = self.pull("--prune", "--tags", "--depth", "9", "--ff-only")

        self.assertEqual(code, 0, out)
        self.assertEqual(self.remote.head(), self.remote.entry["verified"]["commit"])
        self.assertEqual(git(self.remote.checkout, "tag"), "loose")
        self.assertNotIn("gone", git(self.remote.checkout, "branch", "-r"))

    def test_a_branch_without_an_upstream_fails_and_the_others_are_pulled(
        self,
    ) -> None:
        self.remote.pin(self.remote.head())
        git(self.remote.checkout, "checkout", "-b", "lonely")
        other = Remote(self.root, "other")
        other.pin(other.push("pinned"))

        for jobs in (1, 2):
            with self.subTest(jobs=jobs):
                code, out, asked = self.pull(remotes=[self.remote, other], jobs=jobs)

                self.assertEqual((code, asked), (1, 0))
                self.assertIn(self.remote.checkout, out)
                self.assertIn("--set-upstream-to", out)
                self.assertEqual(other.head(), other.entry["verified"]["commit"])

    def test_an_unreachable_remote_fails_and_the_others_are_pulled(self) -> None:
        self.remote.pin(self.remote.head())
        git(self.remote.checkout, "remote", "set-url", "origin", "/nonexistent")
        other = Remote(self.root, "other")
        other.pin(other.push("pinned"))

        code, out, asked = self.pull(remotes=[self.remote, other])

        self.assertEqual((code, asked), (1, 0))
        self.assertIn("/nonexistent", out)
        self.assertEqual(other.head(), other.entry["verified"]["commit"])

    def test_a_folder_that_is_no_repository_fails_and_the_others_are_pulled(
        self,
    ) -> None:
        plain = {"provider": "host", "account": "owner", "repository": "plain"}
        os.makedirs(os.path.join(self.root, "base", "host", "owner", "plain"))
        for pins in ({}, {"verified": {"commit": "0" * 40}}):
            with self.subTest(pins=pins):
                pushed = self.remote.push(f"with {len(pins)} pins")
                out = io.StringIO()
                with redirect_stdout(out), self.assertRaises(SystemExit) as raised:
                    pull_with_verification(
                        [{**plain, **pins}, self.remote.entry],
                        os.path.join(self.root, "base"),
                        [plain, self.remote.entry],
                        PullOptions([], False, preview=False, jobs=1),
                    )

                self.assertEqual(raised.exception.code, 1)
                self.assertIn("Not a git repository", out.getvalue())
                self.assertEqual(self.remote.head(), pushed)

    def test_a_dry_run_changes_nothing(self) -> None:
        self.remote.pin(self.remote.head())
        self.remote.push("not the pinned commit")
        before = git(self.remote.checkout, "for-each-ref")

        for flag in ("--dry-run", "--dry"):
            with self.subTest(flag=flag):
                code, _, asked = self.pull(flag)

                self.assertEqual((code, asked), (0, 0))
                self.assertEqual(git(self.remote.checkout, "for-each-ref"), before)

    def test_a_dry_run_taken_back_is_checked(self) -> None:
        before = self.remote.head()
        self.remote.pin(before)
        self.remote.push("not the pinned commit")

        code, _, asked = self.pull("--dry-run", "--no-dry-run", answer=["n"])

        self.assertEqual((code, asked, self.remote.head()), (1, 1, before))


class PullDroppedCommitsTests(PullFixture):
    def _commit_on_server(self, remote: Remote, name: str, *flags: str) -> None:
        Path(remote.writer, name).write_text(name, encoding="utf-8")
        git(remote.writer, "add", name)
        git(remote.writer, "commit", "-m", name, *flags)
        git(remote.writer, "push", "--force", "origin", "HEAD:main")

    def _diverged(self, name: str) -> Remote:
        """
        Returns:
            A checkout with a commit of its own on top of one named "dropped"
            that the server has as its newest one.
        """
        remote = Remote(self.root, name)
        self._commit_on_server(remote, "dropped")
        git(remote.checkout, "pull")
        remote.commit_locally()
        return remote

    def _dropped(self, name: str) -> Remote:
        remote = self._diverged(name)
        git(remote.writer, "reset", "--hard", "HEAD~1")
        self._commit_on_server(remote, "kept")
        remote.pin(git(remote.writer, "rev-parse", "HEAD"))
        return remote

    def _subjects(self, remote: Remote) -> list[str]:
        return git(remote.checkout, "log", "--format=%s").splitlines()

    def test_a_rebase_refuses_and_names_the_command_that_leaves_them_out(self) -> None:
        for number, (extra, setting) in enumerate(
            (
                (["--rebase"], None),
                (["--rebase=merges"], None),
                ([], "pull.rebase"),
                ([], "branch.main.rebase"),
                (["origin", "main"], "pull.rebase"),
            )
        ):
            with self.subTest(extra=extra, setting=setting):
                remote = self._dropped(f"refused{number}")
                if setting:
                    git(remote.checkout, "config", setting, "true")
                before = remote.head()

                code, out, _ = self.pull(*extra, remotes=[remote])

                self.assertEqual((code, remote.head()), (1, before), out)
                command = re.search(r"git (rebase --onto \w+ \w+)$", out, re.MULTILINE)
                git(remote.checkout, *command.group(1).split())
                self.assertEqual(self._subjects(remote), ["local", "kept", "init"])

    def test_a_merge_keeps_them(self) -> None:
        for number, extra in enumerate((["--no-rebase"], ["--rebase=false"], [])):
            with self.subTest(extra=extra):
                remote = self._dropped(f"merged{number}")
                git(remote.checkout, "config", "pull.rebase", str(bool(extra)))
                own = remote.head()

                code, out, _ = self.pull(*extra, remotes=[remote])

                self.assertEqual(code, 0, out)
                self.assertEqual(
                    remote.parents(), [own, remote.entry["verified"]["commit"]]
                )

    def test_a_commit_the_server_only_reworded_does_not_stop_the_rebase(self) -> None:
        remote = self._diverged("reworded")
        self._commit_on_server(remote, "dropped", "--amend", "-m", "again")
        remote.pin(git(remote.writer, "rev-parse", "HEAD"))

        code, out, _ = self.pull("--rebase", remotes=[remote])

        self.assertEqual(code, 0, out)
        self.assertEqual(self._subjects(remote), ["local", "dropped", "init"])
        self.assertEqual(remote.parents(), [remote.entry["verified"]["commit"]])

    def test_a_commit_only_another_branch_dropped_does_not_stop_the_rebase(
        self,
    ) -> None:
        remote = Remote(self.root, "merged")
        remote.push_to("dev", "taken from dev")
        git(remote.checkout, "pull", "--ff-only", "origin", "dev")
        git(remote.writer, "reset", "--hard", "HEAD~1")
        remote.pin(remote.push("release"))
        git(remote.writer, "push", "--force", "origin", "HEAD:dev")

        code, out, _ = self.pull("--rebase", remotes=[remote])

        self.assertEqual(code, 0, out)
        self.assertEqual(self._subjects(remote), ["taken from dev", "release", "init"])


@needs_gpg
class PullSignedCommitTests(PullFixture):
    @classmethod
    def setUpClass(cls) -> None:
        keyring = gpg_home(cls.addClassCleanup)
        cls.key, _ = make_key(keyring, "signer")
        cls.environment = {**AUTHOR, "GNUPGHOME": keyring}

    def setUp(self) -> None:
        super().setUp()
        self.remote.entry["verified"] = {"gpg_keys": [self.key]}

    def _push_signed(self, text: str) -> str:
        git(self.remote.writer, "commit", "--allow-empty", f"-S{self.key}", "-m", text)
        git(self.remote.writer, "push", "origin", "main")
        return git(self.remote.writer, "rev-parse", "HEAD")

    def test_an_unsigned_commit_above_a_signed_one_is_left_out(self) -> None:
        signed = self._push_signed("signed")
        git(self.remote.checkout, "pull")
        self.remote.push("unsigned")

        code, out, asked = self.pull()

        self.assertEqual((code, asked, self.remote.head()), (0, 0, signed))
        self.assertIn("1 newer commit ", out)

    def test_without_a_signed_commit_it_stops_and_names_the_reason(self) -> None:
        before = self.remote.head()
        self.remote.push("unsigned")

        code, out, asked = self.pull(answer=["y"])

        self.assertEqual((code, asked, self.remote.head()), (1, 0, before))
        self.assertIn("no signing key was found", out)

    def test_a_signed_commit_above_an_unsigned_one_comes_in_without_a_question(
        self,
    ) -> None:
        signed = self._push_signed("signed")

        code, _, asked = self.pull()

        self.assertEqual((code, asked, self.remote.head()), (0, 0, signed))


if __name__ == "__main__":
    unittest.main()
