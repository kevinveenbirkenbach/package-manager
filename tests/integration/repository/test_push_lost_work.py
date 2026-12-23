from __future__ import annotations

import io
import os
from contextlib import redirect_stdout
from pathlib import Path

from pkgmgr.actions.repository.push import (
    PushRefusedError,
    push_branch,
    sign_unpushed,
)
from tests.integration.repository.test_push_mirror_leases import (
    _REAL_RUN,
    GIT,
    SignedRemotesCase,
    git,
    ssh_url,
)


class RemoteWorkCase(SignedRemotesCase):
    def setUp(self) -> None:
        super().setUp()
        self.other = os.path.join(self.root, "other")
        git(self.root, "clone", "-q", self.canonical, self.other)
        git(self.other, "config", "user.email", "colleague@example.org")

    def _write(self, cwd: str, name: str, text: str, *flags: str) -> str:
        Path(cwd, name).write_text(text)
        git(cwd, "add", name)
        git(cwd, "commit", "-q", *flags, "-m", f"{name}: {text[:20]!r}")
        return git(cwd, "rev-parse", "HEAD")

    def _merge(self, cwd: str, branch: str, solved: str | None = None) -> str:
        """
        Args:
            cwd: the checkout.
            branch: what is merged into its current branch.
            solved: the content of `conf` that ends the conflict, when it has one.

        Returns:
            The merge commit.
        """
        _REAL_RUN(
            [GIT, "merge", "-q", "--no-ff", "--no-edit", branch],
            cwd=cwd,
            check=solved is None,
            capture_output=True,
        )
        if solved is not None:
            Path(cwd, "conf").write_text(solved)
            git(cwd, "add", "conf")
            git(cwd, "commit", "-q", "-m", f"merge {branch}: {solved!r}")
        return git(cwd, "rev-parse", "HEAD")

    def _push(self, *, preview: bool = False, rewrite: bool = False) -> str:
        with redirect_stdout(io.StringIO()) as out:
            sign_unpushed(self.repo, preview=preview)
            push_branch(self.repo, [], sign=True, preview=preview, rewrite=rewrite)
        return out.getvalue()

    def _assert_refused(self, branch: str, kept: str) -> None:
        ref = f"refs/heads/{branch}"
        for preview in (True, False):
            with self.subTest(preview=preview):
                with self.assertRaises(PushRefusedError) as cm:
                    self._push(preview=preview)
                self.assertIn(kept[:10], str(cm.exception))
                self.assertEqual(self._tip(self.canonical, ref), kept)


