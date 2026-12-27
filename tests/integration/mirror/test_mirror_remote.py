from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from pkgmgr.core.credentials.resolver import TokenResolver
from pkgmgr.core.remote_provisioning.http.client import HttpClient, HttpResponse
from pkgmgr.core.remote_provisioning.http.errors import HttpError
from tests.support.mirrors import MirrorCase

PROJ = "git@github.com:me/proj.git"
NOTES = "git@github.com:me/notes.git"
CLEAR_SCREEN = "\x1b[2J"


class MirrorRemoteTests(MirrorCase):
    def setUp(self) -> None:
        super().setUp()
        self.entry = self.add("proj", {"origin": PROJ})
        self.repo = self.checkout("proj")

    def test_publishing_never_opens_a_repository_that_only_the_project_names(
        self,
    ) -> None:
        (self.repo / "MIRRORS").write_text(f"backup {NOTES}\n", encoding="utf-8")

        for command in (("visibility", "public"), ("provision", "--public")):
            for typed in ("", "n\n"):
                with self.subTest(command=command, typed=typed):
                    self.github.private = {"me/proj": True, "me/notes": True}

                    code, out, _ = self.pkgmgr("mirror", *command, "proj", typed=typed)

                    self.assertEqual(code, 1)
                    self.assertIn(NOTES, out.partition("[y/N]")[0])
                    self.assertEqual(
                        self.github.private, {"me/proj": False, "me/notes": True}
                    )

    def test_the_project_cannot_hide_a_mirror_from_the_visibility(self) -> None:
        self.entry["mirrors"] = {"origin": PROJ, "backup": NOTES}
        text = "backup https://pypi.org/project/notes/\n"
        (self.repo / "MIRRORS").write_text(text, encoding="utf-8")
        self.github.private = {"me/proj": False, "me/notes": False}

        code, _, _ = self.pkgmgr("mirror", "visibility", "private", "proj")

        self.assertEqual(code, 0)
        self.assertEqual(self.github.private, {"me/proj": True, "me/notes": True})

    def test_a_mirror_whose_name_the_project_takes_is_hidden_after_a_no(self) -> None:
        self.entry["mirrors"] = {"origin": PROJ, "backup": NOTES}
        (self.repo / "MIRRORS").write_text(f"backup {PROJ}\n", encoding="utf-8")
        self.github.private = {"me/proj": False, "me/notes": False}

        code, out, _ = self.pkgmgr(
            "mirror", "visibility", "private", "proj", typed="n\n"
        )

        self.assertEqual(code, 1)
        self.assertIn(NOTES, out.partition("[y/N]")[0])
        self.assertEqual(self.github.private, {"me/proj": True, "me/notes": True})

    def _assert_shown_as_text(self, *command: str) -> None:
        _, out, err = self.pkgmgr("mirror", *command, "proj")
        self.assertIn(CLEAR_SCREEN.replace("\x1b", r"\x1b"), out + err)
        self.assertNotIn(CLEAR_SCREEN, out + err)

    def test_words_of_a_provider_cannot_control_the_terminal(self) -> None:
        def created(method, url, headers, payload=None) -> HttpResponse:
            if method == "POST":
                page = f"https://github.com/{CLEAR_SCREEN}"
                return HttpResponse(201, "", {"html_url": page})
            if url.endswith("/user"):
                return HttpResponse(200, "", {"login": "me"})
            raise HttpError(status=404, message="")

        broken = HttpError(status=500, message=CLEAR_SCREEN)
        for name, answer in (("created", created), ("broken", broken)):
            with (
                self.subTest(name=name),
                patch.object(HttpClient, "request_json", side_effect=answer),
            ):
                self._assert_shown_as_text("provision")

    def test_words_of_a_git_server_cannot_control_the_terminal(self) -> None:
        self.entry["mirrors"] = {"origin": "git@else.example:me/proj.git"}
        shell = f"sh -c 'printf \"fatal: {CLEAR_SCREEN}\" >&2; exit 1' --"
        with patch.dict(os.environ, {"GIT_SSH_COMMAND": shell}):
            self._assert_shown_as_text("check")

    def test_a_yes_opens_both(self) -> None:
        (self.repo / "MIRRORS").write_text(f"backup {NOTES}\n", encoding="utf-8")
        self.github.private = {"me/proj": True, "me/notes": True}

        code, _, _ = self.pkgmgr("mirror", "visibility", "public", "proj", typed="y\n")

        self.assertEqual(code, 0)
        self.assertEqual(self.github.private, {"me/proj": False, "me/notes": False})

    def test_a_refused_repository_does_not_stop_the_others(self) -> None:
        self.add("two")
        self.github.private = {"me/proj": False, "me/two": False}
        self.github.refused = {"me/proj": 403}

        code, _, err = self.pkgmgr("mirror", "visibility", "private", "--all")

        self.assertEqual(code, 1)
        self.assertIn("403", err)
        self.assertTrue(self.github.private["me/two"])

    def test_a_repository_that_does_not_exist_fails_and_names_the_next_step(
        self,
    ) -> None:
        code, out, _ = self.pkgmgr("mirror", "visibility", "private", "proj")

        self.assertEqual(code, 1)
        self.assertIn("pkgmgr mirror provision", out)
        self.assertEqual(self.github.private, {})

    def test_an_address_that_names_no_repository_fails(self) -> None:
        self.entry["mirrors"] = {"origin": "git@github.com:proj.git"}

        code, _, err = self.pkgmgr("mirror", "visibility", "public", "proj")

        self.assertEqual((code, self.github.requests), (1, []))
        self.assertIn("git@github.com:proj.git", err)

    def test_only_an_address_with_one_owner_and_one_name_changes_anything(
        self,
    ) -> None:
        for path in (
            "me/notes/../../me/proj.git",
            "me/%6eotes/../proj.git",
            "me/notes/mirrors/proj.git",
            "me/notes?/../proj.git",
            "me/notes#/../proj.git",
        ):
            for command in (("visibility", "public"), ("provision", "--public")):
                with self.subTest(path=path, command=command):
                    self.github.requests.clear()
                    self.github.private = {"me/proj": True, "me/notes": True}
                    self.entry["mirrors"] = {"origin": f"https://github.com/{path}"}

                    code, _, err = self.pkgmgr("mirror", *command, "proj")

                    self.assertEqual((code, self.github.requests), (1, []))
                    self.assertIn("one owner and one repository", err)

    def test_a_host_with_other_letters_gets_no_token(self) -> None:
        self.entry["mirrors"] = {"origin": "https://fa\u00df.example/me/proj.git"}

        with patch.object(
            TokenResolver, "get_token", side_effect=AssertionError("a token")
        ):
            code, _, err = self.pkgmgr("mirror", "visibility", "public", "proj")

        self.assertEqual((code, self.github.requests), (1, []))
        self.assertIn("xn--", err)

    def test_no_other_repository_takes_the_place_of_an_unclear_address(self) -> None:
        unclear = "ssh://git@github.com/me/x%40%5Bevil.example%5D/proj.git"
        self.github.private = {"me/proj": True}
        for config, file in (
            ({"origin": unclear}, ""),
            ({"origin": PROJ}, f"backup {unclear}\n"),
            ({"origin": unclear}, "origin https://pypi.org/project/proj/\n"),
        ):
            self.entry["mirrors"] = config
            (self.repo / "MIRRORS").write_text(file, encoding="utf-8")
            for command in (("visibility", "public"), ("setup",)):
                with self.subTest(config=config, file=file, command=command):
                    code, _, err = self.pkgmgr("mirror", *command, "proj", typed="y\n")

                    self.assertEqual(code, 1)
                    self.assertIn("does not clearly name one server", err)
                    self.assertEqual(self.github.private, {"me/proj": True})

    def test_the_question_and_the_outcome_name_the_repository(self) -> None:
        (self.repo / "MIRRORS").write_text(f"backup {NOTES}\n", encoding="utf-8")
        self.github.private = {"me/proj": False, "me/notes": True}

        _, out, _ = self.pkgmgr("mirror", "visibility", "public", "proj", typed="y\n")

        question, _, outcome = out.partition("[y/N]")
        self.assertIn("github.com/me/notes", question)
        self.assertIn("NOOP: github.com/me/proj:", outcome)
        self.assertIn("UPDATED: github.com/me/notes:", outcome)

    def test_an_answer_that_repeats_the_request_shows_no_token(self) -> None:
        page = f"<h1>Error</h1> Authorization: Bearer not-a-token {'x' * 5000}"
        broken = HttpError(status=500, message="for not-a-token", body=page)
        with patch.object(HttpClient, "request_json", side_effect=broken):
            code, out, err = self.pkgmgr("mirror", "visibility", "public", "proj")

        self.assertEqual(code, 1)
        self.assertIn("500", err)
        self.assertNotIn("not-a-token", out + err)
        self.assertLess(len(err), 500)

    def test_provision_creates_what_is_missing_and_checks_that_it_answers(
        self,
    ) -> None:
        self.serve("proj")

        code, _, _ = self.pkgmgr("mirror", "provision", "proj")

        self.assertEqual((code, self.github.private), (0, {"me/proj": True}))

    def test_a_new_repository_is_public_only_when_the_config_says_so(self) -> None:
        for declared, private in ((False, False), (None, True), (0, True), ("", True)):
            with self.subTest(declared=declared):
                self.github.private = {}
                self.entry["private"] = declared

                self.pkgmgr("mirror", "provision", "proj")

                self.assertEqual(self.github.private, {"me/proj": private})

    def test_provision_fails_when_the_provider_refuses(self) -> None:
        self.serve("proj")
        self.github.refused = {"me/proj": 403}

        code, _, err = self.pkgmgr("mirror", "provision", "proj")

        self.assertEqual(code, 1)
        self.assertIn("403", err)

    def test_a_preview_changes_nothing_and_succeeds(self) -> None:
        self.github.private = {"me/proj": True}

        for command in (("visibility", "public"), ("provision", "--public")):
            with self.subTest(command=command):
                code, _, _ = self.pkgmgr("mirror", *command, "proj", "--preview")

                self.assertEqual((code, self.github.private), (0, {"me/proj": True}))

    def test_a_preview_needs_no_token_and_names_what_would_happen(self) -> None:
        for command, words in (
            (("provision",), ("would create", "private")),
            (("provision", "--public"), ("would create", "public")),
            (("visibility", "public"), ("would make", "public")),
        ):
            with (
                self.subTest(command=command),
                patch.object(
                    TokenResolver, "get_token", side_effect=AssertionError("a token")
                ),
            ):
                code, out, _ = self.pkgmgr("mirror", *command, "proj", "--preview")

                self.assertEqual((code, self.github.requests), (0, []))
                line = next(ln for ln in out.splitlines() if words[0] in ln)
                self.assertIn("github.com/me/proj", line)
                self.assertIn(words[1], line)

    def test_a_web_port_reaches_the_api_and_the_name_of_the_token(self) -> None:
        self.entry["mirrors"] = {
            "origin": "https://git.my-site.example:3000/me/proj.git"
        }
        seen: list[tuple[str, str]] = []

        def answer(_method, url, headers, payload=None) -> HttpResponse:
            seen.append((url, headers["Authorization"]))
            return HttpResponse(200, "", {"private": True})

        name = "PKGMGR_GITEA_TOKEN_GIT_MY__SITE_EXAMPLE___3000"
        with (
            patch.dict(os.environ, {name: "not-a-token"}),
            patch.object(HttpClient, "request_json", side_effect=answer),
        ):
            code, _, _ = self.pkgmgr("mirror", "visibility", "private", "proj")

        self.assertEqual(code, 0)
        self.assertEqual(
            seen,
            [
                (
                    "https://git.my-site.example:3000/api/v1/repos/me/proj",
                    "token not-a-token",
                )
            ],
        )

    def test_check_connects_to_an_address_of_the_project_only_after_a_yes(
        self,
    ) -> None:
        (self.repo / "MIRRORS").write_text(f"backup {NOTES}\n", encoding="utf-8")
        self.serve("proj")
        self.serve("notes")

        for typed, expected in (("", 1), ("n\n", 1), ("y\n", 0)):
            with self.subTest(typed=typed):
                code, out, _ = self.pkgmgr("mirror", "check", "proj", typed=typed)

                self.assertEqual(code, expected)
                self.assertIn(NOTES, out.partition("[y/N]")[0])
                self.assertIn(f"[OK] origin: {PROJ}", out)
                self.assertIs(f"[OK] backup: {NOTES}" in out, typed == "y\n")

    def test_a_preview_connects_to_nothing(self) -> None:
        (self.repo / "MIRRORS").write_text(f"backup {NOTES}\n", encoding="utf-8")
        self.serve("proj")
        self.serve("notes")

        for command in ("check", "provision"):
            with self.subTest(command=command):
                code, out, _ = self.pkgmgr("mirror", command, "proj", "--preview")

                self.assertEqual(code, 0)
                self.assertIn(NOTES, out)
                self.assertNotIn("[OK]", out)

    def test_check_fails_for_a_mirror_that_does_not_answer(self) -> None:
        code, out, _ = self.pkgmgr("mirror", "check", "proj")
        self.assertEqual(code, 1)
        self.assertIn(PROJ, out)

        self.serve("proj")
        self.assertEqual(self.pkgmgr("mirror", "check", "proj")[0], 0)

    def test_check_asks_the_mirrors_of_a_repository_that_is_not_cloned(self) -> None:
        self.serve("proj")
        self.add("later")

        code, out, _ = self.pkgmgr("mirror", "check", "--all")
        self.assertEqual(code, 1)
        self.assertIn("[OK] origin: git@github.com:me/proj.git", out)

        self.serve("later")
        self.assertEqual(self.pkgmgr("mirror", "check", "--all")[0], 0)


if __name__ == "__main__":
    unittest.main()
