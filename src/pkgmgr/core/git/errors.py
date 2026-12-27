from __future__ import annotations

NO_GIT = (
    "git is not installed, and pkgmgr needs it. Install it with the package manager "
    "of your system, on Ubuntu with `sudo apt install git`. Then run the command "
    "again."
)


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


def told(error: BaseException) -> str:
    """
    Args:
        error: what a git command raised.

    Returns:
        Its text, or how to install git when that is missing.
    """
    if isinstance(error, FileNotFoundError) and error.filename == "git":
        return NO_GIT
    return str(error)
