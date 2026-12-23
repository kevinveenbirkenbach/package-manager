from __future__ import annotations

import os
import re

from .textfile import write_text


def update_pkgbuild_version(
    pkgbuild_path: str, new_version: str, preview: bool = False
) -> None:
    if not os.path.exists(pkgbuild_path):
        print("[INFO] PKGBUILD not found, skipping.")
        return

    try:
        with open(pkgbuild_path, encoding="utf-8") as f:
            content = f.read()
    except (OSError, UnicodeDecodeError) as exc:
        print(f"[WARN] Could not read PKGBUILD: {exc}")
        return

    content, _ = re.subn(
        r"^(pkgver\s*=\s*)(.+)$",
        lambda m: f"{m.group(1)}{new_version}",
        content,
        flags=re.MULTILINE,
    )
    content, _ = re.subn(
        r"^(pkgrel\s*=\s*)(.+)$",
        lambda m: f"{m.group(1)}1",
        content,
        flags=re.MULTILINE,
    )

    if preview:
        print(f"[PREVIEW] Would update PKGBUILD to pkgver={new_version}, pkgrel=1")
        return

    write_text(pkgbuild_path, content)

    print(f"Updated PKGBUILD to pkgver={new_version}, pkgrel=1")
