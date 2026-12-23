from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from pkgmgr.core.credentials.types import TokenRequest

from ...context import RotationContext
from ...envfiles import KeyMatcher
from ...errors import RotationError
from ...steps import (
    github_secret_updated,
    require_no_stale,
    set_github_secret,
    sweep_env_files,
)
from ..base import StartResult
from .base import KeyringTokenHandler

ANTHROPIC_VERSION = "2026-10-21"
HTTP_OK = 200
HTTP_FORBIDDEN = 403


def _bearer(key: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {key}"}


def _anthropic(key: str) -> dict[str, str]:
    return {"x-api-key": key, "anthropic-version": ANTHROPIC_VERSION}


@dataclass(frozen=True)
class LlmProvider:
    """
    Attributes:
        console_url: the page that issues and revokes keys.
        api_host: the host of the API.
        models_url: the read-only model list that only a valid key may read,
            None when there is none; the list of openrouter is public.
        headers: gives the request headers that carry a key.
    """

    console_url: str
    api_host: str
    models_url: str | None = None
    headers: Callable[[str], dict[str, str]] = _bearer


PROVIDERS = {
    "openai": LlmProvider(
        "https://platform.openai.com/api-keys",
        "api.openai.com",
        "https://api.openai.com/v1/models",
    ),
    "anthropic": LlmProvider(
        "https://console.anthropic.com/settings/keys",
        "api.anthropic.com",
        "https://api.anthropic.com/v1/models",
        _anthropic,
    ),
    "openrouter": LlmProvider("https://openrouter.ai/settings/keys", "openrouter.ai"),
}


def secret_name(provider: str) -> str:
    return f"API_{provider.upper()}_KEY"


def env_matcher(provider: str) -> KeyMatcher:
    name = secret_name(provider)
    return KeyMatcher((name, f"INFINITO_{name}"))


class LlmHandler(KeyringTokenHandler):
    kind = "llm"
    summary = (
        "LLM provider API key: keyring, GitHub secret API_<PROVIDER>_KEY, env files"
    )
    label = "API key"
    target_hint = "PROVIDER"
    target_choices = tuple(PROVIDERS)

    def issue_link(self, ctx: RotationContext) -> str:
        return PROVIDERS[str(ctx.target)].console_url

    def revoke_link(self, ctx: RotationContext) -> str:
        return self.issue_link(ctx)

    def request(self, ctx: RotationContext) -> TokenRequest:
        return TokenRequest(
            provider_kind=str(ctx.target), host=PROVIDERS[str(ctx.target)].api_host
        )

    def start(self, ctx: RotationContext) -> StartResult:
        ctx.refs.update({"repos": list(ctx.repos), "roots": list(ctx.roots)})
        return super().start(ctx)

    def after_store(self, ctx: RotationContext, value: str) -> dict[str, Any]:
        name = secret_name(str(ctx.target))
        if ctx.repos:
            ctx.step(f"Set {name} in {len(ctx.repos)} repositories")
            set_github_secret(ctx, name, value)
        ctx.step(f"Sweep env files for {name} and INFINITO_{name}")
        sweep_env_files(ctx, env_matcher(str(ctx.target)), value)
        return {}

    def tries(self, target: str | None) -> bool:
        return PROVIDERS[str(target)].models_url is not None

    def _answers(self, ctx: RotationContext, key: str) -> bool:
        """
        Returns:
            Whether the provider lists its models for key; True without a
            request when it has no list that only a valid key may read.
        """
        provider = PROVIDERS[str(ctx.target)]
        if provider.models_url is None:
            ctx.say(f"{provider.api_host} has no check for a key, so it was not tried.")
            return True
        status = ctx.io.http_status(provider.models_url, headers=provider.headers(key))
        ctx.say(
            f"Model list of {provider.api_host} with the new key: HTTP {status} "
            "(200 means accepted, 401 refused, 0 no answer)."
        )
        if status == HTTP_FORBIDDEN:
            ctx.say(
                "403 proves nothing: the key may lack the permission to list models, "
                "or this network is blocked. If a call of your own works with the key, "
                "finish with 'complete --force'. That also skips the grace window and "
                "env files that still hold the old key, so look at both first."
            )
        return status == HTTP_OK

    def verify(self, ctx: RotationContext) -> bool:
        key = self.stored_value(ctx)
        if key is None or not self._answers(ctx, key):
            return False
        return not ctx.repos or github_secret_updated(ctx, secret_name(str(ctx.target)))

    def before_revoke(self, ctx: RotationContext) -> None:
        value = self.stored_value(ctx)
        if value is None:
            raise RotationError("The keyring lost the new key; run start again.")
        ctx.step("Check env files for the old key")
        matcher = env_matcher(str(ctx.target))
        require_no_stale(ctx, *sweep_env_files(ctx, matcher, value))
