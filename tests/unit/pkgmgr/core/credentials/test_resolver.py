from __future__ import annotations

import email.message
import io
import os
import re
import tempfile
import unittest
import urllib.error
import urllib.request
import urllib.response
from collections import defaultdict
from pathlib import Path
from unittest.mock import patch

from pkgmgr.core.credentials.resolver import ResolutionOptions, TokenResolver
from pkgmgr.core.credentials.types import CredentialError, NoCredentialsError

PROVIDERS = "pkgmgr.core.credentials.providers"
GITHUB = "github.com"
GITHUB_SERVICE = "pkgmgr:github"
OWNER = "my-org"
OWNER_ENTRY = f"{GITHUB}|{OWNER}"
SHARED_ENTRY = f"{GITHUB}|-"
TOKEN = "not-a-secret"
TYPED = "typed-not-a-secret"
SILENT = ResolutionOptions(interactive=False, allow_prompt=False)
VALID = b'{"login": "me"}'
VARIABLE = re.compile(r"PKGMGR_[A-Z0-9_]+")


class FakeKeyring:
    def __init__(self) -> None:
        self.entries: dict[tuple[str, str], str] = {}

    def get_password(self, service: str, username: str) -> str | None:
        return self.entries.get((service, username))

    def set_password(self, service: str, username: str, password: str) -> None:
        self.entries[(service, username)] = password


class ResolverCase(unittest.TestCase):
    """
    Attributes:
        bin: the only directory on PATH, empty until a test puts a gh there.
        keyring: the entries python-keyring holds.
        github: token -> what GitHub answers for it: a body sent with a 200,
            the status of an HTTPError or an exception; any other token is
            valid.
        getpass: the hidden prompt, which returns TYPED.
    """

    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.bin = Path(tmp.name)
        self.keyring = FakeKeyring()
        self.github: dict[str, object] = defaultdict(lambda: VALID)
        environ = {"PATH": tmp.name, "HOME": tmp.name}
        self._start(patch.dict(os.environ, environ, clear=True))
        self._start(
            patch(f"{PROVIDERS}.keyring._import_keyring", return_value=self.keyring)
        )
        self._start(patch(f"{PROVIDERS}.prompt.sys.stdin.isatty", return_value=True))
        self._start(
            patch("urllib.request.OpenerDirector.open", side_effect=self._github)
        )
        self.getpass = self._start(
            patch(f"{PROVIDERS}.prompt.getpass", return_value=TYPED)
        )

    def _start(self, patcher):
        self.addCleanup(patcher.stop)
        return patcher.start()

    def _github(
        self, request: urllib.request.Request, *_args, **_kwargs
    ) -> urllib.response.addinfourl:
        token = request.get_header("Authorization").partition(" ")[2]
        answer = self.github[token]
        if isinstance(answer, Exception):
            raise answer
        headers = email.message.Message()
        if isinstance(answer, int):
            raise urllib.error.HTTPError(
                request.full_url, answer, "refused", headers, io.BytesIO(b"{}")
            )
        return urllib.response.addinfourl(
            io.BytesIO(answer), headers, request.full_url, 200
        )

    def store(self, username: str, token: str) -> None:
        self.keyring.entries[(GITHUB_SERVICE, username)] = token

    def resolve(
        self, owner: str | None = None, options: ResolutionOptions | None = None
    ) -> str:
        return TokenResolver().get_token("github", GITHUB, owner, options).token


