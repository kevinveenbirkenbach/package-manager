from __future__ import annotations

import unittest
from collections import Counter

from pkgmgr.core.credentials.github_readonly.write_probes import ORG_PROBES
from tests.unit.pkgmgr.core.credentials.github_readonly.cases import SetupProofCase
from tests.unit.pkgmgr.core.credentials.github_readonly.github_readonly_fixture import (
    OWNER_TYPE,
    REPO,
    account,
    probe_route,
    write_routes,
)


class TestOrganizationProof(SetupProofCase):
    def writes(self) -> Counter:
        return Counter(
            f"{r['method']} {r['url'].split('.com', 1)[1]}"
            for r in self.http_requests()
            if r["method"] != "GET"
        )

    def test_an_organization_owner_gets_every_organization_probe_once(self):
        self.state["https"][OWNER_TYPE] = account("Organization")
        done = self.setup_agent()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.writes(), Counter(write_routes(REPO, organization=True)))
        [summary] = [line for line in done.stdout.splitlines() if "proven" in line]
        for probe in ORG_PROBES:
            with self.subTest(permission=probe.name):
                self.assertIn(probe.name, summary)
        self.assertEqual({r["body"] for r in self.http_requests() if r["body"]}, {"{}"})

    def test_a_user_owner_gets_no_organization_probe(self):
        done = self.setup_agent()
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertEqual(self.writes(), Counter(write_routes(REPO)))
        self.assertFalse(any("/orgs/" in route for route in self.writes()))

    def test_an_organization_write_not_denied_is_refused_by_name(self):
        self.state["https"][OWNER_TYPE] = account("Organization")
        for probe in ORG_PROBES:
            with self.subTest(permission=probe.name):
                self.state["https"][probe_route(probe, REPO)] = {"status": 422}
                self.refused(f"{probe.name} ({probe.method}: HTTP 422")
                self.state["https"].update(self.healthy_https())
                self.state["https"][OWNER_TYPE] = account("Organization")

    def test_an_owner_neither_user_nor_organization_is_refused_unprobed(self):
        cases = (
            ("not found", {"status": 404}),
            ("bot", account("Bot")),
            ("no type", {"status": 200, "body": {}}),
        )
        for label, answer in cases:
            with self.subTest(case=label):
                self.requests.unlink(missing_ok=True)
                self.state["https"][OWNER_TYPE] = answer
                self.refused("neither a user nor an organization")
                self.assertEqual(self.writes(), Counter())


if __name__ == "__main__":
    unittest.main()
