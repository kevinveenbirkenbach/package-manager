from __future__ import annotations

import unittest

from pkgmgr.actions.repository.create.model import RepoParts
from pkgmgr.actions.repository.create.parser import (
    _parse_git_url,
    _split_host_port,
    _strip_git_suffix,
    parse_identifier,
)


class TestRepositoryCreateParsing(unittest.TestCase):
    def test_strip_git_suffix(self) -> None:
        self.assertEqual(_strip_git_suffix("repo.git"), "repo")
        self.assertEqual(_strip_git_suffix("repo"), "repo")

    def test_split_host_port(self) -> None:
        self.assertEqual(_split_host_port("example.com"), ("example.com", None))
        self.assertEqual(_split_host_port("example.com:2222"), ("example.com", "2222"))
        self.assertEqual(_split_host_port("example.com:"), ("example.com", None))

    def test_parse_identifier_plain(self) -> None:
        parts = parse_identifier("github.com/owner/repo")
        self.assertIsInstance(parts, RepoParts)
        self.assertEqual(parts.host, "github.com")
        self.assertEqual(parts.port, None)
        self.assertEqual(parts.owner, "owner")
        self.assertEqual(parts.name, "repo")

    def test_parse_identifier_with_port(self) -> None:
        parts = parse_identifier("gitea.example.com:2222/org/repo")
        self.assertEqual(parts.host, "gitea.example.com")
        self.assertEqual(parts.port, "2222")
        self.assertEqual(parts.owner, "org")
        self.assertEqual(parts.name, "repo")

    def test_parse_git_url_scp_style(self) -> None:
        parts = _parse_git_url("git@github.com:owner/repo.git")
        self.assertEqual(parts.host, "github.com")
        self.assertEqual(parts.port, None)
        self.assertEqual(parts.owner, "owner")
        self.assertEqual(parts.name, "repo")

    def test_parse_git_url_https(self) -> None:
        parts = _parse_git_url("https://github.com/owner/repo.git")
        self.assertEqual(parts.host, "github.com")
        self.assertEqual(parts.port, None)
        self.assertEqual(parts.owner, "owner")
        self.assertEqual(parts.name, "repo")

    def test_parse_git_url_ssh_with_port(self) -> None:
        parts = _parse_git_url("ssh://git@gitea.example.com:2222/org/repo.git")
        self.assertEqual(parts.host, "gitea.example.com")
        self.assertEqual(parts.port, "2222")
        self.assertEqual(parts.owner, "org")
        self.assertEqual(parts.name, "repo")

    def test_a_host_name_of_the_ssh_config_is_taken(self) -> None:
        parts = parse_identifier("git@github_work:sam/tool.git")
        self.assertEqual((parts.host, parts.owner), ("github_work", "sam"))

    def test_an_address_that_would_leave_its_folder_is_refused(self) -> None:
        for address in (
            "github.com/../repo",
            "../owner/repo",
            "https://github.com/../repo",
            "git@github.com:../repo.git",
        ):
            with self.subTest(address=address), self.assertRaises(ValueError):
                parse_identifier(address)

    def test_a_part_that_git_would_read_as_an_option_is_refused(self) -> None:
        for address in (
            "-oProxyCommand=x/owner/repo",
            "git@-oProxyCommand=x:owner/repo",
            "github.com/-owner/repo",
            "github.com:22x/owner/repo",
        ):
            with self.subTest(address=address), self.assertRaises(ValueError):
                parse_identifier(address)

    def test_a_refusal_repeats_no_token_and_no_control_character(self) -> None:
        for address in ("https://sam:secret@host", "https://\x1b[2Jhost"):
            with self.subTest(address=address):
                with self.assertRaises(ValueError) as refused:
                    parse_identifier(address)
                self.assertNotIn("secret", str(refused.exception))
                self.assertNotIn("\x1b", str(refused.exception))


if __name__ == "__main__":
    unittest.main()
