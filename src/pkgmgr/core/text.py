from __future__ import annotations


def visible(text: str) -> str:
    """
    Args:
        text: words of a repository or a server on their way to the terminal.

    Returns:
        The text with each character that does not print as itself, such as
        an escape sequence or a line break, written as a backslash escape.
    """
    return "".join(
        char if char.isprintable() else char.encode("unicode_escape").decode("ascii")
        for char in text
    )
