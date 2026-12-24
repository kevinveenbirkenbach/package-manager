from __future__ import annotations

import os
import subprocess
from concurrent.futures import Future
from dataclasses import dataclass
from graphlib import TopologicalSorter

from pkgmgr.core.git.run import END_OF_OPTIONS, run

from .model import (
    COMPOSE_PROJECT,
    COMPOSE_WORKING_DIR,
    INIT_PID_NAMESPACE,
    Container,
    Repo,
)

COMMITS_PER_TIP = 250
ANY_REMOTE = "refs/remotes/*"


@dataclass(frozen=True)
class History:
    """
    Attributes:
        parents: the parents of each commit behind the tips read together.
        dates: the commit date of each commit.
        bits: the bit of each base; a base is what commits are compared with:
            a ref, ANY_REMOTE or one of the tips.
        reach: per commit the bits of the bases whose history has it.
        early: the commits with a descendant dated before them or in the same
            second. The walk of `git rev-list a ^b` goes by date and may count
            one of these although b has it.
    """

    parents: dict[str, list[str]]
    dates: dict[str, int]
    bits: dict[str, int]
    reach: dict[str, int]
    early: set[str]

    def holds(self, base: str, sha: str) -> bool | None:
        """
        Args:
            base: a base of the history.
            sha: a commit.

        Returns:
            Whether sha is base or an ancestor of it, None for an unknown one.
        """
        if base not in self.bits or sha not in self.reach:
            return None
        return bool(self.reach[sha] & self.bits[base])

    def beyond(self, sha: str, base: str) -> set[str] | None:
        """
        Args:
            sha: a commit.
            base: a base of the history.

        Returns:
            What `git rev-list sha ^base` lists. None when sha or base is not
            in the history. None as well when a commit that both have, next to
            one that only sha has, is in early: only git can tell its answer.
        """
        if base not in self.bits or sha not in self.reach:
            return None
        found: set[str] = set()
        waiting = [sha]
        while waiting:
            commit = waiting.pop()
            if self.reach[commit] & self.bits[base]:
                if commit in self.early:
                    return None
            elif commit not in found:
                found.add(commit)
                waiting += self.parents[commit]
        return found

    def count(self, shas: list[str], base: str) -> int | None:
        """
        Args:
            shas: commits.
            base: a base of the history.

        Returns:
            What `git rev-list --count <shas> ^base` prints, None as beyond.
        """
        parts = [self.beyond(sha, base) for sha in shas]
        return None if None in parts else len(set().union(*parts))


NO_HISTORY = History({}, {}, {}, {}, set())


@dataclass(frozen=True)
class Answers:
    """
    Attributes:
        history: the commits behind every tip of a plan.
        unlike: the tips that `git cherry` cannot find in the default.
        cherries: the finished `git cherry` call of each tip it may find there.
    """

    history: History
    unlike: set[str]
    cherries: dict[str, Future[str]]


NO_ANSWERS = Answers(NO_HISTORY, set(), {})


# Exception: the check right before a deletion has to ask git again, so _rebuild
# gets the plain Repo and nothing may store these answers on it.
class PlannedRepo(Repo):
    """
    Attributes:
        answers: what was read for all branches at once, for the plan only.
    """

    answers: Answers


def _answers(repo: Repo) -> Answers:
    return repo.answers if isinstance(repo, PlannedRepo) else NO_ANSWERS


def host_pid_namespace() -> bool:
    try:
        return os.readlink("/proc/self/ns/pid") == INIT_PID_NAMESPACE
    except OSError:
        return False


def _git(args: list[str], cwd: str) -> str:
    return run(args, cwd=cwd, scan=True)


def _commit(repo_root: str, ref: str) -> str:
    args = ["rev-parse", "--verify", "--quiet", END_OF_OPTIONS, f"{ref}^{{commit}}"]
    return _git(args, repo_root)


def _config_read(args: list[str], cwd: str, view: str) -> str:
    return run(args, cwd=cwd, scan=True, config_view=view)


def _git_fed(args: list[str], cwd: str, lines: list[str]) -> str:
    return run(args, cwd=cwd, scan=True, input_text="".join(f"{x}\n" for x in lines))


def read_history(
    repo_root: str, bases: dict[str, list[str]], tips: list[str]
) -> History:
    """
    Args:
        repo_root: main worktree root of the repository.
        bases: name -> the commits whose histories together form that base.
        tips: commits; each is a base of its own as well.

    Returns:
        The history of all of them, without a base or tip that is no commit;
        NO_HISTORY above COMMITS_PER_TIP commits per tip, where git answers
        faster tip by tip.

    Raises:
        GitBaseError: when git cannot read a commit.
    """
    starts = {**bases, **{tip: [tip] for tip in tips}}
    limit = COMMITS_PER_TIP * len(tips)
    rows = _commits(repo_root, sorted(set().union(*starts.values())), limit + 1)
    if len(rows) > limit:
        return NO_HISTORY
    parents = {commit: above for _, commit, *above in rows}
    dates = {commit: int(date) for date, commit, *_ in rows}
    bits, reach = _marked(starts, parents)
    early = _spread(parents, dates, reach)
    return History(parents, dates, bits, reach, early)