class TestTokenVariables(ResolverCase):
    def counts(self, name: str, kind: str, host: str, owner: str | None = None) -> bool:
        """
        Returns:
            Whether the variable name, set alone, gives a token for host.
        """
        with patch.dict(os.environ, {name: TOKEN}):
            try:
                found = TokenResolver().get_token(kind, host, owner, SILENT)
            except NoCredentialsError:
                return False
        return found.token == TOKEN

    def variable_named_for(self, host: str) -> str:
        """
        Returns:
            The variable the error names when no token for host is found.
        """
        with self.assertRaises(NoCredentialsError) as caught:
            TokenResolver().get_token("gitea", host, "o", SILENT)
        self.assertRegex(str(caught.exception), VARIABLE)
        return VARIABLE.search(str(caught.exception)).group()

    def test_a_variable_without_a_host_counts_for_the_fixed_host_only(self) -> None:
        cases = (
            ("PKGMGR_TOKEN", "gitea", "attacker.example", False),
            ("PKGMGR_GITEA_TOKEN", "gitea", "attacker.example", False),
            ("PKGMGR_TOKEN_GITEA", "gitea", "attacker.example", False),
            ("PKGMGR_TOKEN", "github", GITHUB, True),
            ("PKGMGR_GITHUB_TOKEN", "github", GITHUB, True),
            ("PKGMGR_TOKEN_GITHUB", "github", "GitHub.com", True),
            ("PKGMGR_GITHUB_TOKEN", "github", "other.github.com", False),
            ("PKGMGR_TOKEN", "pypi", "pypi.org", False),
            ("PKGMGR_PYPI_TOKEN", "pypi", "pypi.org", True),
            ("PKGMGR_PYPI_TOKEN", "pypi", "test.pypi.org", False),
        )
        for name, kind, host, expected in cases:
            with self.subTest(name=name, host=host):
                self.assertEqual(self.counts(name, kind, host, "o"), expected)

    def test_a_dash_and_a_dot_in_a_host_are_told_apart(self) -> None:
        name = "PKGMGR_GITEA_TOKEN_GIT_EXAMPLE_ORG"
        self.assertTrue(self.counts(name, "gitea", "git.example.org"))
        self.assertFalse(self.counts(name, "gitea", "git-example.org"))

    def test_an_owner_is_never_read_as_part_of_another_host(self) -> None:
        name = "PKGMGR_GITEA_TOKEN_GIT_EXAMPLE_ORG"
        self.assertFalse(self.counts(name, "gitea", "git.example", "org"))
        name = "PKGMGR_GITHUB_TOKEN_GITHUB_COM_MY_ORG"
        self.assertTrue(self.counts(name, "github", GITHUB, OWNER))

    def test_the_error_names_a_variable_that_counts_for_that_host_only(self) -> None:
        hosts = (
            "git.example.org",
            "git-example.org",
            "git.example-org",
            "git--example.org",
            "git.example.org:3000",
            "git.example.org-3000",
        )
        for named in hosts:
            name = self.variable_named_for(named)
            for host in hosts:
                with self.subTest(variable=name, host=host):
                    self.assertEqual(self.counts(name, "gitea", host), host == named)

    def test_the_error_names_gh_only_for_github(self) -> None:
        for kind, host, named in (
            ("gitea", "git.example.org", False),
            ("github", GITHUB, True),
        ):
            with self.subTest(kind=kind):
                with self.assertRaises(NoCredentialsError) as caught:
                    TokenResolver().get_token(kind, host, None, SILENT)
                self.assertEqual("gh auth" in str(caught.exception), named)

    def test_a_host_with_adjacent_separators_has_no_variable(self) -> None:
        name = self.variable_named_for("xn--bcher-kva.example")
        self.assertTrue(self.counts(name, "gitea", "xn--bcher-kva.example"))
        self.assertFalse(self.counts(name, "gitea", "xn.-.bcher-kva.example"))
        with self.assertRaises(NoCredentialsError) as caught:
            TokenResolver().get_token("gitea", "xn.-.bcher-kva.example", None, SILENT)
        self.assertNotRegex(str(caught.exception), VARIABLE)


