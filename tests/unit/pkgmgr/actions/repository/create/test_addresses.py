from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pkgmgr.actions.repository.create import create_repo
from pkgmgr.actions.repository.create.config_writer import ConfigRepoWriter
from pkgmgr.actions.repository.create.parser import parse_identifier
from pkgmgr.core.git.urls import shown


class AddressReadingTests(unittest.TestCase):
    def test_only_an_https_address_asks_for_https(self) -> None:
        for address, https in (
            ("https://github.com/alice/mytool", True),
            ("HTTPS://github.com/alice/mytool/", True),
            ("https://git@github.com/alice/mytool", True),
            ("ssh://git@github.com/alice/mytool", False),
            ("git@github.com:alice/mytool", False),
            ("github.com/alice/mytool", False),
        ):
            with self.subTest(address=address):
                self.assertIs(parse_identifier(address).https, https)

    def test_the_server_is_read_in_small_letters(self) -> None:
        for address in (
            "https://GitHub.com/alice/mytool",
            "git@GitHub.com:alice/mytool",
            "GitHub.com/alice/mytool",
        ):
            with self.subTest(address=address):
                self.assertEqual(parse_identifier(address).host, "github.com")

    def test_one_repository_has_one_name(self) -> None:
        for address in (
            "https://github.com./alice/mytool",
            "git@github.com.:alice/mytool",
            "github.com./alice/mytool",
        ):
            with self.subTest(address=address), self.assertRaises(ValueError):
                parse_identifier(address)
        for end in (".git", ".GIT"):
            with self.subTest(end=end):
                parts = parse_identifier(f"https://github.com/alice/mytool{end}")
                self.assertEqual(parts.name, "mytool")

    def test_create_finds_the_entry_in_another_spelling(self) -> None:
        entry = {"provider": "github.com", "account": "Alice", "repository": "mytool"}
        writer = ConfigRepoWriter(
            config_merged={"repositories": [entry]}, user_config_path="", bin_dir=""
        )

        found = writer.ensure_repo_entry(
            host="github.com",
            port=None,
            owner="alice",
            name="mytool",
            homepage="",
            preview=False,
        )

        self.assertIs(found, entry)

    def test_a_port_is_a_number_a_port_can_have(self) -> None:
        for port in ("0", "65536", "99999", "22x"):
            for address in (
                f"github.com:{port}/alice/mytool",
                f"ssh://git@github.com:{port}/alice/mytool",
            ):
                with self.subTest(address=address), self.assertRaises(ValueError):
                    parse_identifier(address)
        parts = parse_identifier("ssh://git@github.com:65535/alice/mytool")
        self.assertEqual(parts.port, "65535")

    def test_no_part_lays_a_git_directory_into_another_folder(self) -> None:
        for address in (
            "https://github.com/alice/.git",
            "https://github.com/alice/.git.git",
            "https://github.com/.git/mytool",
            "github.com/alice/.GIT",
        ):
            with self.subTest(address=address), self.assertRaises(ValueError):
                parse_identifier(address)

    def test_a_letter_that_only_looks_like_a_plain_one_is_refused(self) -> None:
        for letter in ("\u0130", "\u0131", "\u017f", "\u212a", "\u0430"):
            for path in (f"{letter}lice/mytool", f"alice/{letter}ool"):
                with self.subTest(path=path), self.assertRaises(ValueError):
                    parse_identifier(f"https://github.com/{path}")

    def test_a_message_gets_neither_a_password_nor_what_follows(self) -> None:
        for typed, told in (
            ("https://alice:secret@github.com/alice/a", "github.com/alice/a"),
            ("https://secret?x@github.com/alice/a", "github.com/alice/a"),
            ("https://github.com/alice/a?key=secret", "https://github.com/alice/a"),
            ("https://github.com/alice/a;secret", "https://github.com/alice/a"),
            ("mytool\x1b[2J", "mytool\\x1b[2J"),
        ):
            with self.subTest(typed=typed):
                self.assertEqual(shown(typed), told)

    def test_a_new_project_still_gets_a_name_in_small_letters(self) -> None:
        with tempfile.TemporaryDirectory() as root:
            config = {"directories": {"repositories": root}, "repositories": []}
            for name in ("MyTool", "my.tool"):
                with self.subTest(name=name), self.assertRaises(ValueError):
                    create_repo(
                        f"github.com/alice/{name}", config, f"{root}/config", root
                    )
            self.assertEqual(list(Path(root).iterdir()), [])


if __name__ == "__main__":
    unittest.main()
