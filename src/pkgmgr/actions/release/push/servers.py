from __future__ import annotations

from dataclasses import dataclass

from pkgmgr.actions.repository._trusted import refuse_unsafe_config, try_git
from pkgmgr.core.git import run
from pkgmgr.core.git.urls import redact_urls, url_allowed
from pkgmgr.core.text import visible

from ..git_ops import can_name, git_here, server_refs


def shown(addresses: list[str]) -> str:
    return ", ".join(redact_urls(visible(address)) for address in addresses)


def tags_of_server(branch: str, head: str) -> dict[str, str]:
    """
    Args:
        branch: the main branch, which is checked out.
        head: its commit here.

    Returns:
        Every tag of the server with the commit it marks.

    Raises:
        RuntimeError: the main branch here is not the one of the server.
    """
    main = f"refs/heads/{branch}"
    commits = server_refs("origin", main, "refs/tags/*")
    if commits.pop(main, None) != head:
        raise RuntimeError(
            f"Your {branch} is not the {branch} of the server, so nothing was "
            f"tagged. Run '{git_here()} pull --ff-only' and repeat. Commits that "
            "only you have get there through a pull request."
        )
    return {ref.removeprefix("refs/tags/"): commit for ref, commit in commits.items()}


def _addresses(remote: str) -> tuple[str, list[str]]:
    """
    Args:
        remote: the remote the branch goes to.

    Returns:
        The address it is fetched from, and those it is pushed to.

    Raises:
        RuntimeError: the config of the repository names a program that git would
            run for one of them, there is no such remote, or its name would be an
            option in a printed command.
    """
    if not can_name(remote):
        raise RuntimeError(f"No command can name the remote {visible(remote)}.")
    refuse_unsafe_config(".")
    fetched = run(["remote", "get-url", "--", remote])
    pushed = run(["remote", "get-url", "--push", "--all", "--", remote]).split("\n")
    for address in (fetched, *pushed):
        if not url_allowed(address):
            raise RuntimeError(f"{redact_urls(visible(address))} may not be asked.")
    return fetched, pushed


@dataclass(frozen=True)
class Answers:
    """
    Attributes:
        own: the object of a version tag here.
        there: the addresses that were asked, and what each has as that tag: the
            object, an empty text without one, None when it does not answer.
    """

    own: str
    there: dict[str, str | None]

    @property
    def silent(self) -> str:
        return shown(
            [address for address, found in self.there.items() if found is None]
        )

    @property
    def missing(self) -> list[str]:
        return [
            address
            for address, found in self.there.items()
            if found not in (None, self.own)
        ]

    @property
    def taken(self) -> list[str]:
        """
        Returns:
            The addresses that have another tag of the same name.
        """
        return [
            address
            for address, found in self.there.items()
            if found not in (None, "", self.own)
        ]

    def is_anywhere(self) -> bool:
        return self.own in self.there.values()


def ask(tag: str, remote: str) -> Answers:
    """
    Args:
        tag: a version tag that is here.
        remote: the remote of which every address is asked that takes a push.

    Raises:
        RuntimeError: as _addresses raises it.
    """
    ref = f"refs/tags/{tag}"
    there: dict[str, str | None] = {}
    for address in _addresses(remote)[1]:
        try:
            there[address] = server_refs(address, ref).get(ref, "")
        except RuntimeError:
            there[address] = None
    return Answers(run(["rev-parse", ref]), there)


def is_outrun(branch: str, remote: str) -> bool:
    """
    Returns:
        Whether the remote has commits of the branch that are not here, so that it
        refuses the release commit for good; not when it does not answer.
    """
    try:
        fetched, _ = _addresses(remote)
        tips = server_refs(fetched, f"refs/heads/{branch}").values()
    except RuntimeError:
        return False
    return any(
        try_git(".", "merge-base", "--is-ancestor", tip, "HEAD") is None for tip in tips
    )


def is_passed(branch: str, remote: str) -> bool:
    """
    Returns:
        Whether the branch of the remote holds HEAD and newer commits, so that a push
        of it has nothing to bring; not when it does not answer.
    """
    ref = f"refs/heads/{branch}"
    try:
        _addresses(remote)
        run(["fetch", "--quiet", "--no-tags", "--refmap=", "--", remote, ref])
        tip = run(["rev-parse", "FETCH_HEAD"])
    except RuntimeError:
        return False
    ahead = tip != run(["rev-parse", "HEAD"])
    return (
        ahead and try_git(".", "merge-base", "--is-ancestor", "HEAD", tip) is not None
    )