class TestLostWork(RemoteWorkCase):
    def _conflict(self) -> None:
        self._write(self.repo, "conf", "port = 80\n", "-S")
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "switch", "-q", "-c", "feature")
        self._write(self.repo, "conf", "port = 8080\n", "-S")
        git(self.repo, "push", "-q", "-u", "origin", "feature")
        git(self.repo, "switch", "-q", "main")
        self._write(self.repo, "conf", "port = 443\n", "-S")
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "switch", "-q", "feature")
        git(self.other, "fetch", "-q", "origin")

    def test_a_conflict_solved_on_the_remote_stops_the_push(self) -> None:
        self._conflict()
        git(self.other, "switch", "-q", "feature")
        solved = self._merge(self.other, "origin/main", "port = 8443\n")
        git(self.other, "push", "-q", "origin", "feature")
        self._merge(self.repo, "main", "port = 8080\n")

        self._assert_refused("feature", solved)

        self._push(rewrite=True)

        head = git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(self._tip(self.canonical, "refs/heads/feature"), head)

    def test_a_merge_with_an_extra_change_stops_the_push(self) -> None:
        self._write(self.repo, "a.txt", "a\n", "-S")
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "switch", "-q", "-c", "feature", "HEAD~1")
        self._write(self.repo, "b.txt", "b\n", "-S")
        git(self.repo, "push", "-q", "-u", "origin", "feature")
        git(self.other, "fetch", "-q", "origin")
        git(self.other, "switch", "-q", "feature")
        self._merge(self.other, "origin/main")
        Path(self.other, "extra.txt").write_text("only in the merge\n")
        git(self.other, "add", "extra.txt")
        git(self.other, "commit", "-q", "--amend", "--no-edit")
        extra = git(self.other, "rev-parse", "HEAD")
        git(self.other, "push", "-q", "origin", "feature")
        self._merge(self.repo, "main")

        self._assert_refused("feature", extra)

    def test_a_merge_of_three_with_an_extra_change_stops_the_push(self) -> None:
        self._write(self.repo, "own.txt", "own\n", "-S")
        git(self.repo, "push", "-q", "origin", "main")
        for name in ("a", "b"):
            git(self.other, "switch", "-q", "-c", name, self.init)
            self._write(self.other, f"{name}.txt", f"{name}\n")
            git(self.other, "push", "-q", "origin", name)
        git(self.other, "switch", "-q", "main")
        git(self.other, "pull", "-q", "origin", "main")
        git(self.other, "merge", "-q", "--no-edit", "a", "b")
        Path(self.other, "extra.txt").write_text("only in the merge\n")
        git(self.other, "add", "extra.txt")
        git(self.other, "commit", "-q", "--amend", "--no-edit")
        merged = git(self.other, "rev-parse", "HEAD")
        self.assertEqual(len(git(self.other, "log", "-1", "--format=%P").split()), 3)
        git(self.other, "push", "-q", "origin", "main")
        git(self.repo, "fetch", "-q", "origin")
        self._merge(self.repo, "origin/a")
        self._merge(self.repo, "origin/b")

        self._assert_refused("main", merged)

    def test_an_amend_of_whitespace_only_stops_the_push(self) -> None:
        wrong = "def f(x):\n    if x:\n        log(x)\n    return x\n"
        self._write(self.repo, "f.py", wrong, "-S")
        self._push()
        git(self.other, "pull", "-q", "origin", "main")
        Path(self.other, "f.py").write_text(wrong.replace("    return", "\treturn"))
        git(self.other, "commit", "-q", "-a", "--amend", "--no-edit")
        fixed = git(self.other, "rev-parse", "HEAD")
        git(self.other, "push", "-q", "--force", "origin", "main")

        self._assert_refused("main", fixed)

    def test_the_users_diff_settings_hide_no_lost_merge(self) -> None:
        self._conflict()
        with self.gitconfig.open("a") as fh:
            fh.write("[color]\n\tui = always\n[diff]\n\tnoprefix = true\n")
        git(self.other, "switch", "-q", "feature")
        solved = self._merge(self.other, "origin/main", "port = 8443\n")
        git(self.other, "push", "-q", "origin", "feature")
        self._merge(self.repo, "main", "port = 8080\n")

        self._assert_refused("feature", solved)

    def test_a_rebase_past_merges_git_made_alone_is_pushed(self) -> None:
        git(self.repo, "switch", "-q", "-c", "feature")
        self._write(self.repo, "own.txt", "own\n", "-S")
        git(self.repo, "push", "-q", "-u", "origin", "feature")
        git(self.repo, "switch", "-q", "main")
        self._write(self.repo, "new.txt", "new\n", "-S")
        git(self.repo, "push", "-q", "origin", "main")
        git(self.other, "fetch", "-q", "origin")
        git(self.other, "switch", "-q", "feature")
        self._merge(self.other, "origin/main")
        git(self.other, "push", "-q", "origin", "feature")
        self._write(self.repo, "newer.txt", "newer\n", "-S")
        git(self.repo, "push", "-q", "origin", "main")
        git(self.repo, "switch", "-q", "feature")
        git(self.repo, "rebase", "-q", "main")

        self._push()

        head = git(self.repo, "rev-parse", "HEAD")
        self.assertEqual(self._tip(self.canonical, "refs/heads/feature"), head)
        self.assertEqual(
            git(self.repo, "rev-parse", "HEAD^"), self._tip(self.canonical)
        )

    def test_a_mirror_with_the_unsigned_merge_gets_the_signed_one(self) -> None:
        for name, merge in (
            ("solved", lambda: self._merge(self.repo, "side-0", "port = 3\n")),
            ("three", lambda: git(self.repo, "merge", "-q", "side-1", "side-2")),
        ):
            with self.subTest(merge=name):
                self._sides()
                merge()
                unsigned = git(self.repo, "rev-parse", "HEAD")
                git(self.repo, "push", "-q", "--force", self.mirror, "main")

                self._push(rewrite=True)

                head = git(self.repo, "rev-parse", "HEAD")
                self.assertNotEqual(head, unsigned)
                self.assertEqual(self._tip(self.mirror), head)

    def _sides(self) -> None:
        git(self.repo, "switch", "-q", "-C", "main", self.init)
        for number in range(3):
            git(self.repo, "switch", "-q", "-C", f"side-{number}", self.init)
            name = "conf" if number == 0 else f"side-{number}.txt"
            self._write(self.repo, name, f"port = {number}\n", "-S")
        git(self.repo, "switch", "-q", "main")
        self._write(self.repo, "conf", "port = 9\n", "-S")


