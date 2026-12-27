from __future__ import annotations

import contextlib
import json
import os
from pathlib import Path
from typing import Any

try:
    from jinja2 import (
        Environment,
        FileSystemLoader,
        StrictUndefined,
        select_autoescape,
    )
except ImportError as exc:  # pragma: no cover
    Environment = None  # type: ignore
    FileSystemLoader = None  # type: ignore
    StrictUndefined = None  # type: ignore
    _JINJA_IMPORT_ERROR = exc
else:
    _JINJA_IMPORT_ERROR = None


def _toml_text(value: str) -> str:
    """
    Args:
        value: any text.

    Returns:
        It as a quoted TOML string.
    """
    return json.dumps(value, ensure_ascii=False).replace("\x7f", "\\u007f")


def _partial(path: str) -> str:
    """
    Args:
        path: an output file.

    Returns:
        The hidden sibling its content is written to before it is published.
    """
    head, tail = os.path.split(path)
    return os.path.join(head, f".{tail}.pkgmgr-partial")


def _create(path: str, text: str) -> None:
    """
    Args:
        path: the output file; must not exist yet.
        text: its whole content.

    Raises:
        FileExistsError: path already exists; it is left untouched.
    """
    created = False
    try:
        with open(path, "x", encoding="utf-8") as handle:
            created = True
            handle.write(text)
    except BaseException:
        if created:
            os.remove(path)
        raise


def _write_new(path: str, text: str) -> None:
    """
    Args:
        path: the output file; must not exist yet.
        text: its whole content.

    Raises:
        FileExistsError: path already exists; it is left untouched.
    """
    partial = _partial(path)
    try:
        with open(partial, "w", encoding="utf-8") as handle:
            handle.write(text)
        try:
            os.link(partial, path)
        except FileExistsError:
            raise
        except OSError:
            _create(path, text)
    finally:
        with contextlib.suppress(FileNotFoundError):
            os.remove(partial)


class TemplateRenderer:
    def __init__(self) -> None:
        self.templates_dir = self._resolve_templates_dir()

    def render(
        self,
        *,
        repo_dir: str,
        context: dict[str, Any],
        preview: bool,
        resume: bool,
    ) -> None:
        """
        Args:
            repo_dir: the directory the outputs go to.
            context: the template variables.
            preview: print instead of writing.
            resume: keep outputs an interrupted create already wrote.

        Raises:
            FileExistsError: when an output exists and resume is False.
        """
        if preview:
            self._preview()
            return

        if Environment is None:
            raise RuntimeError(
                "Jinja2 is required but not available. "
                f"Import error: {_JINJA_IMPORT_ERROR}"
            )

        env = Environment(
            loader=FileSystemLoader(self.templates_dir),
            undefined=StrictUndefined,
            autoescape=select_autoescape(
                enabled_extensions=(
                    "html",
                    "htm",
                    "xml",
                    "html.j2",
                    "htm.j2",
                    "xml.j2",
                ),
                default_for_string=False,
                default=False,
            ),
            keep_trailing_newline=True,
        )
        env.filters["toml"] = _toml_text

        for root, _, files in os.walk(self.templates_dir):
            for fn in files:
                if not fn.endswith(".j2"):
                    continue

                abs_src = os.path.join(root, fn)
                rel_src = os.path.relpath(abs_src, self.templates_dir)
                rel_out = rel_src[:-3]
                abs_out = os.path.join(repo_dir, rel_out)
                if resume:
                    with contextlib.suppress(FileNotFoundError):
                        os.remove(_partial(abs_out))
                    if os.path.lexists(abs_out):
                        continue

                os.makedirs(os.path.dirname(abs_out), exist_ok=True)
                _write_new(abs_out, env.get_template(rel_src).render(**context))

    def _preview(self) -> None:
        for root, _, files in os.walk(self.templates_dir):
            for fn in files:
                if fn.endswith(".j2"):
                    rel = os.path.relpath(os.path.join(root, fn), self.templates_dir)
                    print(f"[Preview] Would render template: {rel} -> {rel[:-3]}")

    @staticmethod
    def _resolve_templates_dir() -> str:
        return str(Path(__file__).resolve().parent / "skeleton")
