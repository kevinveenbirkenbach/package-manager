from __future__ import annotations

import os


def write_text(path: str, content: str) -> None:
    """
    Args:
        path: a file of the repository, which keeps the line end of its first
            line, or a new one.
        content: its whole new text, each line ended by a line feed alone.
    """
    line_end = "\n"
    if os.path.exists(path):
        with open(path, "rb") as f:
            line_end = "\r\n" if f.readline().endswith(b"\r\n") else "\n"
    with open(path, "w", encoding="utf-8", newline=line_end) as f:
        f.write(content)
