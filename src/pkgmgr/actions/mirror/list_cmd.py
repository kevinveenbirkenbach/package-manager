from __future__ import annotations

from .context import for_each
from .printing import print_header, print_named_mirrors
from .types import RepoMirrorContext, Repository

SOURCES = {
    "config": ("config",),
    "file": ("file",),
    "resolved": ("resolved",),
    "all": ("config", "file", "resolved"),
}


def list_mirrors(
    selected_repos: list[Repository],
    repositories_base_dir: str,
    all_repos: list[Repository],
    source: str = "all",
) -> bool:
    """
    List mirrors for the selected repositories.

    source:
      - "config"   → only mirrors from configuration
      - "file"     → only mirrors from MIRRORS file
      - "resolved" → merged view (config + file, as every command uses it)
      - "all"      → show config + file + resolved

    Returns whether every MIRRORS file could be read.
    """

    def show(_repo: Repository, ctx: RepoMirrorContext) -> bool:
        blocks = {
            "config": ("config mirrors", ctx.config_mirrors),
            "file": ("MIRRORS file", ctx.file_mirrors),
            "resolved": ("resolved mirrors", ctx.resolved_mirrors),
        }
        print_header("[MIRROR]", ctx)
        for block in SOURCES[source]:
            print_named_mirrors(*blocks[block])
        return True

    return for_each(selected_repos, repositories_base_dir, all_repos, show)
