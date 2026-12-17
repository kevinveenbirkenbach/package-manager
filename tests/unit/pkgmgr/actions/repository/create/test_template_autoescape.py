from __future__ import annotations

import os
import tempfile
import unittest
from contextlib import ExitStack
from unittest.mock import Mock, patch

from pkgmgr.actions.repository.create.templates import TemplateRenderer

MODULE = "pkgmgr.actions.repository.create.templates"


def _full_disk(mode: str):
    """
    Args:
        mode: the open mode whose writes fail.

    Returns:
        An open() stand-in whose handles of that mode raise ENOSPC on write.
    """
    real_open = open

    def opener(path, open_mode, *args, **kwargs):
        handle = real_open(path, open_mode, *args, **kwargs)
        if open_mode == mode:
            handle.write = Mock(side_effect=OSError(28, "No space left"))
        return handle

    return opener


def _no_hard_links():
    return patch(f"{MODULE}.os.link", side_effect=OSError(1, "Operation not permitted"))


class TestTemplateAutoescape(unittest.TestCase):
    def setUp(self) -> None:
        tpl = tempfile.TemporaryDirectory()
        out = tempfile.TemporaryDirectory()
        self.addCleanup(tpl.cleanup)
        self.addCleanup(out.cleanup)
        self.tpl, self.out = tpl.name, out.name

    def _template(self, name: str) -> None:
        with open(os.path.join(self.tpl, name), "w", encoding="utf-8") as fh:
            fh.write("{{ value }}")

    def _render(self, value: str, resume: bool, *patches) -> None:
        with ExitStack() as stack:
            stack.enter_context(
                patch.object(
                    TemplateRenderer, "_resolve_templates_dir", return_value=self.tpl
                )
            )
            for extra in patches:
                stack.enter_context(extra)
            TemplateRenderer().render(
                repo_dir=self.out,
                context={"value": value},
                preview=False,
                resume=resume,
            )

    def _readme(self) -> str:
        with open(os.path.join(self.out, "README.md"), encoding="utf-8") as fh:
            return fh.read()

    def test_markup_templates_escape_and_others_stay_raw(self) -> None:
        names = ["page.html.j2", "page.htm.j2", "feed.xml.j2", "README.md.j2"]
        for name in names:
            self._template(name)
        self._render("<b>", False)
        rendered = {}
        for name in names:
            with open(os.path.join(self.out, name[:-3]), encoding="utf-8") as fh:
                rendered[name[:-3]] = fh.read()
        self.assertEqual(rendered["page.html"], "&lt;b&gt;")
        self.assertEqual(rendered["page.htm"], "&lt;b&gt;")
        self.assertEqual(rendered["feed.xml"], "&lt;b&gt;")
        self.assertEqual(rendered["README.md"], "<b>")

    def test_a_failed_write_leaves_no_partial_output(self) -> None:
        self._template("README.md.j2")
        failing = patch(f"{MODULE}.open", side_effect=_full_disk("w"), create=True)
        with self.assertRaises(OSError):
            self._render("v", True, failing)
        self.assertEqual(os.listdir(self.out), [])

    def test_a_filesystem_without_hard_links_still_gets_the_output(self) -> None:
        self._template("README.md.j2")
        self._render("whole", False, _no_hard_links())
        self.assertEqual(os.listdir(self.out), ["README.md"])
        self.assertEqual(self._readme(), "whole")

    def test_a_failed_write_without_hard_links_leaves_no_output(self) -> None:
        self._template("README.md.j2")
        failing = patch(f"{MODULE}.open", side_effect=_full_disk("x"), create=True)
        with self.assertRaises(OSError):
            self._render("v", True, _no_hard_links(), failing)
        self.assertEqual(os.listdir(self.out), [])

    def test_a_resume_replaces_an_abandoned_partial_output(self) -> None:
        self._template("README.md.j2")
        partial = os.path.join(self.out, ".README.md.pkgmgr-partial")
        with open(partial, "w", encoding="utf-8") as fh:
            fh.write("half")
        self._render("whole", True)
        self.assertEqual(os.listdir(self.out), ["README.md"])
        self.assertEqual(self._readme(), "whole")


if __name__ == "__main__":
    unittest.main()
