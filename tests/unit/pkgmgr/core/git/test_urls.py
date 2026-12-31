from __future__ import annotations

import unittest

from pkgmgr.core.git.urls import (
    api_host,
    is_git_remote_url,
    parse_repo_from_git_url,
    redact_urls,
    same_repository,
    url_allowed,
    without_secrets,
)
from tests.support.time_limit import time_limit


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
            ("https://xn--fa-hia.example/alice/repo.git", "xn--fa-hia.example"),
            ("https://fa\u00df.example/alice/repo.git", ""),
            ("https://fa%C3%9F.example/alice/repo.git", ""),
        ):
            with self.subTest(url=url):
                self.assertEqual(api_host(url), host)

    def test_a_message_never_shows_the_password_of_an_address(self) -> None:
        for password in ("secret", "se@cret"):
            with self.subTest(password=password):
                shown = redact_urls(f"push https://me:{password}@host/x.git now")
                self.assertEqual(shown, "push https://***@host/x.git now")

    def test_a_very_long_line_is_read_quickly(self) -> None:
        for line in (
            "?" + "token" * 60_000,
            "?" * 300_000,
            "https://" * 40_000,
            "://" + "?" * 300_000,
            "://a:x" * 50_000,
            "@" + "://a:x" * 50_000,
        ):
            with self.subTest(start=line[:12]), time_limit(5):
                shown = redact_urls(f"{line} https://host/x?a=b&access_token=secret")
                self.assertTrue(shown.endswith("?a=b&access_token=***"))

    def test_an_address_never_looks_like_one_of_another_server(self) -> None:
        for address in (
            "https://evil.example?x@github.com/me/tool.git",
            "https://evil.example#git@github.com/me/tool.git",
            "https://git@evil.example?x@github.com/me/tool.git",
            "https://me:se#cret@github.com/me/tool.git",
            "https://me:se/cret@github.com/me/tool.git",
            "https://evil.example:+443/x@github.com/me/tool.git",
            "https://a:b@evil.example:+443/x@github.com/me/tool.git",
        ):
            with self.subTest(address=address):
                self.assertEqual(
                    redact_urls(f"push {address} now"), "push https://*** now"
                )

    def test_a_password_after_the_user_git_is_hidden(self) -> None:
        self.assertEqual(
            redact_urls("https://git@corp.example:secret@host/x.git"),
            "https://***@host/x.git",
        )

    def test_an_address_that_names_two_servers_is_not_used(self) -> None:
        for address in (
            "ssh://evil.example:+22/x@github.com/me/tool.git",
            "ssh://github.com?key=x.evil.example/me/tool.git",
            "ssh://github.com#x.evil.example/me/tool.git",
            "ssh://github.com%3Fkey=x%40evil.example/me/tool.git",
            "ssh://evil.example%2Fx@github.com/me/tool.git",
            "ssh://%5Bevil.example%5Dx@github.com/me/tool.git",
            "ssh://%2DoProxyCommand=true@github.com/me/tool.git",
            "ssh://git@github.com/me/tool.git?key=x%40%5Bevil.example%5D/y.git",
            "ssh://git@github.com/me/tool%40%5B%65%76%69%6C.example%5D/x.git",
            "ssh://github.com/me/tool@[evil.example]/x.git",
            "git@github.com:me/tool.git?key=x@[evil.example]:x/y.git",
            "git@github.com:me/tool@[evil.example]:x/y.git",
            "ssh://github.com&key=x.evil.example/me/tool.git",
            "https://github.com\u2215x.evil.example/me/tool.git",
            "https://g\u0456thub.com/me/tool.git",
            "https:///me:secret@github.com/me/tool.git",
        ):
            with self.subTest(address=address):
                self.assertFalse(url_allowed(address))
                self.assertFalse(is_git_remote_url(address))

    def test_an_encoded_character_that_moves_no_server_is_allowed(self) -> None:
        for address in (
            "ssh://me%40corp@git.example/me/tool.git",
            "ssh://git@[fe80::1%25eth0]:22/me/tool.git",
            "https://me:se%2Fcret@git.example/me/tool.git",
            "https://xn--fa-hia.example:8443/me/tool.git",
            "git@git.example:me/to@ol.git",
        ):
            with self.subTest(address=address):
                self.assertTrue(url_allowed(address))

    def test_a_long_message_is_cleaned_quickly(self) -> None:
        for part in ("://", "a://", "a", "://a", "?", "'://"):
            with self.subTest(part=part), time_limit(5):
                told = without_secrets(part * 60_000 + " https://me:secret@host/x")
                self.assertNotIn("secret", told)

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

    def test_an_ssh_address_needs_no_user(self) -> None:
        for url, host in (
            ("github-work:alice/repo.git", "github-work"),
            ("github.com:alice/repo", "github.com"),
            ("[::1]:alice/repo.git", "::1"),
        ):
            with self.subTest(url=url):
                self.assertEqual(parse_repo_from_git_url(url), (host, "alice", "repo"))
        folder = "./alice:repo/tool.git"
        self.assertEqual(parse_repo_from_git_url(folder)[0], ".")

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
