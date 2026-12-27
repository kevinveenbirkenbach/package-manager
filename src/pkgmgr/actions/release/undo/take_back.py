from __future__ import annotations

import shlex
import signal
import sys
import threading
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from dataclasses import replace

from pkgmgr.actions.repository._trusted import try_git
from pkgmgr.core.git import GitRunError, run

from ..files.textfile import noted_in
from ..git_ops import (
    git_here,
    here,
    refuse_odd_name,
    release_subject,
)
from ..options import ReleaseOptions
from .snapshot import Snapshot, names

NOTHING_LEFT = "Nothing of this release is left here."


class ReleaseInterruptedError(KeyboardInterrupt):
    pass


def _checked_out() -> str:
    """
    Returns:
        The branch that is checked out, HEAD when there is none.
    """
    branch = try_git(".", "symbolic-ref", "--quiet", "HEAD")
    return "HEAD" if branch is None else branch


def _has(commit: str) -> bool:
    return try_git(".", "merge-base", "--is-ancestor", commit, "HEAD") is not None


def _tip(ref: str) -> str:
    return try_git(".", "rev-parse", "--verify", "--quiet", ref) or ""


@contextmanager
def _undisturbed() -> Iterator[None]:
    """
    Yields:
        Nothing; Ctrl-C stops neither this nor a git command in it.
    """
    if threading.current_thread() is not threading.main_thread():
        yield
        return
    before = signal.signal(signal.SIGINT, signal.SIG_IGN)
    blocked = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGINT})
    try:
        yield
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, blocked)
        signal.signal(signal.SIGINT, before or signal.SIG_DFL)


