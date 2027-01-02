from __future__ import annotations

import re
from importlib import resources

CODE = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)")
FENCE = re.compile(r"^```(\w+)\n(.*?)^```$", re.MULTILINE | re.DOTALL)
FIRST_TRY = re.compile("SSH clone failed for .*? using HTTPS from")


def _in_one_line(text: str) -> str:
    return " ".join(text.split())


def code_in(text: str) -> list[str]:
    """
    Returns:
        What stands between backticks in this text.
    """
    return [code.strip() for _ticks, code in CODE.findall(text)]


class Skill:
    """
    Attributes:
        text: the SKILL.md that pkgmgr brings along.
    """

    def __init__(self, name: str) -> None:
        file = resources.files("pkgmgr") / "skills" / name / "SKILL.md"
        self.text = file.read_text(encoding="utf-8")

    def table(self, first: str) -> list[list[str]]:
        """
        Args:
            first: the title of its first column.

        Returns:
            The cells of each row.
        """
        lines = iter(self.text.splitlines())
        next(line for line in lines if line.startswith(f"| {first} |"))
        next(lines)
        rows = []
        for line in lines:
            if not line.startswith("|"):
                break
            rows.append(line.strip("| ").split(" | "))
        return rows

    def blocks(self, language: str) -> list[str]:
        """
        Returns:
            The code blocks in this language, in their order.
        """
        return [code for said, code in FENCE.findall(self.text) if said == language]

    def paragraph(self, start: str) -> str:
        """
        Returns:
            The only paragraph that starts like this.
        """
        [found] = [p for p in self.text.split("\n\n") if p.startswith(start)]
        return found

    def code_below(self, start: str) -> list[str]:
        """
        Returns:
            What stands between backticks in the only paragraph that starts like
            this.
        """
        return code_in(self.paragraph(start))

    def case_of(self, said: str) -> str:
        """
        Args:
            said: what pkgmgr printed.

        Returns:
            The case of the first row that has words of it, as the skill asks to
            read its first table; the last row has no words and fits always.
            What the server wrote counts for no row, nor a first try over SSH
            after which pkgmgr went on.
        """
        own = [line for line in said.splitlines() if not line.startswith("remote:")]
        message = FIRST_TRY.sub("", _in_one_line(" ".join(own)), count=1)
        for words, case in self.table("Words in the message"):
            known = code_in(words)
            if not known or any(word in message for word in known):
                return case
        raise AssertionError("the table has no row for the remaining messages")

    def next_step(self, case: str) -> str:
        """
        Returns:
            The next step of the case, with the paragraph it leads to.
        """
        [step] = [row[2] for row in self.table("Case") if row[0] == case]
        if "clone again" not in step.lower():
            return step
        return f"{step}\n\n{self.paragraph('**Clone again:**')}"
