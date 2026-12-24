from __future__ import annotations

import os
import shlex
from collections import defaultdict
from collections.abc import Iterable

from pkgmgr.core.git import GitRunError, run
from pkgmgr.core.git.commands import add
from pkgmgr.core.text import visible

from ..files.textfile import Texts, content_of
from ..git_ops import files_of, git_here, listed_files, pathspecs, unstage


def _contents(files: Iterable[str]) -> dict[str, bytes | None]:
    """
    Args:
        files: paths, also of missing files.

    Returns:
        What each of them holds, None when it is not there.
    """
    return {path: content_of(path) for path in files}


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


def _gone(path: str, entry: str) -> str:
    """
    Args:
        path: a file of the index.
        entry: what the index holds of it, as git update-index reads it.

    Returns:
        The line that takes it out of the index.
    """
    return f"0 {'0' * len(entry.split()[1])}\t{path}\0"


def _asked_by(commands: list[str]) -> list[str]:
    said = "This takes it back and asks before it changes a file:"
    return [said, f"  {' && '.join(commands)}"] if commands else []


class Snapshot:
    """
    Args:
        paths: files, also missing ones. Of a link the file it leads to counts.

    Attributes:
        files: what each of them held at the start, None when it was not there.
        written: that, and every text the release has given each of them since.
    """

    def __init__(self, paths: list[str]) -> None:
        self._paths = paths
        self.files = _contents(self._behind())
        self.written: Texts = {path: [text] for path, text in self.files.items()}
        self._index = self._entries()
        self._staged: dict[str, str] | None = self._index

    def _behind(self) -> list[str]:
        return [os.path.relpath(os.path.realpath(name)) for name in self._paths]

    def _entries(self) -> dict[str, str]:
        """
        Returns:
            What the index holds of the files, by their names from the top of the
            repository, as git update-index reads it.
        """
        listing = ["ls-files", "--stage", "--full-name", "-z", "--"]
        listed = run([*listing, *pathspecs([*self.files])]) if self.files else ""
        found: defaultdict[str, str] = defaultdict(str)
        for entry in filter(None, listed.split("\0")):
            found[entry.partition("\t")[2]] += f"{entry}\0"
        return dict(found)

    @staticmethod
    def _relative(files: Iterable[str]) -> list[str]:
        """
        Args:
            files: names as the index has them, from the top of the repository.
        """
        top = run(["rev-parse", "--show-prefix"])
        return sorted(os.path.relpath(path, top) for path in files)

    def changed(self) -> list[str]:
        """
        Returns:
            The files that are not as at the start, also when a link leads to
            another file since.
        """
        differing = _contents(self._behind()).items() ^ self.files.items()
        return sorted({path for path, _ in differing})

    def _edited(self, now: dict[str, bytes | None]) -> list[str]:
        """
        Args:
            now: what the files hold.

        Returns:
            The files that hold neither what was there at the start nor a text of
            the release.
        """
        return [path for path in now if now[path] not in self.written[path]]

    def _refuse_edits(self) -> None:
        """
        Raises:
            RuntimeError: somebody else has changed or staged one of the files, so
                the release would take that along.
        """
        edits = self._edited(_contents(self.files))
        edits += self._relative(self._restaged(""))
        if edits:
            raise RuntimeError(
                f"Somebody changed {names([*dict.fromkeys(edits)])} while the "
                "release was running, so it stopped before it staged the version."
            )

    def stage(self, files: list[str], preview: bool) -> None:
        """
        Args:
            files: what the release has written, as pathspecs.
            preview: only print the command.

        Raises:
            GitRunError: git refuses it; the index is as before.
            RuntimeError: as _refuse_edits raises it.
        """
        if not preview:
            self._refuse_edits()
        before, self._staged = self._staged, None
        try:
            add(files, preview=preview)
        except GitRunError:
            self._staged = before
            raise
        self._staged = self._entries()

    def is_all_of(self, commit: str) -> bool:
        """
        Returns:
            Whether a commit changes only files of the release, to what it wrote.
        """
        changed = files_of(commit)
        differing = ("diff", "--name-only", commit, "--", *pathspecs(changed))
        return (
            bool(changed)
            and all(
                text in self.written.get(path, [])
                for path, text in _contents(changed).items()
            )
            and not listed_files(*differing)
        )

    def _files_back(self) -> list[str]:
        """
        Returns:
            The files that hold neither what the release has written nor what was
            there before, or that cannot be written; they stay as they are.
        """
        now = _contents(self.files)
        edited = self._edited(now)
        return [
            path
            for path, content in self.files.items()
            if path in edited or not _put_back(path, now[path], content)
        ]

    def _restaged(self, commit: str) -> set[str]:
        """
        Args:
            commit: the release commit, empty when there is none.

        Returns:
            The names in the index of the files that somebody else has staged, or
            taken out of it. What a hook has put into the release commit is none of
            them.
        """
        if self._staged is None:
            # Exception: Ctrl-C while git was staging; what is there now is taken
            # for the text of the release.
            return set()
        now, own = self._entries(), (self._index, self._staged)
        theirs = {
            path
            for path in {**self._index, **self._staged, **now}
            if all(now.get(path) != known.get(path) for known in own)
        }
        if commit and theirs:
            theirs &= {*listed_files("diff", "--cached", "--name-only", commit)}
        return theirs

    def _index_back(self, theirs: set[str]) -> None:
        """
        Args:
            theirs: names in the index that stay as they are.

        Raises:
            GitRunError: another git process locks the index.
        """
        now = self._entries()
        lines: list[str] = []
        for path in {**now, **self._index}:
            before = self._index.get(path)
            if path in theirs or now.get(path) == before:
                continue
            lines += [_gone(path, now[path])] if path in now else []
            lines += [before] if before else []
        if lines:
            info = ["update-index", "-z", "--index-info"]
            run(info, input_text="".join(lines))

    def _all_back(
        self, theirs: set[str], added: list[str]
    ) -> tuple[list[str], list[str]]:
        """
        Args:
            theirs: names in the index that stay as they are.
            added: files that only a hook put into the release commit.

        Returns:
            The files that are still staged, and why the ones of the release are.
        """
        try:
            self._index_back(theirs)
            unstage(added)
        except GitRunError as exc:
            known = self._relative({**self._entries(), **self._index})
            why = f"The new version is still staged, because {exc}"
            return [*known, *added], [why]
        return self._relative(theirs), []

    def _others(self, *against: str) -> list[str]:
        """
        Args:
            against: with what git diff compares.

        Returns:
            The files that differ there and that the release does not write.
        """
        listed = listed_files("diff", *against, "--name-only", "--relative")
        return [path for path in listed if path not in self.files]

    def _asking(
        self, kept: list[str], changed: list[str], staged: list[str]
    ) -> list[str]:
        """
        Args:
            kept: files of the release that are still staged.
            changed: files that stay as they are.
            staged: other files that somebody has staged.

        Returns:
            The commands that ask for each of them what to take back. A file that
            was there before git knew it has none.
        """
        unknown = self.files.keys() - self._relative(self._index)
        tracked = [path for path in changed if path not in unknown]
        gone = [path for path in changed if path in unknown]
        new = [os.path.abspath(path) for path in gone if self.files[path] is None]
        plain = new if names(new) == ", ".join(new) else []
        both = "restore -p --source=HEAD --staged --worktree"
        # Exception: git compares the file itself with HEAD for the command above, so
        # it finds nothing where only the staged text differs.
        asking = (
            (kept, f"{git_here()} reset -p{_listed(kept)}"),
            (tracked, f"{git_here()} restore -p{_listed(tracked)}"),
            (staged, f"{git_here()} {both}{_listed(staged)}"),
            (plain, f"rm -i -- {shlex.join(plain)}"),
        )
        return [command for paths, command in asking if paths]

    def take_back(self, commit: str, was_clean: bool) -> str:
        """
        Args:
            commit: the release commit, which no branch has any more; empty when
                there is none.
            was_clean: whether git knew no other change at the start.

        Returns:
            What stays of the files and the index, with the command that takes it
            back; empty when nothing does.
        """
        added = [p for p in files_of(commit) if p not in self.files] if commit else []
        changed = self._files_back()
        theirs = self._restaged(commit)
        kept, left = self._all_back(theirs, added)
        left += _taken_along(added)
        staged: list[str] = []
        if was_clean:
            staged = [path for path in self._others("--cached") if path not in kept]
            changed += self._others()
        changed = [path for path in changed if path not in staged]
        stays = [*dict.fromkeys([*self._relative(theirs), *changed, *staged])]
        if stays:
            left.append(
                f"{names(stays)}: that changed while the release was running, or cannot "
                "be written, so it stays as it is. Commit it, or take it back."
            )
        left += _asked_by(self._asking(kept, changed, staged))
        return "\n".join(left)