class TestRewriteOffer(RemoteWorkCase):
    def _refusal(self) -> str:
        with (
            redirect_stdout(io.StringIO()) as out,
            self.assertRaises(PushRefusedError),
        ):
            push_branch(self.repo, [], sign=False)
        self.assertIn("exist only there", out.getvalue())
        return out.getvalue()

    def test_a_mirror_whose_commit_a_rewrite_would_keep_too_offers_none(self) -> None:
        foreign = self._commit("foreign", self.other)
        git(self.other, "push", "-q", self.mirror, "main")
        self._commit("feature")

        self.assertNotIn("--rewrite", self._refusal())

        self.assertEqual(self._tip(self.mirror), foreign)

    def test_a_mirror_that_a_rewrite_replaces_offers_it(self) -> None:
        self._commit("feature")
        for bare in (self.canonical, self.mirror):
            git(self.repo, "push", "-q", bare, "main")
        git(self.repo, "config", "--unset-all", "remote.origin.pushurl")
        git(self.repo, "config", "remote.origin.pushurl", ssh_url(self.mirror))
        Path(self.repo, "feature.txt").write_text("changed")
        git(self.repo, "commit", "-q", "-a", "--amend", "--no-edit")

        self.assertIn("--rewrite", self._refusal())

        with redirect_stdout(io.StringIO()):
            push_branch(self.repo, [], sign=False, rewrite=True)
        self.assertEqual(self._tip(self.mirror), git(self.repo, "rev-parse", "HEAD"))


class TestPushedNames(RemoteWorkCase):
    def test_a_local_tag_stays_local(self) -> None:
        self._commit("feature", None, "-S")
        git(self.repo, "tag", "-a", "v9.9.9", "-m", "private")

        self._push()

        self.assertEqual(self._tip(self.canonical), git(self.repo, "rev-parse", "HEAD"))
        self.assertEqual(self._tip(self.canonical, "refs/tags/v9.9.9"), "")

    def test_tags_go_along_on_request(self) -> None:
        self._commit("feature", None, "-S")
        git(self.repo, "tag", "-a", "v9.9.9", "-m", "public")

        with redirect_stdout(io.StringIO()):
            push_branch(self.repo, ["--follow-tags"], sign=True)

        self.assertNotEqual(self._tip(self.canonical, "refs/tags/v9.9.9"), "")

    def test_a_preview_reports_no_push(self) -> None:
        self._commit("feature")
        head = git(self.repo, "rev-parse", "HEAD")

        out = self._push(preview=True)

        self.assertNotIn(f"<- main {head[:10]}", out)
        self.assertIn("[PREVIEW]", out)
        self.assertEqual(self._tip(self.canonical), self.init)
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), head)
