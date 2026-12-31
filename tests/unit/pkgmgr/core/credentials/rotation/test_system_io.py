from __future__ import annotations

import base64
import contextlib
import email.message
import io
import os
import sys
import tempfile
import urllib.request
import urllib.response
from pathlib import Path
from unittest import TestCase, main, mock

from pkgmgr.core.credentials.providers.keyring import KeyringTokenProvider
from pkgmgr.core.credentials.rotation import RotationError, SystemIO
from pkgmgr.core.credentials.types import KeyringOperationError, TokenRequest

REQUEST = TokenRequest(provider_kind="pypi", host="pypi.org")
PROBE_URL = "https://probe.invalid/server"
ELSEWHERE = "https://elsewhere.invalid/"
LOGIN = ("probe", "probe-value")


class _RedirectingHTTPS(urllib.request.BaseHandler):
    """
    Args:
        location: where PROBE_URL redirects to; every other URL answers 200.
    """

    handler_order = 0

    def __init__(self, location: str) -> None:
        self.location = location
        self.requests: list[urllib.request.Request] = []

    def https_open(self, req: urllib.request.Request) -> urllib.response.addinfourl:
        self.requests.append(req)
        headers = email.message.Message()
        headers["Location"] = self.location
        status = 302 if req.full_url == PROBE_URL else 200
        response = urllib.response.addinfourl(
            io.BytesIO(b""), headers, req.full_url, status
        )
        response.msg = "Found"
        return response


class TestSystemIO(TestCase):
    def test_run_feeds_stdin_and_env_and_captures_stdout(self) -> None:
        code = "import os, sys; print(sys.stdin.read() + os.environ['PKGMGR_ROTATE_PROBE'])"
        result = SystemIO().run(
            [sys.executable, "-c", code],
            stdin="in-",
            env={"PKGMGR_ROTATE_PROBE": "env"},
        )
        self.assertEqual((result.returncode, result.stdout.strip()), (0, "in-env"))

    def test_missing_binary_exits_127(self) -> None:
        self.assertEqual(SystemIO().run(["pkgmgr-no-such-binary-xyz"]).returncode, 127)

    def test_a_program_that_may_not_be_started_counts_as_missing(self) -> None:
        with (
            tempfile.TemporaryDirectory() as folder,
            mock.patch.dict(os.environ, PATH=folder),
            mock.patch.object(sys.stdin, "isatty", return_value=True),
            contextlib.redirect_stdout(io.StringIO()) as said,
        ):
            for name in ("tool", "xdg-open"):
                Path(folder, name).mkdir()

            self.assertEqual(SystemIO().run(["tool"]).returncode, 127)
            self.assertEqual(SystemIO().run_interactive(["tool"]), 127)
            SystemIO().open_url(ELSEWHERE)

        self.assertIn("open the URL yourself", said.getvalue())

    def test_interactive_command_needs_a_terminal(self) -> None:
        with (
            mock.patch.object(sys.stdin, "isatty", return_value=False),
            self.assertRaises(RotationError),
        ):
            SystemIO().run_interactive(["true"])

    def test_http_probe_refuses_plain_http(self) -> None:
        with self.assertRaises(RotationError) as caught:
            SystemIO().http_status("http://probe.invalid/server", LOGIN)
        self.assertNotIn("probe.invalid", str(caught.exception))

    @staticmethod
    def _probe(server: _RedirectingHTTPS, *login: str, **options: object) -> int:
        build = urllib.request.build_opener
        with mock.patch.object(
            urllib.request,
            "build_opener",
            side_effect=lambda *handlers: build(*handlers, server),
        ):
            return SystemIO().http_status(PROBE_URL, tuple(login) or None, **options)

    def test_http_probe_sends_login_first_and_does_not_follow_a_redirect(self) -> None:
        server = _RedirectingHTTPS(ELSEWHERE)
        self.assertEqual(self._probe(server, *LOGIN), 302)
        self.assertEqual([req.full_url for req in server.requests], [PROBE_URL])
        scheme, encoded = server.requests[0].get_header("Authorization").split()
        self.assertEqual(
            (scheme, base64.b64decode(encoded).decode()), ("Basic", ":".join(LOGIN))
        )

    def test_http_probe_takes_the_login_along_on_the_same_server(self) -> None:
        server = _RedirectingHTTPS("/moved")
        self.assertEqual(self._probe(server, *LOGIN), 200)
        first, second = (req.get_header("Authorization") for req in server.requests)
        self.assertTrue(first)
        self.assertEqual(second, first)

    def test_http_probe_without_login_sends_no_credentials(self) -> None:
        server = _RedirectingHTTPS(ELSEWHERE)
        self._probe(server)
        self.assertFalse(server.requests[0].has_header("Authorization"))

    def test_http_probe_sends_a_header_to_the_probed_url_only(self) -> None:
        server = _RedirectingHTTPS(ELSEWHERE)
        status = self._probe(server, headers={"X-Api-Key": LOGIN[1]})
        self.assertEqual(status, 302)
        self.assertEqual([req.full_url for req in server.requests], [PROBE_URL])
        self.assertIn(LOGIN[1], dict(server.requests[0].header_items()).values())

    def test_http_probe_reports_an_unsendable_header_as_no_answer(self) -> None:
        for value in ("abbreviated\u2026key", "two\nlines"):
            with self.subTest(value=value):
                headers = {"Authorization": f"Bearer {value}"}
                self.assertEqual(SystemIO().http_status(PROBE_URL, headers=headers), 0)


class TestKeyringDelete(TestCase):
    def _provider_with(self, backend: mock.Mock) -> KeyringTokenProvider:
        patcher = mock.patch(
            "pkgmgr.core.credentials.providers.keyring._import_keyring",
            return_value=backend,
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        return KeyringTokenProvider()

    def test_deletes_an_existing_entry_and_ignores_a_missing_one(self) -> None:
        backend = mock.Mock()
        backend.get_password.side_effect = ["value", None]
        provider = self._provider_with(backend)
        provider.delete(REQUEST)
        provider.delete(REQUEST)
        backend.delete_password.assert_called_once_with("pkgmgr:pypi", "pypi.org|-")

    def test_backend_failure_is_a_keyring_operation_error(self) -> None:
        backend = mock.Mock()
        backend.get_password.return_value = "value"
        backend.delete_password.side_effect = RuntimeError("locked")
        with self.assertRaises(KeyringOperationError):
            self._provider_with(backend).delete(REQUEST)


if __name__ == "__main__":
    main()
