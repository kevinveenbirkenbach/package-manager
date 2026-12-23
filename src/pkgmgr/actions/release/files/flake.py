from __future__ import annotations

import os

from pkgmgr.core.version.flake import own_versions

from .textfile import write_text


def update_flake_version(
    flake_path: str, new_version: str, preview: bool = False
) -> None:
    """
    Args:
      flake_path: the flake.nix to update.
      new_version: the version of the repository's own package; a dependency
        that the file pins keeps its version.
      preview: only print what would change.
    """
    if not os.path.exists(flake_path):
        print("[INFO] flake.nix not found, skipping.")
        return

    try:
        with open(flake_path, encoding="utf-8") as f:
            content = f.read()
    except (OSError, UnicodeDecodeError) as exc:
        print(f"[WARN] Could not read flake.nix: {exc}")
        return

    found = own_versions(content, os.path.dirname(os.path.abspath(flake_path)))
    if not found:
        print("[WARN] flake.nix sets no version for this project, it stays as it is.")
        return

    if preview:
        print(f"[PREVIEW] Would update flake.nix version to {new_version}")
        return

    for match in reversed(found):
        start, end = match.span("version")
        content = content[:start] + new_version + content[end:]
    write_text(flake_path, content)

    print(f"Updated flake.nix version to {new_version}")
