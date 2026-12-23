from __future__ import annotations

import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from pkgmgr.actions.release.prompts import confirm_proceed_release, may_close_branch


class TestMayCloseBranch(unittest.TestCase):
    def _answered(self, *answers: object, piped: bool = False) -> bool:
        """
        Args:
            answers: what each prompt returns or raises; one more fails the test.
            piped: whether standard input is a pipe instead of a terminal.

        Returns:
            Whether the branch may be closed.
        """
        with (
            patch(
                "pkgmgr.actions.release.prompts.sys.stdin.isatty",
                return_value=not piped,
            ),
            patch("builtins.input", side_effect=answers),
            redirect_stdout(io.StringIO()),
        ):
            return may_close_branch("feat", force=False)

    def test_force_needs_no_answer(self) -> None:
        with patch("builtins.input", side_effect=AssertionError("asked")):
            self.assertTrue(may_close_branch("feat", force=True))

    def test_nobody_is_asked_without_a_terminal(self) -> None:
        self.assertFalse(self._answered(piped=True))

    def test_only_a_yes_closes_it(self) -> None:
        for answer, closes in (("y", True), ("yes", True), ("N", False), ("", False)):
            with self.subTest(answer=answer):
                self.assertIs(self._answered(answer), closes)

    def test_a_closed_input_is_a_no(self) -> None:
        self.assertFalse(self._answered(EOFError()))


class TestConfirmProceedRelease(unittest.TestCase):
    @patch("builtins.input", return_value="y")
    def test_confirm_yes(self, _mock_input) -> None:
        self.assertTrue(confirm_proceed_release())

    @patch("builtins.input", return_value="no")
    def test_confirm_no(self, _mock_input) -> None:
        self.assertFalse(confirm_proceed_release())

    @patch("builtins.input", side_effect=EOFError)
    def test_confirm_eof_returns_false(self, _mock_input) -> None:
        self.assertFalse(confirm_proceed_release())

    @patch("builtins.input", side_effect=KeyboardInterrupt)
    def test_confirm_keyboard_interrupt_returns_false(self, _mock_input) -> None:
        self.assertFalse(confirm_proceed_release())


if __name__ == "__main__":
    unittest.main()
