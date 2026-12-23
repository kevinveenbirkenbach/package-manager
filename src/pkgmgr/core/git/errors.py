from __future__ import annotations


class GitBaseError(RuntimeError):
    """Base error raised for Git related failures."""


class GitRunError(GitBaseError):
    """Base error raised for Git related failures."""


class GitNotRepositoryError(GitBaseError):
    """Raised when the current working directory is not a git repository."""


class GitQueryError(GitRunError):
    """Base class for read-only git query failures."""


class GitCommandError(GitRunError):
    """
    Base class for state-changing git command failures.

    Use subclasses to provide stable error types for callers. As text it ends
    with what git printed, when it was raised from a failed git run.
    """

    def __init__(self, message: str, *, cwd: str = ".") -> None:
        super().__init__(message)
        self.cwd = cwd

    def __str__(self) -> str:
        printed = (
            getattr(self.__cause__, stream, None) for stream in ("stderr", "stdout")
        )
        said = next((text.strip() for text in printed if text and text.strip()), "")
        return "\n".join(filter(None, [super().__str__(), said]))
