from __future__ import annotations


def ask(question: str) -> str:
    """
    Args:
        question: the prompt.

    Returns:
        The typed answer without surrounding spaces.

    Raises:
        EOFError: the input is closed, so nobody can answer; the text names the
            question.
    """
    try:
        return input(question).strip()
    except EOFError as exc:
        raise EOFError(
            f"'{question.strip()}' needs an answer, but the input is closed. Run "
            "the command in a terminal."
        ) from exc


def confirmed(question: str) -> bool:
    """
    Args:
        question: a question that yes or no answers.

    Returns:
        Whether the user typed y or yes; a closed input counts as no, which is
        said.
    """
    try:
        return ask(f"{question} [y/N]: ").lower() in ("y", "yes")
    except EOFError:
        print("no, because the input is closed")
        return False
