from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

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


if __name__ == "__main__":
    unittest.main()
