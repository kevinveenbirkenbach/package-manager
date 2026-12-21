from __future__ import annotations

import re

SECRET = re.compile(r"\b(github_pat_|gh[pousr]_)[A-Za-z0-9_]+")


def redact(text: str) -> str:
    """
    Args:
        text: a line that may hold a GitHub token.

    Returns:
        The line with every token body replaced by `<redacted>`.
    """
    return SECRET.sub(r"\1<redacted>", text)


class Report:
    def __init__(self) -> None:
        self.fails = 0
        self.warns = 0

    def line(self, level: str, text: str) -> None:
        self.fails += level == "FAIL"
        self.warns += level == "WARN"
        print(f"{level:<4} {redact(text)}", flush=True)

    def check(self, ok: bool, text: str) -> None:
        self.line("OK" if ok else "FAIL", text)
