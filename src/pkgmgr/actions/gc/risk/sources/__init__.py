from __future__ import annotations

from collections.abc import Callable

from . import compose_items, ignored_items, nix_items, ref_items, store_items

COMPOSE_KINDS = (
    "compose-container",
    "compose-network",
    "compose-image",
    "compose-volume",
)
NIX_KINDS = ("nix-garbage", "nix-generation", "nix-optimise")

DELETERS: dict[str, Callable[[dict, float], str]] = {
    **dict.fromkeys(
        COMPOSE_KINDS, lambda entry, _now: compose_items.delete_compose(entry)
    ),
    **dict.fromkeys(NIX_KINDS, nix_items.delete_nix),
    "objects": lambda entry, _now: store_items.delete_store(entry),
    "clone": lambda entry, _now: store_items.delete_store(entry),
    "ignored": lambda entry, _now: ignored_items.delete_ignored(entry),
    "registration": lambda entry, _now: ref_items.delete_refs(entry),
    "remote-ref": lambda entry, _now: ref_items.delete_refs(entry),
}


def extra_items(repo_roots: list[str], now: float) -> tuple[list[dict], list[str]]:
    """
    Args:
        repo_roots: main worktree roots of the scanned repositories.
        now: epoch seconds the nix generation age is measured against.

    Returns:
        The items of orphaned compose projects, git object stores and
        `.state/` clones, nix garbage and generations, ignored build output,
        prunable worktree registrations and stale remote-tracking refs, read
        without changing anything, and the warnings of every source.
    """
    found: list[dict] = []
    warnings: list[str] = []
    for items, notes in (
        compose_items.compose_items(),
        store_items.store_items(repo_roots),
        nix_items.nix_items(now),
        ignored_items.ignored_items(repo_roots),
        ref_items.ref_items(repo_roots),
    ):
        found += items
        warnings += notes
    return found, warnings
