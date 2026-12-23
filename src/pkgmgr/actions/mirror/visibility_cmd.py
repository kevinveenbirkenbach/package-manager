from __future__ import annotations

from .consent import agreed
from .context import for_each
from .git_remote import git_targets
from .printing import described, print_header
from .remote_provision import set_visibility
from .types import RepoMirrorContext, Repository


def set_mirror_visibility(
    selected_repos: list[Repository],
    repositories_base_dir: str,
    all_repos: list[Repository],
    *,
    visibility: str,
    preview: bool = False,
) -> bool:
    """
    Set the remote visibility of every git mirror of each selected repository.

    Args:
        selected_repos: the repositories.
        repositories_base_dir: base directory of repositories without a
            `directory` setting.
        all_repos: every configured repository.
        visibility: "private" or "public".
        preview: change nothing.

    Returns:
        Whether every mirror of every repository has that visibility now.
    """
    if visibility not in ("private", "public"):
        raise ValueError("visibility must be 'private' or 'public'")

    def apply(repo: Repository, ctx: RepoMirrorContext) -> bool:
        print_header("[MIRROR VISIBILITY]", ctx)
        allowed = agreed(
            repo, ctx, f"Make the repositories there {visibility}?", preview
        )
        done = allowed is ctx
        for name, url in git_targets(repo, allowed).items():
            print(f"[MIRROR VISIBILITY] applying to {described(name, url)}")
            done &= set_visibility(
                url=url,
                private=visibility == "private",
                description=str(repo.get("description", "")),
                preview=preview,
            )
        return done

    return for_each(selected_repos, repositories_base_dir, all_repos, apply)
