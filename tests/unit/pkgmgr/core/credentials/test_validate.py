from __future__ import annotations

import email.message
import io
import unittest
import urllib.request
import urllib.response
from unittest.mock import patch

from pkgmgr.core.credentials.validate import validate_token


class TestValidateToken(unittest.TestCase):
    def test_a_redirect_gets_no_token_and_proves_nothing(self) -> None:
        asked: list[str] = []

        def redirect(
            _handler: object, request: urllib.request.Request
        ) -> urllib.response.addinfourl:
            asked.append(request.full_url)
            headers = email.message.Message()
            headers["Location"] = "https://elsewhere.invalid/"
            response = urllib.response.addinfourl(
                io.BytesIO(b""), headers, request.full_url, 302
            )
            response.msg = "Found"
            return response

        with patch("urllib.request.HTTPSHandler.https_open", redirect):
            valid = validate_token("github", "github.com", "not-a-secret")
        self.assertEqual([url for url in asked if "elsewhere" in url], [])
        self.assertIsNone(valid)


if __name__ == "__main__":
    unittest.main()
