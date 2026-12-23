from __future__ import annotations

import re

CONFLICT_REPORT = re.compile(
    "An existing package already provides the following file"
    "|There is a conflict for the following files"
)


def conflicting_store_paths(text: str) -> list[str]:
    """
    Args:
      text: the output of a nix command; an install and an upgrade report a
        conflict with different words.

    Returns:
      The store paths of both packages when it reports a file that two packages
      ship, else nothing.
    """
    report = CONFLICT_REPORT.search(text)
    if report is None:
        return []
    return re.findall(r'/nix/store/[0-9a-z]{32}-[^/\s"]+', text[report.end() :])
