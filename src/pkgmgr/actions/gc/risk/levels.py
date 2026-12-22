from __future__ import annotations

LOW = "low"
MEDIUM = "medium"
HIGH = "high"
LEVELS = (LOW, MEDIUM, HIGH)
DAY_S = 86400
IDLE_DAYS = 7
TMP_AGE_S = DAY_S


def rank(level: str) -> int:
    return LEVELS.index(level)


def item(kind: str, name: str, risk: str, reason: str, **facts: object) -> dict:
    """
    Args:
        kind: worktree, branch, stale, image, build-cache, container, volume,
            tmp, graph, or a kind of sources.DELETERS (compose-*, objects,
            clone, nix-*, ignored, registration, remote-ref).
        name: what the item deletes: a path, branch, docker id or volume name.
        risk: one of LEVELS.
        reason: why the item has that risk.
        facts: kind-specific fields; size_bytes is read by the totals.

    Returns:
        One plan item; result stays None until an apply sets it.
    """
    return {
        "kind": kind,
        "name": name,
        "risk": risk,
        "reason": reason,
        "size_bytes": None,
        **facts,
        "result": None,
    }
