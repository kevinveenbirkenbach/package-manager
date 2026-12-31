from __future__ import annotations

import unittest

from pkgmgr.actions.changelog.form import (
    GROUPS,
    MOST_POINTS,
    PEOPLE,
    form_findings,
)

BREAKING = "\u26a0\ufe0f Breaking:"
ADDED = "\u2728 Added:"
FIXED = "\U0001f41b Fixed:"
KEVIN = "- [Kevin](https://veen.world): all"
SUMMARY = "Faster than before."


def text_of(*groups: str) -> str:
    """
    Args:
        groups: a title and its points, each a text with line breaks.
    """
    return text_by(KEVIN, *groups)


def text_by(people: str, *groups: str) -> str:
    """
    Args:
        people: what stands below the contributors.
        groups: a title and its points, each a text with line breaks.
    """
    return "\n\n".join([SUMMARY, *groups, f"{PEOPLE}:", people])


class FormTests(unittest.TestCase):
    def _finds(self, text: str, line: int, *words: str) -> None:
        """
        Args:
            text: the text of a release with one mistake.
            line: the number of its line.
            words: what the only finding says.
        """
        findings = form_findings(text)
        self.assertEqual(len(findings), 1, findings)
        self.assertTrue(findings[0].startswith(f"line {line} of the text: "), findings)
        for each in words:
            self.assertIn(each, findings[0])

    def test_a_text_of_the_form_has_no_finding(self) -> None:
        every = text_of(*(f"{title}:\n\n- a point" for title in GROUPS[:-1]))
        goes_on = text_of(ADDED, "- a point\n  that goes on\n  - and a deeper one")
        for text in (text_of(), every, goes_on):
            with self.subTest(text=text):
                self.assertEqual(form_findings(text), [])

    def test_the_first_text_is_exactly_one_sentence(self) -> None:
        for summary in (
            "READMEs now welcome you: quality checks picture, diagram and length.",
            "Version 1.2.3 reads .env files, e.g. on Debian, faster!",
            "It goes over\ntwo lines.",
            "Is it *faster?*",
            "READMEs now welcome you:\nquality checks picture, diagram and length.",
            "This release is mostly about\nsecurity.",
            "#123 is fixed.",
            "The server of Example Inc. starts faster.",
            "J. Doe, Ph.D. now reads max. 5 MB, see No. 5.",
        ):
            with self.subTest(summary=summary):
                self.assertEqual(form_findings(text_of().replace(SUMMARY, summary)), [])
        for summary in (
            "Faster",
            "It is fast. pkgmgr wins.",
            "Fast! And small.",
            f"Fast {'.' * 5000}a. now.",
        ):
            with self.subTest(summary=summary):
                self._finds(
                    text_of().replace(SUMMARY, summary),
                    1,
                    summary,
                    "one whole sentence",
                )

    def test_a_text_without_a_summary_names_the_first_line(self) -> None:
        text = f"\n{ADDED}\n\n- a point\n\n{PEOPLE}:\n\n{KEVIN}"

        self._finds(text, 2, "nothing says in short what is new")

    def test_a_second_paragraph_is_no_group(self) -> None:
        self._finds(text_of("More words."), 3, "'More words.'", "write it as '- ...'")

    def test_a_group_written_in_another_way_names_the_right_one(self) -> None:
        for title in (
            "Breaking:",
            "\u26a0 Breaking:",
            "**\u26a0\ufe0f Breaking**",
            "### \u26a0\ufe0f Breaking",
            "\u2728 Breaking:",
            "\u26a0\ufe0f breaking:",
        ):
            with self.subTest(title=title):
                text = text_of(title, "- a point")

                self._finds(text, 3, title, f"write '{BREAKING}'")

    def test_an_unknown_group_names_all_there_are(self) -> None:
        text = text_of("\U0001f680 Deployment:", "- a point")

        self._finds(text, 3, "is no group", *(f"'{title}:'" for title in GROUPS))

    def test_a_doubled_an_empty_and_a_misplaced_group_are_named(self) -> None:
        point = "- a point"
        self._finds(text_of(ADDED, point, ADDED, point), 7, "stands there twice")
        self._finds(text_of(ADDED, FIXED, point), 3, "has no point", "leave it out")
        self._finds(text_of(FIXED, point, ADDED, point), 7, f"above '{FIXED}'")
        after = text_of() + f"\n\n{ADDED}\n\n{point}"
        self._finds(after, 7, f"write '{ADDED}' above '{PEOPLE}:'")

    def test_a_group_needs_an_empty_line_above_it(self) -> None:
        text = text_of(f"{ADDED}\n\n- a point\n{FIXED}\n\n- a point")

        self._finds(text, 6, f"write an empty line above '{FIXED}'")

    def test_a_point_needs_a_group(self) -> None:
        self._finds(text_of("- a point"), 3, "stands in no group", f"'{ADDED}'")

    def test_the_point_after_the_most_important_ones_is_named(self) -> None:
        points = [f"- point {number}" for number in range(MOST_POINTS)]
        people = "\n".join([KEVIN] * 30)
        full = text_of(ADDED, "\n".join(points[:20]), FIXED, "\n".join(points[20:]))
        self.assertEqual(form_findings(full), [])
        self.assertEqual(form_findings(text_by(people, ADDED, "\n".join(points))), [])

        for one_more in ("- one more", "  - one deeper"):
            with self.subTest(one_more=one_more):
                text = text_of(ADDED, "\n".join([*points, one_more]))

                many = MOST_POINTS + 1
                self._finds(
                    text,
                    many + 4,
                    f"point {many} of {many}",
                    "docs/changelog/details/",
                )

    def test_the_people_are_always_named(self) -> None:
        text = f"{SUMMARY}\n\n{ADDED}\n\n- a point"
        self._finds(text, 6, "nobody is named", f"write '{PEOPLE}:'", "https://")
        self._finds(f"{SUMMARY}\n\n{PEOPLE}:", 3, "has no point", "[Name](https://")

    def test_each_person_has_a_link_of_the_right_kind(self) -> None:
        for person in (
            "- Kevin",
            " - Kevin",
            "- [Kevin](http://veen.world)",
            "- [K](https://)",
        ):
            with self.subTest(person=person):
                text = text_by(f"{KEVIN}\n{person}")

                self._finds(text, 6, person, "has no link that starts with https://")
        for person in (
            "- Kevin <https://veen.world>",
            "- Kevin,\n  [web](https://a.b)",
            f"{KEVIN}\n  - and the tests",
            f"{KEVIN}\n\t- and the tests",
        ):
            with self.subTest(person=person):
                self.assertEqual(form_findings(text_by(person)), [])
        self._finds(text_by("  - Kevin"), 5, "  - Kevin", "https://")

    def test_a_character_that_steers_the_terminal_is_shown_as_text(self) -> None:
        self._finds(text_of("\x1b[2Jgone"), 3, "\\x1b[2Jgone")


if __name__ == "__main__":
    unittest.main()