def _commits(repo_root: str, shas: list[str], count: int) -> list[list[str]]:
    """
    Args:
        repo_root: main worktree root of the repository.
        shas: the commits to start from.
        count: how many commits to list at most.

    Returns:
        Date, commit and parents of each commit in their history.
    """
    args = ["rev-list", "--parents", "--timestamp", f"--max-count={count}", "--stdin"]
    return [line.split(" ") for line in _git_fed(args, repo_root, shas).splitlines()]


def _marked(
    starts: dict[str, list[str]], parents: dict[str, list[str]]
) -> tuple[dict[str, int], dict[str, int]]:
    """
    Args:
        starts: base -> the commits it starts from.
        parents: the parents of each commit.

    Returns:
        The bit of each base that starts from commits only, and per commit
        the bits of the bases that start there.
    """
    known = [base for base, shas in starts.items() if parents.keys() >= set(shas)]
    bits = {base: 1 << place for place, base in enumerate(known)}
    reach = dict.fromkeys(parents, 0)
    for base, bit in bits.items():
        for sha in starts[base]:
            reach[sha] |= bit
    return bits, reach


def _spread(
    parents: dict[str, list[str]], dates: dict[str, int], reach: dict[str, int]
) -> set[str]:
    """
    Args:
        parents: the parents of each commit.
        dates: the commit date of each commit.
        reach: the bits of _marked, changed in place: each commit hands its
            bits on to its ancestors.

    Returns:
        The commits with a descendant dated before them or in the same second.
    """
    earliest = dict(dates)
    early: set[str] = set()
    for commit in reversed(list(TopologicalSorter(parents).static_order())):
        for parent in parents[commit]:
            reach[parent] |= reach[commit]
            earliest[parent] = min(earliest[parent], earliest[commit])
            if earliest[commit] <= dates[parent]:
                early.add(parent)
    return early


def changed_paths(repo_root: str, commits: list[str]) -> dict[str, frozenset[str]]:
    """
    Args:
        repo_root: main worktree root of the repository.
        commits: commits that are no merges.

    Returns:
        The paths each commit changes against its parent, with all whitespace
        removed from the names and submodules left out. Commits with the same
        patch id change the same ones: a patch id ignores whitespace, also in
        names, and whether it covers a submodule is up to the config.
    """
    out = _git_fed(
        [
            "diff-tree",
            "--stdin",
            "-r",
            "--root",
            "--no-renames",
            "--ignore-submodules=all",
            "--name-status",
            "-z",
        ],
        repo_root,
        commits,
    )
    found: dict[str, set[str]] = {commit: set() for commit in commits}
    fields = iter(out.split("\0"))
    for field in fields:
        if field in found:
            paths = found[field]
        elif field:
            paths.add("".join(next(fields).split()))
    return {commit: frozenset(paths) for commit, paths in found.items()}


def _docker(args: list[str]) -> str:
    return subprocess.run(
        ["docker", *args], check=True, capture_output=True, text=True
    ).stdout


def _describe(exc: Exception) -> str:
    if isinstance(exc, subprocess.CalledProcessError):
        return f"{' '.join(exc.cmd)}: {(exc.stderr or '').strip()}"
    return str(exc).strip().splitlines()[0]


def list_compose_containers() -> list[Container] | None:
    """
    Returns:
        Every compose container of the host with the real path of the directory
        its stack was started in, which docker keeps as it was typed; none when
        docker is not installed, None when it does not answer.
    """
    fmt = (
        f'{{{{.Label "{COMPOSE_PROJECT}"}}}}\t'
        f'{{{{.Label "{COMPOSE_WORKING_DIR}"}}}}\t{{{{.Image}}}}\t{{{{.State}}}}'
    )
    try:
        out = _docker(
            ["ps", "-a", "--filter", f"label={COMPOSE_WORKING_DIR}", "--format", fmt]
        )
    except FileNotFoundError:
        return []
    except subprocess.CalledProcessError:
        return None
    rows = [line.split("\t") for line in out.splitlines() if line.count("\t") == 3]
    return [
        Container(project, folder and os.path.realpath(folder), image, state)
        for project, folder, image, state in rows
    ]


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip("/") + "/")


def _process_cwds() -> dict[int, str]:
    cwds: dict[int, str] = {}
    for entry in os.listdir("/proc"):
        if entry.isdigit() and int(entry) != os.getpid():
            try:
                cwds[int(entry)] = os.readlink(f"/proc/{entry}/cwd")
            except OSError:
                continue
    return cwds


def _comm(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/comm", encoding="utf-8") as fh:
            return fh.read().strip()
    except OSError:
        return "?"


def _du_bytes(path: str) -> int | None:
    out = subprocess.run(
        ["du", "-sk", "--", path], check=False, capture_output=True, text=True
    ).stdout.split()
    return int(out[0]) * 1024 if out and out[0].isdigit() else None


def _busy(cwds: dict[int, str], path: str) -> str | None:
    busy = sorted(pid for pid, cwd in cwds.items() if _inside(cwd, path))
    return f"process: pid {busy[0]} ({_comm(busy[0])})" if busy else None
