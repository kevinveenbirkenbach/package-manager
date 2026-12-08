from __future__ import annotations

import base64
import email.message
import io
import sys
import unittest
import urllib.request
import urllib.response
from unittest import mock

from pkgmgr.core.credentials.providers.keyring import KeyringTokenProvider
from pkgmgr.core.credentials.rotation import RotationError, SystemIO
from pkgmgr.core.credentials.types import KeyringOperationError, TokenRequest

REQUEST = TokenRequest(provider_kind="pypi", host="pypi.org")
PROBE_URL = "https://probe.invalid/server"
LOGIN = ("probe", "probe-value")


class _RedirectingHTTPS(urllib.request.BaseHandler):
    handler_order = 0

    def __init__(self) -> None:
        self.requests: list[urllib.request.Request] = []

    def https_open(self, req: urllib.request.Request) -> urllib.response.addinfourl:
        self.requests.append(req)
        headers = email.message.Message()
        headers["Location"] = "https://elsewhere.invalid/"
        response = urllib.response.addinfourl(
            io.BytesIO(b""), headers, req.full_url, 302
        )
        response.msg = "Found"
        return response


class TestSystemIO(unittest.TestCase):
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
    def _probe(server: _RedirectingHTTPS, *login: str) -> int:
        build = urllib.request.build_opener
        with mock.patch.object(
            urllib.request,
            "build_opener",
            side_effect=lambda *handlers: build(*handlers, server),
        ):
            return SystemIO().http_status(PROBE_URL, tuple(login) or None)

    def test_http_probe_sends_login_first_and_does_not_follow_a_redirect(self) -> None:
        server = _RedirectingHTTPS()
        self.assertEqual(self._probe(server, *LOGIN), 302)
        self.assertEqual([req.full_url for req in server.requests], [PROBE_URL])
        scheme, encoded = server.requests[0].unredirected_hdrs["Authorization"].split()
        self.assertEqual(
            (scheme, base64.b64decode(encoded).decode()), ("Basic", ":".join(LOGIN))
        )

    def test_http_probe_without_login_sends_no_credentials(self) -> None:
        server = _RedirectingHTTPS()
        self._probe(server)
        self.assertFalse(server.requests[0].has_header("Authorization"))


class TestKeyringDelete(unittest.TestCase):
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
    unittest.main()
