from __future__ import annotations

import http.client
import io
import unittest
import urllib.error
from typing import NoReturn
from unittest.mock import patch

from pkgmgr.actions.branch import gc_forge
from pkgmgr.core.remote_provisioning.http.client import HttpClient
from pkgmgr.core.remote_provisioning.http.errors import HttpError

OPEN = "urllib.request.OpenerDirector.open"
TRUNCATED = (
    b"HTTP/1.1 200 OK\r\nContent-Length: 4096\r\n"
    b"Content-Type: application/json\r\n\r\n"
    b'[{"number": 1, "merged_at": null'
)


class TruncatedSocket:
    def __init__(self, payload: bytes) -> None:
        self._file = io.BytesIO(payload)

    def makefile(self, *_args, **_kwargs):
        return self._file


def truncated_response(*_args, **_kwargs) -> http.client.HTTPResponse:
    response = http.client.HTTPResponse(TruncatedSocket(TRUNCATED))
    response.begin()
    return response


class TruncatedBody(io.BytesIO):
    def read(self, *_args) -> bytes:
        raise http.client.IncompleteRead(b'{"message": "Bad', 64)


def truncated_error(*_args, **_kwargs) -> NoReturn:
    raise urllib.error.HTTPError(
        "https://example.org/x",
        502,
        "Bad Gateway",
        http.client.HTTPMessage(),
        TruncatedBody(),
    )


class TestTruncatedResponse(unittest.TestCase):
    def test_truncated_error_body_keeps_status_and_partial_body(self) -> None:
        with (
            patch(OPEN, side_effect=truncated_error),
            self.assertRaises(HttpError) as caught,
        ):
            HttpClient(timeout_s=1).request_json("GET", "https://example.org/x")

        self.assertEqual(caught.exception.status, 502)
        self.assertEqual(caught.exception.body, '{"message": "Bad')

    def test_incomplete_read_becomes_http_error(self) -> None:
        with (
            patch(OPEN, side_effect=truncated_response),
            self.assertRaises(HttpError) as caught,
        ):
            HttpClient(timeout_s=1).request_json("GET", "https://example.org/x")

        self.assertEqual(caught.exception.status, 0)
        self.assertIn("IncompleteRead", str(caught.exception))

    def test_read_timeout_becomes_http_error(self) -> None:
        with (
            patch(OPEN, side_effect=TimeoutError()),
            self.assertRaises(HttpError) as caught,
        ):
            HttpClient(timeout_s=1).request_json("GET", "https://example.org/x")

        self.assertEqual(str(caught.exception), "TimeoutError")

    def test_non_http_scheme_is_refused_before_any_request(self) -> None:
        with (
            patch(OPEN) as opened,
            self.assertRaises(HttpError) as caught,
        ):
            HttpClient(timeout_s=1).request_json("GET", "file:///etc/passwd")

        opened.assert_not_called()
        self.assertIn("unsupported URL scheme 'file'", str(caught.exception))

    def test_an_unsendable_token_is_reported_without_its_value(self) -> None:
        for token in ("first\nsecond", "abbreviated\u2026token"):
            with self.subTest(token=token):
                with self.assertRaises(HttpError) as caught:
                    HttpClient(timeout_s=1).request_json(
                        "GET",
                        "https://127.0.0.1:1/",
                        {"Authorization": f"token {token}"},
                    )
                for part in ("first", "second", "\u2026", "\\u2026"):
                    self.assertNotIn(part, str(caught.exception))
                self.assertIn("the token", str(caught.exception))

    def test_forge_facts_degrade_to_unavailable_instead_of_crashing(self) -> None:
        with patch(OPEN, side_effect=truncated_response):
            facts = gc_forge.facts_with_token([("owner", "repo")], "token")

        self.assertIn("GitHub API failed for owner/repo", facts.unavailable)
        self.assertEqual((facts.merged_heads, facts.open_heads), ({}, {}))

    def test_forge_budget_stops_paging(self) -> None:
        with (
            patch.object(gc_forge, "BUDGET_S", -1),
            patch(OPEN) as opened,
        ):
            facts = gc_forge.facts_with_token([("owner", "repo")], "token")

        opened.assert_not_called()
        self.assertIn("budget", facts.unavailable)

    def test_forge_requests_use_the_short_timeout(self) -> None:
        with (
            patch.object(gc_forge, "HttpClient", wraps=HttpClient) as client,
            patch(OPEN, side_effect=truncated_response),
        ):
            gc_forge.facts_with_token([("owner", "repo")], "token")

        client.assert_called_once_with(timeout_s=gc_forge.TIMEOUT_S)
        self.assertLessEqual(gc_forge.TIMEOUT_S, 10)


if __name__ == "__main__":
    unittest.main()
