from __future__ import annotations

import unittest
from collections import Counter

from pkgmgr.core.credentials.github_readonly.direct_probe import Answer, request
from pkgmgr.core.credentials.github_readonly.write_probes import (
    ACCEPTED,
    WRITE_PROBES,
    permission_denied,
    probes,
)
from tests.unit.pkgmgr.core.credentials.github_readonly.cases import SetupProofCase
from tests.unit.pkgmgr.core.credentials.github_readonly.github_readonly_fixture import (
    AGENT,
    OWNER,
    PAT_DENIED,
    REPO,
    USER_REPOS,
    administered,
    probe_route,
    probe_routes,
    sha256,
    write_routes,
)

FIRST, SECOND, THIRD = WRITE_PROBES[:3]
READ_REPO = f"GET /repos/{REPO}"
NO_PROOF = f"no private repository of {OWNER} that you administer"
ARCHIVED = {"message": "Repository was archived so is read-only."}
RATE_LIMITED = {"message": "API rate limit exceeded for user ID 1."}
OTHER = "other_permission"


def refusal(probe, status: int) -> str:
    return f"{probe.name} ({probe.method}: HTTP {status}"


def pat_denied(header: str) -> Answer:
    return Answer(403, {ACCEPTED: header}, {"message": PAT_DENIED})


class TestFineGrainedProof(SetupProofCase):
    def writes(self) -> list[dict]:
        return [r for r in self.http_requests() if r["method"] != "GET"]

    def repo_body(self, **changes: object) -> None:
        answer = administered(REPO)
        answer["body"].update(changes)
        self.state["https"][READ_REPO] = answer

    def test_every_write_probe_is_sent_once_with_an_invalid_body(self):
        done = self.setup_agent()
        self.assertEqual(done.returncode, 0, done.stdout)
        sent = Counter(
            f"{r['method']} {r['url'].split('.com', 1)[1]}" for r in self.writes()
        )
        self.assertEqual(sent, Counter(write_routes(REPO)))
        self.assertEqual(set(sent.values()), {1})
        self.assertEqual({r["body"] for r in self.writes()}, {"{}"})
        self.assertEqual(
            {r["authorization_sha256"] for r in self.http_requests()},
            {sha256(f"token {AGENT}")},
        )
        self.assertIn(USER_REPOS, self.http_routes())

    def test_every_probe_not_denied_is_refused_by_name(self):
        for probe in probes(organization=False):
            self.state["https"][probe_route(probe, REPO)] = {"status": 422}
        done = self.setup_agent()
        self.assertEqual(done.returncode, 1, done.stdout)
        for probe in probes(organization=False):
            with self.subTest(permission=probe.name):
                self.assertIn(refusal(probe, 422), done.stdout)
        self.assertFalse(self.store.exists())

    def test_a_403_that_is_no_permission_denial_proves_nothing(self):
        cases = (
            ("archived", {"status": 403, "body": ARCHIVED}),
            ("rate limit", {"status": 403, "body": RATE_LIMITED}),
            ("no body", {"status": 403}),
            (
                "other permission",
                {
                    "status": 403,
                    "headers": {"X-Accepted-GitHub-Permissions": f"{OTHER}=read"},
                    "body": {"message": PAT_DENIED},
                },
            ),
        )
        for label, answer in cases:
            with self.subTest(case=label):
                self.state["https"] = self.healthy_https()
                self.state["https"][probe_route(FIRST, REPO)] = answer
                self.refused(refusal(FIRST, 403))

    def test_a_listed_repo_where_a_write_proves_nothing_is_skipped(self):
        cases = (
            ("public", {"private": False}),
            ("visibility unknown", {"private": None}),
            ("archived", {"archived": True}),
            ("disabled", {"disabled": True}),
            ("read role", {"permissions": {"admin": False, "push": False}}),
            ("push role", {"permissions": {"admin": False, "push": True}}),
            ("no facts", {"archived": None, "permissions": None}),
        )
        for label, changes in cases:
            with self.subTest(case=label):
                self.state["https"] = self.healthy_https()
                self.repo_body(**changes)
                self.requests.unlink(missing_ok=True)
                self.refused(NO_PROOF)
                self.assertEqual(self.writes(), [])

    def test_the_first_listed_repo_that_proves_something_is_probed(self):
        archived, public, viewer, active = (f"{OWNER}/{name}" for name in "abcd")
        https = self.state["https"]
        https[USER_REPOS]["body"] = [
            {"full_name": archived, "archived": True},
            {"full_name": public, "private": False},
            {"full_name": viewer},
            {"full_name": active},
        ]
        https.update(probe_routes(active))
        https[f"GET /repos/{viewer}"] = administered(viewer)
        https[f"GET /repos/{viewer}"]["body"]["permissions"] = {"push": True}
        done = self.setup_agent()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertNotIn(f"GET /repos/{archived}", self.http_routes())
        self.assertNotIn(f"GET /repos/{public}", self.http_routes())
        repo_writes = [r["url"] for r in self.writes() if "/repos/" in r["url"]]
        self.assertEqual(
            {url.split("/repos/", 1)[1].split("/")[1] for url in repo_writes}, {"d"}
        )

    def test_a_given_repo_where_a_write_proves_nothing_is_refused_not_replaced(self):
        self.store_token(AGENT, OWNER)
        cases = (
            ("archived", {"archived": True}, "archived"),
            ("public", {"private": False}, "public"),
        )
        for label, changes, reason in cases:
            with self.subTest(case=label):
                self.requests.unlink(missing_ok=True)
                self.state["https"] = self.healthy_https()
                self.repo_body(**changes)
                done = self.run_cli("check", "--repos", REPO)
                self.assertEqual(done.returncode, 1, done.stdout)
                [line] = [line for line in self.fails(done) if "proves nothing" in line]
                self.assertIn(f"the given probe repository {REPO} proves nothing", line)
                self.assertIn(reason, line)
                self.assertNotIn(USER_REPOS, self.http_routes())
                self.assertEqual(self.writes(), [])

    def test_a_given_repo_that_was_renamed_is_refused_with_its_new_name(self):
        self.store_token(AGENT, OWNER)
        location = {"Location": "https://api.github.com/repositories/7"}
        self.state["https"][READ_REPO] = {"status": 301, "headers": location}
        self.state["https"]["GET /repositories/7"] = administered(f"{OWNER}/renamed")
        done = self.run_cli("check", "--repos", REPO)
        self.assertEqual(done.returncode, 1, done.stdout)
        [line] = [line for line in self.fails(done) if "proves nothing" in line]
        self.assertIn(f"{OWNER}/renamed", line)
        self.assertEqual(self.writes(), [])

    def test_a_not_found_is_no_proof_and_is_refused(self):
        self.state["https"][probe_route(SECOND, REPO)] = {"status": 404}
        self.refused(refusal(SECOND, 404))

    def test_a_success_is_refused_with_the_permission_name(self):
        self.state["https"][probe_route(SECOND, REPO)] = {"status": 200}
        self.state["https"][probe_route(THIRD, REPO)] = {"status": 201}
        done = self.setup_agent()
        self.assertEqual(done.returncode, 1, done.stdout)
        self.assertIn(refusal(SECOND, 200), done.stdout)
        self.assertIn(refusal(THIRD, 201), done.stdout)
        self.assertNotIn(f"{FIRST.name} (", done.stdout)

    def test_an_unreadable_probe_repo_is_refused_before_any_write_probe(self):
        self.state["https"][READ_REPO] = {"status": 404}
        self.refused(f"{REPO}: the token cannot read it: HTTP 404")
        self.assertEqual(self.writes(), [])

    def test_a_token_listing_no_repo_of_the_owner_is_refused(self):
        self.state["https"][USER_REPOS]["body"] = [{"full_name": "acme/site"}]
        self.refused(NO_PROOF)

    def test_check_refuses_a_stored_token_whose_write_is_permitted(self):
        self.store_token(AGENT, OWNER)
        self.state["https"][probe_route(SECOND, REPO)] = {"status": 422}
        self.state["https"][probe_route(THIRD, REPO)] = {"status": 422}
        done = self.run_cli("check", "--repos", REPO)
        self.assertEqual(done.returncode, 1, done.stdout)
        [line] = [line for line in self.fails(done) if "write not denied" in line]
        self.assertIn(refusal(SECOND, 422), line)
        self.assertIn(refusal(THIRD, 422), line)
        self.assertNotIn(USER_REPOS, self.http_routes())

    def test_dot_segment_repo_is_rejected_before_any_request(self):
        done = self.run_cli("check", "--repos", f"{OWNER}/..")
        self.assertEqual(done.returncode, 2, done.stdout)
        self.assertEqual(self.http_requests(), [])
        self.assertEqual(self.gh_calls(), [])


