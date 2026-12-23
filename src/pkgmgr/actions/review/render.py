from __future__ import annotations

import base64
import hashlib
import os
import re
import tempfile
import unicodedata

from jinja2 import Environment, FileSystemLoader, StrictUndefined

from .collect import collect_review
from .model import Review, ReviewError

TEMPLATE = "review.html.j2"
EMOJI_STYLE = "\ufe0f"
INVISIBLE = re.compile(
    r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f"
    r"\u00ad\u034f\u061c\u115f\u1160\u17b4\u17b5\u180b-\u180f\u200b-\u200f"
    r"\u2028-\u202e\u2060-\u206f\u3164\ufe00-\ufe0f\ufeff\uffa0\ufff0-\ufff8"
    r"\U0001bca0-\U0001bca3\U0001d173-\U0001d17a\U000e0000-\U000e0fff]"
    r"|\r(?!\n|\Z)"
)


def _csp_hash(text: str) -> str:
    digest = hashlib.sha256(str(text).encode("utf-8")).digest()
    return "sha256-" + base64.b64encode(digest).decode("ascii")


def _mark(match: re.Match[str]) -> str:
    """
    Args:
        match: One character that ``INVISIBLE`` found.

    Returns:
        Its code point in angle brackets, or the character itself when it is
        a single U+FE0F right after a symbol, the usual spelling of an emoji.
    """
    text, at, char = match.string, match.start(), match[0]
    if (
        char == EMOJI_STYLE
        and text[at + 1 : at + 2] != EMOJI_STYLE
        and at > 0
        and unicodedata.category(text[at - 1]) == "So"
    ):
        return char
    return f"<U+{ord(char):04X}>"


def _visible(value: object) -> object:
    return INVISIBLE.sub(_mark, value) if type(value) is str else value


def render_review(review: Review) -> str:
    environment = Environment(
        loader=FileSystemLoader(os.path.dirname(os.path.abspath(__file__))),
        autoescape=True,
        undefined=StrictUndefined,
        trim_blocks=True,
        lstrip_blocks=True,
        keep_trailing_newline=True,
        finalize=_visible,
    )
    environment.filters["csp_hash"] = _csp_hash
    return environment.get_template(TEMPLATE).render(review=review)


def write_review(
    cwd: str, out: str, max_file_lines: int, base: str | None, notes: list[str]
) -> str:
    """
    Args:
        cwd: Directory inside the git working copy to review.
        out: Output HTML path, relative to ``cwd`` unless absolute; written as
            a new mode 0600 file renamed onto it, so a symbolic link there is
            replaced, never followed.
        max_file_lines: Diff lines shown per file before the rest is summarised.
        base: Branch whose ``REF..HEAD`` commits are listed, or None.
        notes: Text files shown verbatim at the top of the page.

    Returns:
        The absolute path of the written page.
    """
    html = render_review(
        collect_review(cwd=cwd, max_file_lines=max_file_lines, base=base, notes=notes)
    )
    path = os.path.abspath(os.path.join(cwd, out))
    directory = os.path.dirname(path)
    try:
        os.makedirs(directory, exist_ok=True)
        fd, temp = tempfile.mkstemp(prefix=".review-", suffix=".tmp", dir=directory)
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(html)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp, path)
        except OSError:
            os.unlink(temp)
            raise
    except OSError as exc:
        raise ReviewError(f"cannot write {path!r}: {exc.strerror}") from None
    return path
