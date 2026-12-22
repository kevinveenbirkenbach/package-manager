from __future__ import annotations

import os
import re
import stat
from pathlib import Path

from ..gh import OVERRIDES
from ..paths import config_home
from ..report import Report

EXPORT = re.compile(rf"^\s*(export\s+)?({'|'.join(OVERRIDES)})\s*=")
SHELL_FILES = (
    ".bashrc",
    ".bash_profile",
    ".profile",
    ".zshrc",
    ".zshenv",
    ".zprofile",
)


def _listed(names: list[str]) -> str:
    return f": {', '.join(names)}" if names else ""


def check_modes(report: Report, config_dir: Path) -> None:
    for path in [config_dir, *sorted(config_dir.rglob("*"))]:
        wanted = 0o700 if path.is_dir() else 0o600
        info = path.stat()
        mode = stat.S_IMODE(info.st_mode)
        report.check(
            mode & ~wanted == 0 and info.st_uid == os.getuid(),
            f"{path}: mode {oct(mode)}, uid {info.st_uid} "
            f"(want {oct(wanted)} or stricter, own uid)",
        )


def _exports(path: Path) -> list[str]:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return []
    lines = enumerate(text.splitlines(), 1)
    return [f"{path}:{number}" for number, raw in lines if EXPORT.match(raw)]


def check_environment(report: Report) -> None:
    files = [
        *sorted((config_home() / "environment.d").glob("*.conf")),
        *(Path.home() / name for name in SHELL_FILES),
    ]
    hits = [hit for path in files for hit in _exports(path)]
    report.check(
        not hits,
        "no token variable in environment.d or shell files (it overrides every "
        f"gh config, the operator's write login too){_listed(hits)}",
    )
    set_here = [key for key in OVERRIDES if os.environ.get(key)]
    report.check(not set_here, f"no token variable in this shell{_listed(set_here)}")
