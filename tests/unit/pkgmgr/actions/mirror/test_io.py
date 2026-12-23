from __future__ import annotations

import os
import tempfile
import unittest

from pkgmgr.actions.mirror.io import (
    MirrorsFileError,
    load_config_mirrors,
    read_mirrors_file,
    write_mirrors_file,
)


class TestMirrorIO(unittest.TestCase):
    """
    Unit tests for pkgmgr.actions.mirror.io helpers.
    """

    def test_load_config_mirrors_from_dict_filters_empty(self) -> None:
        repo = {
            "mirrors": {
                "origin": "ssh://git@example.com/account/repo.git",
                "backup": "",
                "invalid": None,
            }
        }

        mirrors = load_config_mirrors(repo)
        self.assertEqual(mirrors, {"origin": "ssh://git@example.com/account/repo.git"})

    def test_load_config_mirrors_from_list_filters_invalid_entries(self) -> None:
        repo = {
            "mirrors": [
                {"name": "origin", "url": "ssh://git@example.com/account/repo.git"},
                {"name": "backup", "url": ""},
                {"name": "", "url": "ssh://git@example.com/empty-name.git"},
                {"url": "ssh://git@example.com/missing-name.git"},
            ]
        }

        mirrors = load_config_mirrors(repo)
        self.assertEqual(mirrors, {"origin": "ssh://git@example.com/account/repo.git"})

    def test_load_config_mirrors_empty_when_missing(self) -> None:
        self.assertEqual(load_config_mirrors({}), {})

    def test_read_mirrors_file_parses_named_entries(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            p = os.path.join(tmpdir, "MIRRORS")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write("origin ssh://git@example.com/account/repo.git\n")

            mirrors = read_mirrors_file(tmpdir)

        self.assertEqual(mirrors, {"origin": "ssh://git@example.com/account/repo.git"})

    def test_read_mirrors_file_url_only_uses_netloc_basename_and_suffix(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            p = os.path.join(tmpdir, "MIRRORS")
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(
                    "https://github.com/alice/repo1\nhttps://github.com/alice/repo2\nssh://git@git.veen.world:2201/alice/repo3.git"
                    + "\n"
                )

            mirrors = read_mirrors_file(tmpdir)

        self.assertIn("github.com", mirrors)
        self.assertIn("github.com2", mirrors)
        self.assertEqual(mirrors["github.com"], "https://github.com/alice/repo1")
        self.assertEqual(mirrors["github.com2"], "https://github.com/alice/repo2")

        self.assertIn("git@git.veen.world", mirrors)
        self.assertEqual(
            mirrors["git@git.veen.world"],
            "ssh://git@git.veen.world:2201/alice/repo3.git",
        )

    def _read(self, text: str) -> dict[str, str]:
        with tempfile.TemporaryDirectory() as tmpdir:
            with open(os.path.join(tmpdir, "MIRRORS"), "w", encoding="utf-8") as fh:
                fh.write(text)
            return read_mirrors_file(tmpdir)

    def test_a_generated_name_leaves_a_given_one_alone(self) -> None:
        first, second, third = (f"https://forge.example/me/{n}.git" for n in "abc")

        mirrors = self._read(f"{first}\nforge.example {second}\n{third}\n")

        self.assertEqual(
            list(mirrors.items()),
            [
                ("forge.example2", first),
                ("forge.example", second),
                ("forge.example3", third),
            ],
        )

    def test_a_name_used_twice_is_refused_with_both_lines(self) -> None:
        text = (
            "# where it lives\n"
            "backup https://one.example/me/a.git\n"
            "\n"
            "backup https://two.example/me/a.git\n"
        )

        with self.assertRaisesRegex(MirrorsFileError, r"lines 2 and 4 .*backup"):
            self._read(text)

    def test_read_mirrors_file_missing_returns_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            self.assertEqual(read_mirrors_file(tmpdir), {})

    def test_write_mirrors_file_keeps_the_order_of_named_mirrors(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            mirrors = {
                "b": "ssh://b.example/repo.git",
                "a": "ssh://a.example/repo.git",
            }
            write_mirrors_file(tmpdir, mirrors, preview=False)

            p = os.path.join(tmpdir, "MIRRORS")
            self.assertTrue(os.path.exists(p))

            with open(p, encoding="utf-8") as fh:
                content = fh.read()

        self.assertEqual(
            content, "b ssh://b.example/repo.git\na ssh://a.example/repo.git\n"
        )

    def test_write_mirrors_file_preview_does_not_create_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            mirrors = {"a": "ssh://a.example/repo.git"}
            write_mirrors_file(tmpdir, mirrors, preview=True)

            p = os.path.join(tmpdir, "MIRRORS")
            self.assertFalse(os.path.exists(p))


if __name__ == "__main__":
    unittest.main()