class TestAcceptedPermissions(unittest.TestCase):
    def key(self, probe) -> str:
        return probe.slug or OTHER

    def test_a_write_required_together_with_another_permission_proves_nothing(self):
        for probe in WRITE_PROBES:
            for extra in (f"{OTHER}_too=read", f"{OTHER}_too=write"):
                header = f"{self.key(probe)}=write,{extra}"
                with self.subTest(permission=probe.name, header=header):
                    self.assertFalse(permission_denied(pat_denied(header), probe))

    def test_an_alternative_requiring_only_the_probed_write_proves_it_missing(self):
        for probe in WRITE_PROBES:
            header = f"{OTHER}=write,{OTHER}_too=read; {self.key(probe)}=write"
            with self.subTest(permission=probe.name):
                self.assertTrue(permission_denied(pat_denied(header), probe))

    def test_metadata_read_beside_the_write_is_proven_only_on_the_repository(self):
        for probe in WRITE_PROBES:
            header = f"{self.key(probe)}=write,metadata=read"
            with self.subTest(permission=probe.name):
                self.assertEqual(
                    permission_denied(pat_denied(header), probe), probe.on_repo()
                )

    def test_a_slugged_probe_needs_its_own_permission_named(self):
        for probe in (probe for probe in WRITE_PROBES if probe.slug):
            with self.subTest(permission=probe.name):
                header = f"{OTHER}=write"
                self.assertFalse(permission_denied(pat_denied(header), probe))


class TestRequestPath(unittest.TestCase):
    def test_path_that_could_leave_the_api_host_is_refused(self):
        for path in ("@evil.example/x", "//evil.example/x", "repos/o/r"):
            with self.subTest(path=path), self.assertRaises(ValueError):
                request("token", "GET", path)


if __name__ == "__main__":
    unittest.main()
