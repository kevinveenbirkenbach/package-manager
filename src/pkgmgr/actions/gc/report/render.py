from __future__ import annotations

from pkgmgr.actions.branch.gc import human_size
from pkgmgr.core.text import visible

UNITS = (("d", 86400), ("h", 3600), ("m", 60))
DOCKER_COLUMNS = ("type", "total", "active", "size", "reclaimable")


def _size(value: int | None) -> str:
    return "-" if value is None else human_size(value)


def _text(value: str | None) -> str:
    return "-" if value is None else value


def _age(now: float, stamp: float | None) -> str:
    if not stamp:
        return "-"
    seconds = max(0.0, now - stamp)
    for unit, length in UNITS:
        if seconds >= length:
            return f"{seconds / length:.1f}{unit}"
    return f"{seconds:.0f}s"


def _section(title: str, headers: list[str], rows: list[list[str]]) -> list[str]:
    if not rows:
        return [f"== {visible(title)}", "(none)"]
    table = [headers, *([visible(cell) for cell in row] for row in rows)]
    widths = [max(len(cell) for cell in column) for column in zip(*table)]
    return [f"== {visible(title)}"] + [
        "  ".join(cell.ljust(width) for cell, width in zip(row, widths)).rstrip()
        for row in table
    ]


def _branch(tree: dict) -> str:
    if tree["orphaned"]:
        return "-"
    return tree["branch"] or "(detached)"


def _state(tree: dict) -> str:
    if tree["orphaned"]:
        return "orphaned"
    return "missing" if tree["missing"] else "linked"


def _worktrees(report: dict) -> list[str]:
    now = report["generated_at"]
    return _section(
        "worktrees",
        ["SIZE", "ACTIVE", "FOREIGN", "STATE", "BRANCH", "PATH"],
        [
            [
                _size(t["size_bytes"]),
                _age(now, t["last_activity"]),
                str(t["foreign_entries"]),
                _state(t),
                _branch(t),
                t["path"],
            ]
            for t in report["worktrees"]
        ],
    )


def _preserved(report: dict) -> list[str]:
    return _section(
        "preserved (dirty worktrees)",
        ["PRESERVED", "PATHS", "BRANCH", "PATH", "REASONS"],
        [
            [
                "yes" if p["preserved"] else "no",
                "-" if p["paths"] is None else str(p["paths"]),
                p["branch"] or "(detached)",
                p["path"],
                "; ".join(p["reasons"]),
            ]
            for p in report["preserved"]
        ],
    )


def _roots(report: dict) -> list[str]:
    now = report["generated_at"]
    lines: list[str] = []
    for root in report["roots"]:
        lines += _section(
            f"root {root['root']} (over {human_size(report['threshold_bytes'])})",
            ["SIZE", "AGE", "KIND", "PATH"],
            [
                [
                    _size(c["size_bytes"]),
                    _age(now, c["newest_mtime"]),
                    c["kind"],
                    c["path"],
                ]
                for c in root["children"]
            ],
        )
    return lines


def _core_dumps(report: dict) -> list[str]:
    now = report["generated_at"]
    return _section(
        "core dumps",
        ["SIZE", "APPARENT", "AGE", "PATH"],
        [
            [
                _size(d["size_bytes"]),
                _size(d["apparent_bytes"]),
                _age(now, d["mtime"]),
                d["path"],
            ]
            for d in report["core_dumps"]
        ],
    )


def _docker(report: dict) -> list[str]:
    if report["docker"] is None:
        return []
    return _section(
        "docker",
        ["TYPE", "TOTAL", "ACTIVE", "SIZE", "RECLAIMABLE"],
        [[str(row[key]) for key in DOCKER_COLUMNS] for row in report["docker"]],
    )


def _graphs(report: dict) -> list[str]:
    return _section(
        "code graphs (root missing or no git repository)",
        ["RISK", "SIZE", "REASON", "ROOT", "PATH"],
        [
            [
                g["risk"],
                _size(g["size_bytes"]),
                g["reason"],
                _text(g["root"]),
                g["name"],
            ]
            for g in report["graphs"]
        ],
    )


def _balance(report: dict) -> list[str]:
    return _section(
        "balance",
        ["FILESYSTEM", "TOTAL", "FREE", "ATTRIBUTED"],
        [
            [
                fs["filesystem"],
                _size(fs["total_bytes"]),
                _size(fs["free_bytes"]),
                _size(fs["attributed_bytes"]),
            ]
            for fs in report["balance"]
        ],
    )


def render_text(report: dict) -> str:
    """
    Render a disk_report result as aligned text tables.

    Args:
        report: the dict disk_report returned.

    Returns:
        The tables, one section per report key, newline-joined.
    """
    lines = [
        *_worktrees(report),
        *_preserved(report),
        *_roots(report),
        *_core_dumps(report),
        *_docker(report),
        *_graphs(report),
        *_balance(report),
    ]
    lines += [f"WARN  {visible(warning)}" for warning in report["warnings"]]
    return "\n".join(lines)
