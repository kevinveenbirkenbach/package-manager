from __future__ import annotations

import os
import re


def update_flake_version(
    flake_path: str,
    new_version: str,
    preview: bool = False,
    current: str | None = None,
) -> None:
    """
    Args:
      flake_path: the flake.nix to update.
      new_version: the version to write.
      preview: only print what would change.
      current: the version the project has now. Only assignments that hold
        it are rewritten, so a pinned dependency keeps its version; when no
        assignment holds it, every version assignment is rewritten.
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

    pattern = r'(version\s*=\s*")([^"]+)(")'
    found = {m.group(2) for m in re.finditer(pattern, content)}
    if not found:
        print("[WARN] No version found in flake.nix.")
        return

    replaced = {current} if current in found else found
    new_content = re.sub(
        pattern,
        lambda m: (
            f"{m.group(1)}{new_version}{m.group(3)}"
            if m.group(2) in replaced
            else m.group(0)
        ),
        content,
    )

    if preview:
        print(f"[PREVIEW] Would update flake.nix version to {new_version}")
        return

    with open(flake_path, "w", encoding="utf-8") as f:
        f.write(new_content)

    print(f"Updated flake.nix version to {new_version}")
