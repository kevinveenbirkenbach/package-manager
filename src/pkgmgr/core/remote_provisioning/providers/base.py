from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Any

from ..http.client import HttpClient, HttpResponse
from ..http.errors import HttpError
from ..types import EnsureResult, RepoSpec

CREATED = 201
REFUSED = (401, 403)
NOT_FOUND = 404


class RemoteProvider(ABC):
    """Provider interface for remote repo provisioning."""

    kind: str

    def __init__(self, timeout_s: int = 15) -> None:
        self._http = HttpClient(timeout_s=timeout_s)

    @abstractmethod
    def can_handle(self, host: str) -> bool:
        """Return True if this provider implementation matches the host."""

    @abstractmethod
    def _headers(self, token: str) -> dict[str, str]:
        """Return the headers that send the token to this provider."""

    def _call(
        self, method: str, url: str, token: str, payload: dict[str, Any] | None = None
    ) -> HttpResponse:
        headers = self._headers(token)
        return self._http.request_json(method, url, headers=headers, payload=payload)

    def _repo_url(self, spec: RepoSpec) -> str:
        return f"{self._api_base(spec.host)}/repos/{spec.owner}/{spec.name}"

    def repo_exists(self, token: str, spec: RepoSpec) -> bool:
        """Return True if repo exists and is accessible."""
        return self.get_repo_private(token, spec) is not None

    def get_repo_private(self, token: str, spec: RepoSpec) -> bool | None:
        """
        Returns:
            Whether the repository is private, None when the host answers 404.

        Raises:
            HttpError: the request failed or the answer describes no
                repository, such as the login page of a proxy.
        """
        try:
            resp = self._call("GET", self._repo_url(spec), token)
        except HttpError as exc:
            if exc.status == NOT_FOUND:
                return None
            raise
        private = (resp.json or {}).get("private")
        if not isinstance(private, bool):
            raise HttpError(
                status=resp.status,
                message="the answer describes no repository, so check in a browser "
                "whether a login page stands in front of the API",
            )
        return private

    def set_repo_private(self, token: str, spec: RepoSpec, *, private: bool) -> None:
        """
        Update repo privacy (PATCH). Must NOT create repositories.

        Raises:
            HttpError: the update failed, or the repository keeps its old
                visibility.
        """
        payload = {"private": bool(private)}
        resp = self._call("PATCH", self._repo_url(spec), token, payload)
        if self.get_repo_private(token, spec) is not bool(private):
            raise HttpError(
                status=resp.status,
                message="the repository kept its old visibility, so check whether "
                "the token may administer it",
            )

    def create_repo(self, token: str, spec: RepoSpec) -> EnsureResult:
        """
        Args:
            token: the token of the account that creates the repository.
            spec: the repository; every owner but the account of the token
                counts as an organization.

        Raises:
            HttpError: the account could not be read, so nothing was created,
                or the create request failed.
        """
        payload: dict[str, Any] = {"name": spec.name, "private": bool(spec.private)}
        if spec.description:
            payload["description"] = spec.description
        if spec.default_branch:
            payload["default_branch"] = spec.default_branch
        own = self._is_own_account(token, spec)
        path = "user/repos" if own else f"orgs/{spec.owner}/repos"
        url = f"{self._api_base(spec.host)}/{path}"
        resp = self._call("POST", url, token, payload)
        return _created(resp, "user" if own else "org")

    def _is_own_account(self, token: str, spec: RepoSpec) -> bool:
        """
        Returns:
            Whether the token belongs to the account spec.owner; False also
            when the token may not read its account or the answer names none.

        Raises:
            HttpError: the request failed for another reason.
        """
        url = f"{self._api_base(spec.host)}/user"
        try:
            user = self._call("GET", url, token).json or {}
        except HttpError as exc:
            if exc.status in REFUSED:
                return False
            raise
        return str(user.get("login") or "").lower() == spec.owner.lower()

    def ensure_repo(self, token: str, spec: RepoSpec) -> EnsureResult:
        """Ensure repository exists (create if missing)."""
        if self.repo_exists(token, spec):
            return EnsureResult(status="exists", message="Repository exists.")
        return self.create_repo(token, spec)

    @staticmethod
    def _api_base(host: str) -> str:
        # Default to https. If you need http for local dev, store host as "http://..."
        if host.startswith(("http://", "https://")):
            return host.rstrip("/")
        return f"https://{host}".rstrip("/")


def _created(resp: HttpResponse, account: str) -> EnsureResult:
    """
    Args:
        resp: the answer to a create request.
        account: the kind of account the repository was created in.

    Returns:
        "created" for a 201 only, "failed" for any other answer.
    """
    if resp.status != CREATED:
        return EnsureResult(
            status="failed",
            message=f"Failed to create repository (status {resp.status}).",
        )
    html_url = (resp.json or {}).get("html_url")
    return EnsureResult(
        status="created",
        message=f"Repository created ({account}).",
        url=str(html_url) if html_url else None,
    )
