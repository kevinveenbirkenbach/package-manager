from __future__ import annotations

import os
import shlex
from collections.abc import Iterable

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.text import visible

from ..git_ops import files_of, git_here, listed_files, pathspecs, unstage


def _contents(files: Iterable[str]) -> dict[str, bytes | None]:
    """
    Args:
        files: paths, also of missing files.

    Returns:
        What each of them holds, None when it is not there.
    """
    found: dict[str, bytes | None] = {}
    for path in files:
        found[path] = None
        if os.path.exists(path):
            with open(path, "rb") as f:
                found[path] = f.read()
    return found


def _put_back(path: str, now: bytes | None, content: bytes | None) -> bool:
    """
    Returns:
        Whether the file holds that content again.
    """
    if now == content:
        return True
    try:
        if content is None:
            os.remove(path)
        else:
            # Exception: a file that is emptied first is lost when the disk is full.
            with open(path, "wb" if now is None else "r+b") as f:
                f.write(content)
                f.truncate()
    except OSError:
        return False
    return True


def names(paths: list[str]) -> str:
    return ", ".join(map(visible, paths))


def _listed(paths: list[str]) -> str:
    """
    Returns:
        The paths for a printed git command; none when a terminal would not show one
        as it is, and git then asks for every file.
    """
    plain = names(paths) == ", ".join(paths)
    return f" -- {shlex.join(pathspecs(paths))}" if plain else ""


def _unknown(paths: list[str]) -> list[str]:
    tracked = listed_files("ls-files", "--", *pathspecs(paths)) if paths else []
    return [path for path in paths if path not in tracked]


def _taken_along(added: list[str]) -> list[str]:
    """
    Args:
        added: files that only a hook put into the release commit.

    Returns:
        What to say about those of them that git does not know without it.
    """
    new = [path for path in _unknown(added) if os.path.lexists(path)]
    text = (
        f"{names(new)}: a hook had put that into the release commit. It is still here, "
        "and git does not know it."
    )
    return [text] if new else []


def _asked_by(commands: list[str]) -> list[str]:
    said = "This takes it back and asks before it changes a file:"
    return [said, f"  {' && '.join(commands)}"] if commands else []


class Snapshot:
    """
    Args:
        paths: files, also missing ones. Of a link the file it leads to counts.

    Attributes:
        files: what each of them held at the start, None when it was not there.
    """

    def __init__(self, paths: list[str]) -> None:
        self._paths = paths
        self.files = _contents(self._behind())
        self._index = self._entries()
        self._written: dict[str, bytes | None] = {}

    def _behind(self) -> list[str]:
        return [os.path.relpath(os.path.realpath(name)) for name in self._paths]

    def _entries(self) -> str:
        """
        Returns:
            What the index holds of the files, as git update-index reads it.
        """
        if not self.files:
            return ""
        listing = ["ls-files", "--stage", "--full-name", "-z", "--"]
        return run([*listing, *pathspecs([*self.files])])

    def changed(self) -> list[str]:
        """
        Returns:
            The files that are not as at the start, also when a link leads to
            another file since.
        """
        differing = _contents(self._behind()).items() ^ self.files.items()
        return sorted({path for path, _ in differing})

    def written(self) -> None:
        self._written = _contents(self.files)

    def is_all_of(self, commit: str) -> bool:
        """
        Returns:
            Whether a commit changes only files of the release, to what it wrote.
        """
        changed = files_of(commit)
        differing = ("diff", "--name-only", commit, "--", *pathspecs(changed))
        return (
            bool(changed)
            and _contents(changed).items() <= self._written.items()
            and not listed_files(*differing)
        )

    def _files_back(self) -> list[str]:
        """
        Returns:
            The files that somebody changed after the release had written them, or
            that cannot be written; they stay as they are.
        """
        now = _contents(self.files)
        ours = self._written or now
        return [
            path
            for path, content in self.files.items()
            if now[path] not in (ours[path], content)
            or not _put_back(path, now[path], content)
        ]

    def _index_back(self) -> None:
        """
        Raises:
            GitRunError: another git process locks the index.
        """
        now = self._entries()
        if now == self._index:
            return
        gone = []
        for entry in filter(None, now.split("\0")):
            described, _, path = entry.partition("\t")
            none = "0" * len(described.split()[1])
            gone.append(f"0 {none}\t{path}\0")
        run(
            ["update-index", "-z", "--index-info"],
            input_text="".join([*gone, self._index]),
        )

    def _others(self, *against: str) -> list[str]:
        """
        Args:
            against: with what git diff compares.

        Returns:
            The files that differ there and that the release does not write.
        """
        listed = listed_files("diff", *against, "--name-only", "--relative")
        return [path for path in listed if path not in self.files]

    def _asking(self, changed: list[str], staged: list[str]) -> list[str]:
        """
        Args:
            changed: files that stay as they are.
            staged: those that somebody has staged.

        Returns:
            The commands that ask for each of them what to take back. A file that
            was there before git knew it has none.
        """
        gone = _unknown(changed)
        tracked = [path for path in changed if path not in gone]
        new = [os.path.abspath(path) for path in gone if self.files.get(path) is None]
        plain = new if names(new) == ", ".join(new) else []
        both = "restore -p --source=HEAD --staged --worktree"
        asking = (
            (tracked, f"{git_here()} restore -p{_listed(tracked)}"),
            (staged, f"{git_here()} {both}{_listed(staged)}"),
            (plain, f"rm -i -- {shlex.join(plain)}"),
        )
        return [command for paths, command in asking if paths]

    def _locked(self, added: list[str]) -> tuple[list[str], list[str]]:
        """
        Args:
            added: files that only a hook put into the release commit.

        Returns:
            What to say and to run when git could not put the index back.
        """
        try:
            self._index_back()
            unstage(added)
        except GitRunError as exc:
            touched = _listed([*self.files, *added])
            return (
                [f"The new version is still staged, because {exc}"],
                [f"{git_here()} reset --quiet{touched}"],
            )
        return [], []

    def take_back(self, added: list[str], was_clean: bool) -> str:
        """
        Args:
            added: files that only a hook put into the release commit.
            was_clean: whether git knew no other change at the start.

        Returns:
            What stays of the files and the index, with the command that takes it
            back; empty when nothing does.
        """
        changed = self._files_back()
        left, commands = self._locked(added)
        left += _taken_along(added)
        staged = self._others("--cached") if was_clean and not commands else []
        if was_clean:
            changed += self._others()
        changed = [path for path in changed if path not in staged]
        if changed or staged:
            left.append(
                f"{names([*changed, *staged])}: that changed while the release was "
                "running, or cannot be written, so it stays as it is. Commit it, or "
                "take it back."
            )
        left += _asked_by([*commands, *self._asking(changed, staged)])
        return "\n".join(left)
