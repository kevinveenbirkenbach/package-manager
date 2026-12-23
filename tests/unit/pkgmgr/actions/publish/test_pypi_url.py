import unittest

from pkgmgr.actions.publish.pypi_url import belongs_to, parse_pypi_project_url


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
