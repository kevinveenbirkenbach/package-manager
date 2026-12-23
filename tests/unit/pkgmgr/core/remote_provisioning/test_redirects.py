from __future__ import annotations

import email.message
import io
import json
import unittest
import urllib.parse
import urllib.request
import urllib.response
from unittest.mock import patch

from pkgmgr.core.remote_provisioning import RepoSpec
from pkgmgr.core.remote_provisioning.http import HttpClient, HttpError, HttpResponse
from pkgmgr.core.remote_provisioning.providers import GiteaProvider

TOKEN = "not-a-secret"
API = "https://git.example.org/api/v1"
OLD = f"{API}/repos/o/old"
NEW = f"{API}/repos/o/new"


class FakeWeb:
    """
    Args:
        moved: URL -> the Location of its 301, repeated in the JSON body;
            every other URL answers 200 with its own address there.
    """

    def __init__(self, moved: dict[str, str]) -> None:
        self.moved = moved
        self.requests: list[urllib.request.Request] = []

    def answer(self, request: urllib.request.Request) -> urllib.response.addinfourl:
        self.requests.append(request)
        url = request.full_url
        headers = email.message.Message()
        status, address = 200, url
        if url in self.moved:
            status, address = 301, self.moved[url]
            headers["Location"] = address
        body = json.dumps({"url": address}).encode("utf-8")
        response = urllib.response.addinfourl(io.BytesIO(body), headers, url, status)
        response.msg = "Moved Permanently"
        return response

    def routes(self) -> list[str]:
        return [f"{sent.get_method()} {sent.full_url}" for sent in self.requests]


class TestRedirects(unittest.TestCase):
    def web(self, moved: dict[str, str]) -> FakeWeb:
        web = FakeWeb(moved)
        for name in ("HTTPHandler.http_open", "HTTPSHandler.https_open"):
            patcher = patch(
                f"urllib.request.{name}", lambda _handler, sent: web.answer(sent)
            )
            patcher.start()
            self.addCleanup(patcher.stop)
        return web

    @staticmethod
    def send(method: str, url: str) -> HttpResponse:
        headers = {"Authorization": f"token {TOKEN}"}
        return HttpClient(timeout_s=1).request_json(method, url, headers)

    def test_a_get_follows_on_the_same_server_with_the_token(self) -> None:
        same_server = (
            (OLD, "new"),
            (OLD, "/api/v1/repos/o/new"),
            (OLD, NEW),
            (OLD, "https://GIT.example.org:443/api/v1/repos/o/new"),
            ("http://localhost:80/old", "http://localhost/new"),
        )
        for url, target in same_server:
            with self.subTest(url=url, target=target):
                web = self.web({url: target})
                address = urllib.parse.urljoin(url, target)
                self.assertEqual(self.send("GET", url).json, {"url": address})
                tokens = [sent.get_header("Authorization") for sent in web.requests]
                self.assertEqual(tokens, [f"token {TOKEN}"] * 2)

    def test_a_get_never_leaves_its_server(self) -> None:
        elsewhere = (
            f"https://git.example.net/login?token={TOKEN}",
            "//git.example.net/api/v1/repos/o/new",
            "https://git.example.org.example.net/api/v1/repos/o/new",
            "https://git.example.org:8443/api/v1/repos/o/new",
            "http://git.example.org/api/v1/repos/o/new",
            "http://git.example.org:443/api/v1/repos/o/new",
        )
        for target in elsewhere:
            for moved in ({OLD: target}, {OLD: NEW, NEW: target}):
                with self.subTest(target=target, hops=len(moved)):
                    web = self.web(moved)
                    with self.assertRaises(HttpError) as caught:
                        self.send("GET", OLD)
                    self.assertEqual(web.routes(), [f"GET {url}" for url in moved])
                    error = caught.exception
                    address = urllib.parse.urljoin(OLD, target).partition("?")[0]
                    self.assertIn(address, str(error))
                    self.assertNotIn(TOKEN, f"{error} {error.body}")

    def test_a_write_follows_no_redirect(self) -> None:
        for method in ("POST", "PUT", "PATCH", "DELETE"):
            with self.subTest(method=method):
                web = self.web({OLD: NEW})
                with self.assertRaises(HttpError) as caught:
                    self.send(method, OLD)
                self.assertEqual(web.routes(), [f"{method} {OLD}"])
                self.assertIn(NEW, str(caught.exception))

    def test_a_moved_create_is_an_error_and_creates_nothing(self) -> None:
        create = f"{API}/orgs/o/repos"
        web = self.web({create: f"{API}/orgs/moved/repos"})
        spec = RepoSpec("git.example.org", "o", "proj")
        with self.assertRaises(HttpError) as caught:
            GiteaProvider().create_repo(TOKEN, spec)
        self.assertEqual(caught.exception.status, 301)
        self.assertEqual(web.routes(), [f"GET {API}/user", f"POST {create}"])

    def test_a_get_gives_up_after_five_redirects(self) -> None:
        chain = [f"{API}/{hop}" for hop in range(7)]
        web = self.web({chain[hop]: chain[hop + 1] for hop in range(6)})
        self.assertEqual(self.send("GET", chain[1]).json, {"url": chain[6]})
        web.requests.clear()
        with self.assertRaises(HttpError):
            self.send("GET", chain[0])
        self.assertEqual(web.routes(), [f"GET {url}" for url in chain[:6]])

    def test_a_loop_of_redirects_ends(self) -> None:
        web = self.web({OLD: NEW, NEW: OLD})
        with self.assertRaises(HttpError):
            self.send("GET", OLD)
        self.assertLessEqual(len(web.requests), 6)


if __name__ == "__main__":
    unittest.main()
