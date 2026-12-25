from __future__ import annotations

import unittest

from pkgmgr.core.git.urls import (
    api_host,
    is_git_remote_url,
    parse_repo_from_git_url,
    redact_urls,
    same_repository,
)


class TestUrls(unittest.TestCase):
    def test_only_a_web_port_belongs_to_the_host_of_the_api(self) -> None:
        for url, host in (
            ("https://GIT.example:3000/alice/repo.git", "git.example:3000"),
            ("http://git.example:3000/alice/repo.git", "git.example:3000"),
            ("https://git.example:443/alice/repo.git", "git.example"),
            ("http://git.example:80/alice/repo.git", "git.example"),
            ("https://git.example/alice/repo.git", "git.example"),
            ("ssh://git@git.example:2201/alice/repo.git", "git.example"),
            ("git@GIT.example:alice/repo.git", "git.example"),
            ("https://[::1]:3000/alice/repo.git", "[::1]:3000"),
            ("git@[::1]:alice/repo.git", "[::1]"),
            ("https://git.example:99999/alice/repo.git", ""),
        ):
            with self.subTest(url=url):
                self.assertEqual(api_host(url), host)

    def test_a_message_never_shows_the_password_of_an_address(self) -> None:
        for password in ("secret", "se@cret"):
            with self.subTest(password=password):
                shown = redact_urls(f"push https://me:{password}@host/x.git now")
                self.assertEqual(shown, "push https://***@host/x.git now")

    def test_an_address_never_looks_like_one_of_another_server(self) -> None:
        for address in (
            "https://evil.example?x@github.com/me/tool.git",
            "https://evil.example#git@github.com/me/tool.git",
            "https://git@evil.example?x@github.com/me/tool.git",
            "https://me:se#cret@github.com/me/tool.git",
        ):
            with self.subTest(address=address):
                self.assertEqual(
                    redact_urls(f"push {address} now"), "push https://*** now"
                )

    def test_two_addresses_of_one_repository_are_recognised(self) -> None:
        url = "https://git.example/group/team/repo.git"
        for other, same in (
            ("git@GIT.example:group/team/repo.git", True),
            ("ssh://git@git.example:2201/group/team/repo", True),
            ("git@git.example:group/team/other.git", False),
            ("git@mirror.example:group/team/repo.git", False),
        ):
            with self.subTest(other=other):
                self.assertEqual(same_repository(url, other), same)

    def test_parse_repo_from_git_url_ssh_url(self) -> None:
        host, owner, name = parse_repo_from_git_url(
            "ssh://git@code.example.org:2201/alice/repo.git"
        )
        self.assertEqual(host, "code.example.org")
        self.assertEqual(owner, "alice")
        self.assertEqual(name, "repo")

    def test_parse_repo_from_git_url_https_url(self) -> None:
        host, owner, name = parse_repo_from_git_url("https://github.com/alice/repo.git")
        self.assertEqual(host, "github.com")
        self.assertEqual(owner, "alice")
        self.assertEqual(name, "repo")

    def test_parse_repo_from_git_url_scp_like(self) -> None:
        host, owner, name = parse_repo_from_git_url("git@github.com:alice/repo.git")
        self.assertEqual(host, "github.com")
        self.assertEqual(owner, "alice")
        self.assertEqual(name, "repo")

    def test_parse_repo_from_git_url_best_effort_host_owner_repo(self) -> None:
        host, owner, name = parse_repo_from_git_url("git.veen.world/alice/repo.git")
        self.assertEqual(host, "git.veen.world")
        self.assertEqual(owner, "alice")
        self.assertEqual(name, "repo")

    def test_parse_repo_from_git_url_missing_owner_repo_returns_none(self) -> None:
        host, owner, name = parse_repo_from_git_url("https://github.com/")
        self.assertEqual(host, "github.com")
        self.assertIsNone(owner)
        self.assertIsNone(name)

    def test_only_an_address_that_leads_to_a_server_is_a_git_remote(self) -> None:
        for url, wanted in (
            ("git@github.com:alice/repo.git", True),
            ("git@[::1]:alice/repo.git", True),
            ("ssh://git@github.com:22/alice/repo.git", True),
            ("https://github.com/alice/repo.git", True),
            ("http://localhost:3000/alice/repo.git", True),
            ("git@github.com/alice/repo.git", False),
            ("git@folder/alice:repo.git", False),
            ("ext::sh -c true.git", False),
            ("file:///srv/alice/repo.git", False),
            ("/srv/alice/repo.git", False),
            ("ssh://-oProxyCommand=true/alice/repo.git", False),
            ("https://pypi.org/project/repo", False),
        ):
            with self.subTest(url=url):
                self.assertIs(is_git_remote_url(url), wanted)

    def test_a_broken_url_names_no_repository(self) -> None:
        self.assertEqual(
            parse_repo_from_git_url("https://[half/alice/repo.git"), ("", None, None)
        )


if __name__ == "__main__":
    unittest.main()
