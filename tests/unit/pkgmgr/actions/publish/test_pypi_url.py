import unittest

from pkgmgr.actions.publish.pypi_url import (
    belongs_to,
    has_version,
    parse_pypi_project_url,
)


class TestParsePyPIUrl(unittest.TestCase):
    def test_valid_pypi_url(self):
        t = parse_pypi_project_url("https://pypi.org/project/example/")
        self.assertIsNotNone(t)
        self.assertEqual(t.project, "example")

    def test_invalid_url(self):
        for url in ("https://example.com/foo", "https://["):
            with self.subTest(url=url):
                self.assertIsNone(parse_pypi_project_url(url))


class TestBelongsTo(unittest.TestCase):
    def test_names_are_compared_the_way_pypi_compares_them(self):
        for artifact, project, expected in (
            ("my_tool-1.0-py3-none-any.whl", "My.Tool", True),
            ("my-tool-1.0.tar.gz", "my_tool", True),
            ("my_tool_extra-1.0-py3-none-any.whl", "my-tool", False),
            ("tool-1.0.tar.gz", "my-tool", False),
        ):
            with self.subTest(artifact=artifact):
                self.assertEqual(belongs_to(artifact, project), expected)


class TestHasVersion(unittest.TestCase):
    def test_versions_are_compared_as_numbers(self):
        for artifact, tag, expected in (
            ("my_tool-1.2.0-py3-none-any.whl", "v1.2.0", True),
            ("my-tool-1.2.tar.gz", "v1.2.0", True),
            ("tool-2026.1.5.zip", "v2026.01.05", True),
            ("tool-1.2.1.tar.gz", "v1.2.0", False),
            ("tool-1.2.0.dev3.tar.gz", "v1.2.0", False),
            ("tool-1.2.0+local-py3-none-any.whl", "v1.2.0", False),
        ):
            with self.subTest(artifact=artifact):
                self.assertEqual(has_version(artifact, tag), expected)
