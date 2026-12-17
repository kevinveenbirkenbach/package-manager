from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import Mock, patch

from pkgmgr.actions.repository.create.templates import TemplateRenderer


class TestTemplateAutoescape(unittest.TestCase):
    def _render(self, names: list[str]) -> dict[str, str]:
        with tempfile.TemporaryDirectory() as tpl, tempfile.TemporaryDirectory() as out:
            for name in names:
                with open(os.path.join(tpl, name), "w", encoding="utf-8") as fh:
                    fh.write("{{ value }}")
            with patch.object(
                TemplateRenderer, "_resolve_templates_dir", return_value=tpl
            ):
                TemplateRenderer().render(
                    repo_dir=out,
                    context={"value": "<b>"},
                    preview=False,
                    resume=False,
                )
            rendered = {}
            for name in names:
                with open(os.path.join(out, name[:-3]), encoding="utf-8") as fh:
                    rendered[name[:-3]] = fh.read()
            return rendered

    def test_markup_templates_escape_and_others_stay_raw(self) -> None:
        rendered = self._render(
            ["page.html.j2", "page.htm.j2", "feed.xml.j2", "README.md.j2"]
        )
        self.assertEqual(rendered["page.html"], "&lt;b&gt;")
        self.assertEqual(rendered["page.htm"], "&lt;b&gt;")
        self.assertEqual(rendered["feed.xml"], "&lt;b&gt;")
        self.assertEqual(rendered["README.md"], "<b>")

    def test_a_failed_write_leaves_no_partial_output(self) -> None:
        real_open = open

        def full_disk(path, mode, *args, **kwargs):
            handle = real_open(path, mode, *args, **kwargs)
            if mode == "w":
                handle.write = Mock(side_effect=OSError(28, "No space left"))
            return handle

        with tempfile.TemporaryDirectory() as tpl, tempfile.TemporaryDirectory() as out:
            with open(os.path.join(tpl, "README.md.j2"), "w", encoding="utf-8") as fh:
                fh.write("{{ value }}")
            with (
                patch.object(
                    TemplateRenderer, "_resolve_templates_dir", return_value=tpl
                ),
                patch(
                    "pkgmgr.actions.repository.create.templates.open",
                    side_effect=full_disk,
                    create=True,
                ),
                self.assertRaises(OSError),
            ):
                TemplateRenderer().render(
                    repo_dir=out, context={"value": "v"}, preview=False, resume=True
                )

            self.assertEqual(os.listdir(out), [])

    def test_a_filesystem_without_hard_links_still_gets_the_output(self) -> None:
        with tempfile.TemporaryDirectory() as tpl, tempfile.TemporaryDirectory() as out:
            with open(os.path.join(tpl, "README.md.j2"), "w", encoding="utf-8") as fh:
                fh.write("{{ value }}")
            with (
                patch.object(
                    TemplateRenderer, "_resolve_templates_dir", return_value=tpl
                ),
                patch(
                    "pkgmgr.actions.repository.create.templates.os.link",
                    side_effect=OSError(1, "Operation not permitted"),
                ),
            ):
                TemplateRenderer().render(
                    repo_dir=out,
                    context={"value": "whole"},
                    preview=False,
                    resume=False,
                )

            self.assertEqual(os.listdir(out), ["README.md"])
            with open(os.path.join(out, "README.md"), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "whole")

    def test_a_failed_write_without_hard_links_leaves_no_output(self) -> None:
        real_open = open

        def full_disk(path, mode, *args, **kwargs):
            handle = real_open(path, mode, *args, **kwargs)
            if mode == "x":
                handle.write = Mock(side_effect=OSError(28, "No space left"))
            return handle

        with tempfile.TemporaryDirectory() as tpl, tempfile.TemporaryDirectory() as out:
            with open(os.path.join(tpl, "README.md.j2"), "w", encoding="utf-8") as fh:
                fh.write("{{ value }}")
            with (
                patch.object(
                    TemplateRenderer, "_resolve_templates_dir", return_value=tpl
                ),
                patch(
                    "pkgmgr.actions.repository.create.templates.os.link",
                    side_effect=OSError(1, "Operation not permitted"),
                ),
                patch(
                    "pkgmgr.actions.repository.create.templates.open",
                    side_effect=full_disk,
                    create=True,
                ),
                self.assertRaises(OSError),
            ):
                TemplateRenderer().render(
                    repo_dir=out, context={"value": "v"}, preview=False, resume=True
                )

            self.assertEqual(os.listdir(out), [])

    def test_a_resume_replaces_an_abandoned_partial_output(self) -> None:
        with tempfile.TemporaryDirectory() as tpl, tempfile.TemporaryDirectory() as out:
            with open(os.path.join(tpl, "README.md.j2"), "w", encoding="utf-8") as fh:
                fh.write("{{ value }}")
            with open(
                os.path.join(out, ".README.md.pkgmgr-partial"), "w", encoding="utf-8"
            ) as fh:
                fh.write("half")
            with patch.object(
                TemplateRenderer, "_resolve_templates_dir", return_value=tpl
            ):
                TemplateRenderer().render(
                    repo_dir=out, context={"value": "whole"}, preview=False, resume=True
                )

            self.assertEqual(os.listdir(out), ["README.md"])
            with open(os.path.join(out, "README.md"), encoding="utf-8") as fh:
                self.assertEqual(fh.read(), "whole")


if __name__ == "__main__":
    unittest.main()