class Undo:
    """
    Attributes:
        typed: the text that somebody wrote in the editor for this release.
    """

    def __init__(self, options: ReleaseOptions) -> None:
        self.typed: str | None = None
        self._options = options
        self._writes = False
        self._before = Snapshot([])
        self._ref = "HEAD"
        self._start = self._tag = self._made = ""

    def watch(self, files: list[str]) -> None:
        """
        Args:
            files: every file the release may write, also missing ones.

        Raises:
            RuntimeError: as refuse_odd_name raises it, also when somebody
                switched the branch since the start.
        """
        self._ref, self._start = _checked_out(), _tip("HEAD")
        refuse_odd_name(self._ref.removeprefix("refs/heads/"))
        self._before = Snapshot(files)

    def begin(self) -> None:
        """
        Raises:
            RuntimeError: since `watch` somebody changed one of the files or moved
                HEAD, so the release would take what was never checked.
        """
        changed = self._before.changed()
        if (_checked_out(), _tip("HEAD")) != (self._ref, self._start):
            changed.append("HEAD")
        if changed:
            raise RuntimeError(
                f"Somebody changed {names(changed)} while the release was being "
                "prepared, so it stopped before its first change. Commit that or take "
                "it back."
            )
        self._writes = True

    def writing(self) -> AbstractContextManager[None]:
        """
        Returns:
            While it is open, everything the release writes counts as its own.
        """
        return noted_in(self._before.written)

    def stage(self, files: list[str], preview: bool) -> None:
        """
        Args:
            files: what the release has written, as pathspecs.
            preview: only print the command.
        """
        self._before.stage(files, preview)

    def committing(self, tag: str) -> None:
        self._tag = tag

    def committed(self) -> None:
        """
        Raises:
            RuntimeError: somebody committed since the start, so the release commit
                holds that too.
        """
        commit = _tip(self._ref)
        self._made = self._state(commit)
        parent = _tip(f"{commit}^")
        if parent != self._start:
            self._start = parent
            raise RuntimeError(
                f"Somebody made commit {parent[:10]} while the release was running, so "
                f"{self._tag} was not set."
            )
        if not self._is_away():
            self._before.settle(commit)

    def signed(self) -> str:
        """
        Returns:
            The release commit, for the version tag.

        Raises:
            RuntimeError: somebody switched the branch or committed since.
        """
        commit = _tip(self._ref)
        if self._is_away() or self._state(commit) != self._made:
            raise RuntimeError(
                "Somebody changed what is checked out while the release was running, "
                f"so {self._tag} was not set."
            )
        return commit

    @staticmethod
    def _state(commit: str) -> str:
        """
        Returns:
            The tree and the message of a commit, which its signature leaves alone.
        """
        shown = ("log", "-1", "--encoding=UTF-8", "--format=%T%n%B", commit)
        try:
            return try_git(".", *shown) or ""
        except UnicodeDecodeError:
            return _tip(f"{commit}^{{tree}}")

    def _is_away(self) -> bool:
        return self._ref not in ("HEAD", _checked_out())

    def _return(self) -> str:
        """
        Returns:
            The command that goes back to the released branch. Commits that no branch
            has get one first.
        """
        branch = self._ref.removeprefix("refs/heads/")
        back = f"{git_here()} switch {shlex.quote(branch)}"
        if run(["for-each-ref", "--count=1", "--contains", "HEAD"]):
            return back
        return f"{git_here()} branch kept-{_tip('HEAD')[:10]} && {back}"

    def _next_commits(self, *filters: str) -> list[str]:
        """
        Args:
            filters: further options of git log.

        Returns:
            The commits of the branch that somebody made on the one at the start.
        """
        since = f"{self._start}..{self._ref}" if self._start else self._ref
        listed = try_git(".", "log", "--format=%H%x09%P", *filters, since) or ""
        pairs = (line.partition("\t") for line in listed.split("\n") if line)
        return [commit for commit, _, parents in pairs if parents == self._start]

    def _release_commit(self) -> str:
        """
        Returns:
            The commit of this release in the history of its branch, also when the
            run was interrupted before it knew that git was done; empty when there is
            none.
        """
        if not self._tag:
            return ""
        named = f"--grep={release_subject(self._tag[1:])}"
        found = self._next_commits("--fixed-strings", named) or [
            commit for commit in self._next_commits() if self._is_ours(commit)
        ]
        return found[0] if found else ""

    def _is_ours(self, commit: str) -> bool:
        if self._made:
            return self._state(commit) == self._made
        return self._before.is_all_of(commit)

    def _tag_object(self, commit: str) -> str:
        """
        Returns:
            The object of the version tag, empty when it is not on that commit.
        """
        tag = f"refs/tags/{self._tag}"
        return _tip(tag) if _tip(f"{tag}^{{commit}}") == commit else ""

    def _builders(self, commit: str, tag_object: str) -> list[str]:
        """
        Returns:
            What has the release commit beside its own branch and tag.
        """
        own = [self._ref, f"refs/tags/{self._tag}" if tag_object else ""]
        found = run(["for-each-ref", "--format=%(refname)", "--contains", commit])
        away = ["HEAD"] if self._is_away() and _has(commit) else []
        return [ref for ref in found.split("\n") if ref and ref not in own] + away

    def _move_back(self, commit: str, tag_object: str) -> None:
        """
        Raises:
            RuntimeError: somebody changed the release commit or has built on it;
                nothing moved.
        """
        if self._made and self._state(commit) != self._made:
            raise RuntimeError("somebody changed it")
        builders = self._builders(commit, tag_object)
        if builders:
            raise RuntimeError(f"{names(builders)} has it too")
        moves = [f"update {self._ref} {self._start or '0' * len(commit)} {commit}"]
        if tag_object:
            moves.append(f"delete refs/tags/{self._tag} {tag_object}")
        try:
            run(
                ["update-ref", "-m", "pkgmgr release: take back", "--stdin"],
                input_text="\n".join([*moves, ""]),
            )
        except GitRunError as exc:
            raise RuntimeError("its branch has moved on since") from exc

    def _commit_stays(self, commit: str, drops_tag: bool, reason: str) -> str:
        first = "" if self._ref == "HEAD" else f"{self._return()} && "
        drop = f" && {git_here()} tag -d {self._tag}" if drops_tag else ""
        return (
            f"The release commit {commit[:10]} stays, because {reason}. This takes "
            "back only the version and keeps everything else:\n"
            f"  {first}{git_here()} revert --no-edit {commit}{drop}"
        )

    def _commit_back(self, commit: str) -> str:
        """
        Returns:
            Why the release commit stays, and the way on; empty when it is gone.
        """
        tag_object = self._tag_object(commit)
        try:
            self._move_back(commit, tag_object)
        except RuntimeError as exc:
            return self._commit_stays(commit, bool(tag_object), str(exc))
        if self._is_away():
            return (
                f"{NOTHING_LEFT} Another branch is checked out by now, so first go "
                f"back with:\n  {self._return()}"
            )
        return ""

    def _is_replaced(self) -> bool:
        return bool(self._made) and _tip(self._ref) != self._start

    def _what_is_left(self) -> str:
        """
        Returns:
            What stays after everything went that this run has made and nobody has
            built on, with the command that takes back the rest.
        """
        commit = self._release_commit()
        if commit:
            stays = self._commit_back(commit)
            if stays:
                return stays
        elif self._is_replaced():
            return (
                "Somebody put another commit in the place of the release commit; it "
                "stays as it is."
            )
        was_clean = bool(self._tag and self._start)
        return self._before.take_back(commit, was_clean) or NOTHING_LEFT

    def take_back(self) -> str:
        """
        Returns:
            What is left, and the commands that go on from there; empty when the run
            had made nothing.
        """
        if not (self._writes or self.typed):
            return ""
        left = NOTHING_LEFT
        if self._writes:
            with _undisturbed():
                left = self._what_is_left()
        text = self.typed or self._options.message
        again = replace(self._options, message=text).again()
        return f"{left}\nOnce that is solved, go on in {here()} with:\n  {again}"


@contextmanager
def taken_back(options: ReleaseOptions) -> Iterator[Undo]:
    """
    Args:
        options: how it is released.

    Yields:
        What takes back a release that has not left this checkout.

    Raises:
        RuntimeError: a step failed; its text says what is left and how to go on.
        ReleaseInterruptedError: the same after Ctrl-C.
    """
    undo = Undo(options)
    try:
        yield undo
    except (RuntimeError, OSError) as exc:
        way = undo.take_back()
        if not way:
            raise
        raise RuntimeError(f"{exc}\n{way}") from exc
    except KeyboardInterrupt as exc:
        way = undo.take_back()
        if not way:
            raise
        raise ReleaseInterruptedError(way) from exc
    except BaseException:
        print(undo.take_back(), file=sys.stderr)
        raise
