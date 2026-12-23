from __future__ import annotations

import unittest
from collections import defaultdict
from unittest.mock import MagicMock, patch

from pkgmgr.core.remote_provisioning import (
    RepoSpec,
    ensure_remote_repo,
    set_repo_visibility,
)
from pkgmgr.core.remote_provisioning.http import HttpClient, HttpError, HttpResponse
from pkgmgr.core.remote_provisioning.providers import GiteaProvider, GitHubProvider
from pkgmgr.core.remote_provisioning.types import NetworkError

TOKEN = "not-a-secret"
OWNER = "my-org"
GET_REPO = f"GET /repos/{OWNER}/proj"
PATCH_REPO = f"PATCH /repos/{OWNER}/proj"
CREATE_IN_ORG = f"POST /orgs/{OWNER}/repos"
CREATE_IN_OWN_ACCOUNT = "POST /user/repos"
GET_USER = "GET /user"
LOGIN_PAGE = HttpResponse(200, "<html>login</html>", None)


def answer(status: int, **fields: object) -> HttpResponse:
    return HttpResponse(status, "{}", fields)


ANOTHER_ACCOUNT = answer(200, login="me")


class FakeForge:
    """
    Args:
        api: the base URL of the API.
        answers: "METHOD /path" below api -> the answer or the status of an
            HttpError; every other request gets a 404.
    """

    def __init__(self, api: str, answers: dict[str, HttpResponse | int]) -> None:
        self.api = api
        self.answers = defaultdict(lambda: 404, answers)
        self.routes: list[str] = []

    def __call__(
        self, method: str, url: str, headers=None, payload=None
    ) -> HttpResponse:
        route = f"{method} {url.removeprefix(self.api)}"
        self.routes.append(route)
        found = self.answers[route]
        if isinstance(found, int):
            raise HttpError(found, f"HTTP {found}")
        return found

    def creates(self) -> list[str]:
        return [route for route in self.routes if route.startswith("POST ")]


class ForgeContract:
    """
    Attributes:
        make: the provider class under test.
        host: a host that provider handles.
        api: the base URL of the API on that host.
    """

    make: type
    host: str
    api: str

    def forge(self, answers: dict[str, HttpResponse | int]) -> FakeForge:
        forge = FakeForge(self.api, answers)
        patcher = patch.object(HttpClient, "request_json", forge)
        patcher.start()
        self.addCleanup(patcher.stop)
        return forge

    def spec(self) -> RepoSpec:
        return RepoSpec(self.host, OWNER, "proj")

    def willing_forge(
        self, user: HttpResponse | int, in_org: HttpResponse | int
    ) -> FakeForge:
        """
        Args:
            user: the answer to GET /user.
            in_org: the answer to a create in the organization.

        Returns:
            A forge that accepts every create in the own account.
        """
        return self.forge(
            {
                GET_USER: user,
                CREATE_IN_ORG: in_org,
                CREATE_IN_OWN_ACCOUNT: answer(201),
            }
        )

    def test_the_own_account_gets_the_only_create_request(self) -> None:
        for login in (OWNER, OWNER.upper()):
            with self.subTest(login=login):
                forge = self.willing_forge(answer(200, login=login), 403)
                result = self.make().create_repo(TOKEN, self.spec())
                self.assertEqual(result.status, "created")
                self.assertEqual(forge.creates(), [CREATE_IN_OWN_ACCOUNT])

    def test_every_other_owner_gets_the_only_create_request(self) -> None:
        users = {
            "another account": ANOTHER_ACCOUNT,
            "rejected": 401,
            "refused": 403,
            "no login": answer(200),
            "login page": LOGIN_PAGE,
        }
        for label, user in users.items():
            with self.subTest(user=label):
                forge = self.willing_forge(user, answer(201))
                result = self.make().create_repo(TOKEN, self.spec())
                self.assertEqual(result.status, "created")
                self.assertEqual(forge.creates(), [CREATE_IN_ORG])

    def test_a_failed_organization_create_is_the_error(self) -> None:
        for status in (0, 401, 403, 404, 500):
            with self.subTest(status=status):
                forge = self.willing_forge(ANOTHER_ACCOUNT, status)
                with self.assertRaises(HttpError) as caught:
                    self.make().create_repo(TOKEN, self.spec())
                self.assertEqual(caught.exception.status, status)
                self.assertEqual(forge.creates(), [CREATE_IN_ORG])

    def test_nothing_is_created_while_the_account_cannot_be_read(self) -> None:
        for status in (0, 404, 500, 503):
            with self.subTest(status=status):
                forge = self.willing_forge(status, answer(201))
                with self.assertRaises(HttpError) as caught:
                    self.make().create_repo(TOKEN, self.spec())
                self.assertEqual(caught.exception.status, status)
                self.assertEqual(forge.creates(), [])

    def test_only_a_201_counts_as_created(self) -> None:
        forge = self.willing_forge(ANOTHER_ACCOUNT, LOGIN_PAGE)
        result = self.make().create_repo(TOKEN, self.spec())
        self.assertEqual(result.status, "failed")
        self.assertEqual(forge.creates(), [CREATE_IN_ORG])

    def test_a_login_page_never_reports_a_repository(self) -> None:
        resolver = MagicMock()
        resolver.get_token.return_value.token = TOKEN
        calls = {
            "public": lambda: set_repo_visibility(
                self.spec(), private=False, token_resolver=resolver
            ),
            "private": lambda: set_repo_visibility(
                self.spec(), private=True, token_resolver=resolver
            ),
            "provision": lambda: ensure_remote_repo(
                self.spec(), token_resolver=resolver
            ),
        }
        for page in (LOGIN_PAGE, answer(200, private=None)):
            self.forge({GET_REPO: page, PATCH_REPO: page})
            for label, call in calls.items():
                with self.subTest(call=label), self.assertRaises(NetworkError):
                    call()

    def test_an_existing_repository_is_found(self) -> None:
        for private in (True, False):
            with self.subTest(private=private):
                self.forge({GET_REPO: answer(200, private=private)})
                provider = self.make()
                self.assertTrue(provider.repo_exists(TOKEN, self.spec()))
                self.assertIs(provider.get_repo_private(TOKEN, self.spec()), private)
        missing = RepoSpec(self.host, "nobody", "proj")
        self.assertFalse(self.make().repo_exists(TOKEN, missing))

    def test_a_change_of_visibility_is_read_back(self) -> None:
        self.forge({GET_REPO: answer(200, private=True), PATCH_REPO: answer(200)})
        self.make().set_repo_private(TOKEN, self.spec(), private=True)
        with self.assertRaises(HttpError):
            self.make().set_repo_private(TOKEN, self.spec(), private=False)


class TestGitHub(ForgeContract, unittest.TestCase):
    make = GitHubProvider
    host = "github.com"
    api = "https://api.github.com"


class TestGitea(ForgeContract, unittest.TestCase):
    make = GiteaProvider
    host = "git.example.org"
    api = "https://git.example.org/api/v1"


if __name__ == "__main__":
    unittest.main()
