from __future__ import annotations

from pkgmgr.core.git.urls import redact_urls

from .context import for_each
from .printing import print_header
from .types import MirrorMap, RepoMirrorContext, Repository


def _only_in(label: str, mirrors: MirrorMap, others: MirrorMap) -> None:
    for name, url in sorted(mirrors.items()):
        if name not in others:
            print(f"  {label} {name}: {redact_urls(url)}")


def _show(_repo: Repository, ctx: RepoMirrorContext) -> bool:
    print_header("[MIRROR DIFF]", ctx)
    config_m = ctx.config_mirrors
    file_m = ctx.file_mirrors

    if not config_m and not file_m:
        print("  No mirrors configured in config or MIRRORS file.")
        return True

    _only_in("[ONLY IN CONFIG]", config_m, file_m)
    _only_in("[ONLY IN FILE]  ", file_m, config_m)
    for name in sorted(set(config_m) & set(file_m)):
        if config_m[name] != file_m[name]:
            print(
                f"  [URL MISMATCH]  {name}:\n"
                f"      config: {redact_urls(config_m[name])}\n"
                f"      file:   {redact_urls(file_m[name])}"
            )

    if config_m == file_m:
        print("  [OK] Mirrors in config and MIRRORS file are in sync.")
    return True


def diff_mirrors(
    selected_repos: list[Repository],
    repositories_base_dir: str,
    all_repos: list[Repository],
) -> bool:
    """
    Show differences between config mirrors and MIRRORS file.

    - Mirrors present only in config are reported as "ONLY IN CONFIG".
    - Mirrors present only in MIRRORS file are reported as "ONLY IN FILE".
    - Mirrors with same name but different URLs are reported as "URL MISMATCH".

    Returns whether every MIRRORS file could be read.
    """
    return for_each(selected_repos, repositories_base_dir, all_repos, _show)
