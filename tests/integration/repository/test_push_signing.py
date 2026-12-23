from __future__ import annotations

import io
import os
import re
from contextlib import redirect_stdout

from pkgmgr.actions.repository.push import PushRefusedError, push_branch
from tests.integration.repository.test_push_lost_work import RemoteWorkCase
from tests.integration.repository.test_push_mirror_leases import (
    _REAL_RUN,
    GIT,
    git,
    ssh_url,
)


class TestSigningHead(RemoteWorkCase):
    def _raw(self) -> bytes:
        return _REAL_RUN(
            [GIT, "cat-file", "commit", "HEAD"],
            cwd=self.repo,
            check=True,
            capture_output=True,
        ).stdout

    def _assert_head_stays(self, head: str) -> None:
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), head)
        self.assertEqual(self._tip(self.canonical), self.init)
        self.assertEqual(self._tip(self.mirror), self.init)

    def test_a_signature_git_cannot_check_leaves_the_branch_alone(self) -> None:
        config = self.gitconfig.read_text()
        setting = re.search(r'\[gpg "ssh"\]\n\tallowedSignersFile = .*\n', config)
        self.gitconfig.write_text(config.replace(setting.group(), ""))
        for flags in ((), ("-S",)):
            with self.subTest(signed_already=bool(flags)):
                head = self._commit(f"feature{len(flags)}", None, *flags)

                with self.assertRaises(PushRefusedError) as cm:
                    self._push()

                self.assertIn("gpg.ssh.allowedSignersFile", str(cm.exception))
                self._assert_head_stays(head)

    def test_a_key_git_does_not_know_leaves_the_branch_alone(self) -> None:
        self.gitconfig.with_name("allowed").write_text("")
        head = self._commit("feature")

        with self.assertRaises(PushRefusedError) as cm:
            self._push()

        self.assertIn("status U", str(cm.exception))
        self._assert_head_stays(head)

    def test_a_commit_published_on_another_branch_stays_as_it_is(self) -> None:
        for moved_on in (False, True):
            with self.subTest(moved_on=moved_on):
                shared, branch = f"develop-{moved_on}", f"feature-{moved_on}"
                git(self.other, "switch", "-q", "-c", shared, self.init)
                published = self._commit(shared, self.other)
                git(self.other, "push", "-q", "origin", shared)
                git(self.repo, "fetch", "-q", "origin")
                git(self.repo, "switch", "-q", "-c", branch, "--no-track", published)
                if moved_on:
                    self._commit("later", self.other)
                    git(self.other, "push", "-q", "origin", shared)

                out = self._push()

                self.assertEqual(git(self.repo, "rev-parse", "HEAD"), published)
                self.assertEqual(
                    self._tip(self.canonical, f"refs/heads/{branch}"), published
                )
                self.assertIn("not signed again", out)

    def test_a_commit_a_tag_of_the_remote_holds_stays_as_it_is(self) -> None:
        for number, (flags, moved_on) in enumerate(
            (((), False), (("-a", "-m", "tag"), False), (("-a", "-m", "tag"), True))
        ):
            with self.subTest(flags=flags, moved_on=moved_on):
                branch, tag = f"feature-{number}", f"v{number}"
                git(self.repo, "switch", "-q", "-c", branch, self.init)
                published = self._commit(branch)
                if moved_on:
                    self._commit("later")
                git(self.repo, "tag", *flags, tag)
                git(self.repo, "push", "-q", "origin", tag)
                git(self.repo, "reset", "-q", "--hard", published)

                out = self._push()

                self.assertIn("not signed again", out)
                self.assertEqual(git(self.repo, "rev-parse", "HEAD"), published)
                self.assertEqual(
                    self._tip(self.canonical, f"refs/heads/{branch}"), published
                )

    def test_a_tag_only_this_checkout_has_does_not_count_as_published(self) -> None:
        unsigned = self._commit("feature")
        git(self.repo, "tag", "v1")

        self._push()

        self.assertNotEqual(self._tip(self.canonical), unsigned)

    def test_a_commit_only_another_remote_has_is_signed_after_a_warning(self) -> None:
        fork = os.path.join(self.root, "fork.git")
        git(self.root, "init", "-q", "--bare", fork)
        git(self.repo, "remote", "add", "fork", ssh_url(fork))
        unsigned = self._commit("feature")
        git(self.repo, "push", "-q", "fork", "main:shared")

        out = self._push()

        self.assertIn("fork/shared", out.partition("Signing HEAD")[0])
        self.assertNotEqual(git(self.repo, "rev-parse", "HEAD"), unsigned)
        self.assertEqual(self._tip(self.canonical), git(self.repo, "rev-parse", "HEAD"))

    def test_a_tracking_ref_alone_does_not_count_as_published(self) -> None:
        unsigned = self._commit("feature")
        git(self.other, "push", "-q", "origin", "main:develop")
        git(self.repo, "update-ref", "refs/remotes/origin/develop", unsigned)

        self._push()

        self.assertNotEqual(self._tip(self.canonical), unsigned)
        self.assertEqual(git(self.repo, "log", "-1", "--format=%G?"), "G")

    def test_somebody_elses_commit_is_not_signed(self) -> None:
        foreign = self._commit("foreign", self.other)
        git(self.repo, "fetch", "-q", self.other, "main")
        git(self.repo, "merge", "-q", "--ff-only", "FETCH_HEAD")

        for preview in (True, False):
            with self.subTest(preview=preview):
                with self.assertRaises(PushRefusedError) as cm:
                    self._push(preview=preview)

                self.assertIn("colleague@example.org", str(cm.exception))
                self._assert_head_stays(foreign)

        with redirect_stdout(io.StringIO()):
            push_branch(self.repo, [], sign=False)

        self.assertEqual(self._tip(self.canonical), foreign)

    def test_an_address_of_this_repository_stays_the_committer(self) -> None:
        git(self.repo, "config", "user.email", "work@example.org")
        self._commit("feature")

        self._push()

        shown = git(self.repo, "log", "-1", "--format=%ae %ce %G?")
        self.assertEqual(shown, "work@example.org work@example.org G")

    def test_signing_changes_nothing_but_signature_and_date(self) -> None:
        git(self.repo, "switch", "-q", "-c", "side")
        self._commit("side", None, "-S")
        git(self.repo, "tag", "-s", "v1", "-m", "v1")
        git(self.repo, "switch", "-q", "main")
        self._commit("own", None, "-S")
        git(self.repo, "merge", "-q", "--no-edit", "v1")
        odd = b"\nchange-id abc123\n\n  odd   message  \n\n\n# no comment\n"
        header = self._raw().partition(b"\n\n")[0]
        self.assertIn(b"\nmergetag ", header)
        planted = _REAL_RUN(
            [GIT, "hash-object", "-t", "commit", "-w", "--stdin"],
            cwd=self.repo,
            input=header + odd,
            check=True,
            capture_output=True,
        ).stdout.decode()
        git(self.repo, "reset", "-q", "--soft", planted.strip())

        self._push()

        signed = self._raw()
        self.assertIn(b"\ngpgsig ", signed)
        self.assertEqual(
            re.sub(rb"\ngpgsig .*(\n .*)*|\ncommitter .*", b"", signed),
            re.sub(rb"\ncommitter .*", b"", header + odd),
        )
        self.assertEqual(self._tip(self.canonical), git(self.repo, "rev-parse", "HEAD"))

    def test_an_empty_commit_without_a_message_is_signed(self) -> None:
        git(
            self.repo,
            "commit",
            "-q",
            "--allow-empty",
            "--allow-empty-message",
            "-m",
            "",
        )

        self._push()

        self.assertEqual(git(self.repo, "log", "-1", "--format=%G?%s"), "G")

    def test_new_commits_of_main_are_not_reported_as_unsigned_work(self) -> None:
        git(self.repo, "switch", "-q", "-c", "feature")
        self._commit("feature", None, "-S")
        self._push()
        self._commit("colleague", self.other)
        git(self.other, "push", "-q", "origin", "main")
        git(self.repo, "fetch", "-q", "origin")
        git(self.repo, "rebase", "-q", "origin/main")

        self.assertNotIn("WARN", self._push())

        self.assertEqual(git(self.repo, "log", "-1", "--format=%G?"), "G")
