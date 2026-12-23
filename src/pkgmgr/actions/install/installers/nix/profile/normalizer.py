from __future__ import annotations

from collections.abc import Iterable
from typing import Any

from .models import NixProfileEntry


def iter_store_paths(entry: dict[str, Any]) -> Iterable[str]:
    """
    Yield all possible store paths from a nix profile JSON entry.

    Nix has had schema shifts. We support common variants:
      - "storePaths": ["/nix/store/..", ...]
      - "storePaths": "/nix/store/.."  (rare)
      - "storePath": "/nix/store/.."   (some variants)
      - nested "outputs" dict(s) with store paths (best-effort)
    """
    if not isinstance(entry, dict):
        return

    sp = entry.get("storePaths")
    if isinstance(sp, list):
        for p in sp:
            if isinstance(p, str):
                yield p
    elif isinstance(sp, str):
        yield sp

    sp2 = entry.get("storePath")
    if isinstance(sp2, str):
        yield sp2

    outs = entry.get("outputs")
    if isinstance(outs, dict):
        for ov in outs.values():
            if isinstance(ov, dict):
                p = ov.get("storePath")
                if isinstance(p, str):
                    yield p


def normalize_store_path(store_path: str) -> str:
    """
    Normalize store path for matching.
    Currently just strips whitespace; hook for future normalization if needed.
    """
    return (store_path or "").strip()


def _first_text(entry: dict[str, Any], *fields: str) -> str:
    """
    Returns:
        The first of the fields that is set, as text; empty when none is.
    """
    return "".join([str(entry[field]) for field in fields if entry.get(field)][:1])


def normalize_elements(data: dict[str, Any]) -> list[NixProfileEntry]:
    """
    Converts nix profile list JSON into a list of normalized entries.

    JSON formats observed:
      - {"elements": [{...}, {...}]}, where nix takes the position as the name
      - {"elements": {"0": {...}, "1": {...}}}
      - {"elements": {"pkgmgr-1": {...}, "pkgmgr-2": {...}}}
    """
    elements = data.get("elements")
    if isinstance(elements, list):
        elements = dict(enumerate(elements))
    if not isinstance(elements, dict):
        return []

    normalized: list[NixProfileEntry] = []

    for k, entry in elements.items():
        if not isinstance(entry, dict):
            continue

        store_paths = map(normalize_store_path, iter_store_paths(entry))
        normalized.append(
            NixProfileEntry(
                key=str(k),
                name=_first_text(entry, "name"),
                attr_path=_first_text(entry, "attrPath"),
                store_paths=[path for path in store_paths if path],
                origin=_first_text(entry, "originalUrl", "url"),
            )
        )

    return normalized