class TestStoredToken(ResolverCase):
    def test_the_shared_entry_stands_in_for_a_rejected_owner_entry(self) -> None:
        self.store(OWNER_ENTRY, "revoked")
        self.store(SHARED_ENTRY, "rotated")
        self.github["revoked"] = 401
        self.assertEqual(self.resolve(owner=OWNER), "rotated")
        self.getpass.assert_not_called()

    def test_the_shared_entry_serves_an_owner_without_an_entry(self) -> None:
        self.store(SHARED_ENTRY, "rotated")
        self.assertEqual(self.resolve(owner=OWNER, options=SILENT), "rotated")

    def test_a_valid_owner_entry_comes_first(self) -> None:
        self.store(OWNER_ENTRY, "fine-grained")
        self.store(SHARED_ENTRY, "rotated")
        self.assertEqual(self.resolve(owner=OWNER), "fine-grained")

    def test_a_typed_token_replaces_a_rejected_one_under_the_owner(self) -> None:
        self.store(OWNER_ENTRY, "revoked")
        self.store(SHARED_ENTRY, "expired")
        self.github.update(revoked=401, expired=401)
        self.assertEqual(self.resolve(owner=OWNER), TYPED)
        self.getpass.assert_called_once()
        self.assertEqual(
            self.keyring.entries,
            {
                (GITHUB_SERVICE, OWNER_ENTRY): TYPED,
                (GITHUB_SERVICE, SHARED_ENTRY): "expired",
            },
        )

    def test_a_closed_input_at_the_prompt_is_no_token(self) -> None:
        self.getpass.side_effect = EOFError
        with self.assertRaises(NoCredentialsError):
            self.resolve()

    def test_an_unknown_answer_keeps_the_stored_token(self) -> None:
        unknown = {
            "no network": urllib.error.URLError("no route to host"),
            "server error": 503,
            "rate limit": 403,
            "odd body": b"<html>login</html>",
        }
        for label, answer in unknown.items():
            with self.subTest(answer=label):
                self.store(SHARED_ENTRY, TOKEN)
                self.github[TOKEN] = answer
                self.getpass.reset_mock()
                self.assertEqual(self.resolve(), TOKEN)
                self.getpass.assert_not_called()
                self.assertEqual(
                    self.keyring.entries, {(GITHUB_SERVICE, SHARED_ENTRY): TOKEN}
                )
                self.assertEqual(self.resolve(options=SILENT), TOKEN)


class TestMalformedToken(ResolverCase):
    HALVES = ("first-half", "second-half")

    def write_gh(self, *lines: str) -> None:
        gh = self.bin / "gh"
        gh.write_text("\n".join(("#!/bin/sh", *lines, "")), encoding="utf-8")
        gh.chmod(0o755)

    def assert_refused(self, source: str) -> None:
        with self.assertRaises(CredentialError) as caught:
            self.resolve()
        message = str(caught.exception)
        self.assertIn(source, message)
        for half in self.HALVES:
            self.assertNotIn(half, message)

    def test_a_variable_with_an_inner_line_break_is_refused_by_name(self) -> None:
        os.environ["PKGMGR_TOKEN"] = "\n".join(self.HALVES)
        self.assert_refused("PKGMGR_TOKEN")

    def test_a_keyring_entry_with_a_control_character_is_refused_by_name(self) -> None:
        self.store(SHARED_ENTRY, "\x1b".join(self.HALVES))
        self.assert_refused(SHARED_ENTRY)

    def test_an_answer_of_gh_with_two_lines_is_refused(self) -> None:
        self.write_gh(*(f"echo {half}" for half in self.HALVES))
        self.assert_refused("gh")

    def test_a_typed_token_with_a_blank_is_never_stored(self) -> None:
        self.getpass.return_value = " ".join(self.HALVES)
        self.assert_refused("prompt")
        self.assertEqual(self.keyring.entries, {})

    def test_a_warning_of_gh_is_no_part_of_its_token(self) -> None:
        self.write_gh("echo 'the config file is old' >&2", f"echo {TOKEN}")
        self.assertEqual(self.resolve(), TOKEN)


if __name__ == "__main__":
    unittest.main()
