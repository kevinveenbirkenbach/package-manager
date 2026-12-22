from __future__ import annotations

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
from .base import KeyringTokenHandler


@dataclass(frozen=True)
class LlmProvider:
    console_url: str
    api_host: str


PROVIDERS = {
    "openai": LlmProvider("https://platform.openai.com/api-keys", "api.openai.com"),
    "anthropic": LlmProvider(
        "https://console.anthropic.com/settings/keys", "api.anthropic.com"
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

    def after_store(self, ctx: RotationContext, value: str) -> dict[str, Any]:
        name = secret_name(str(ctx.target))
        refs = {"repos": list(ctx.repos), "root": ctx.root}
        ctx.refs.update(refs)
        if ctx.repos:
            ctx.step(f"Set {name} in {len(ctx.repos)} repositories")
            set_github_secret(ctx, name, value)
        ctx.step(f"Sweep env files for {name} and INFINITO_{name}")
        sweep_env_files(ctx, env_matcher(str(ctx.target)), value)
        return refs

    def verify(self, ctx: RotationContext) -> bool:
        if self.stored_value(ctx) is None:
            return False
        return not ctx.repos or github_secret_updated(ctx, secret_name(str(ctx.target)))

    def before_revoke(self, ctx: RotationContext) -> None:
        value = self.stored_value(ctx)
        if value is None:
            raise RotationError("The keyring lost the new key; run start again.")
        ctx.step("Check env files for the old key")
        require_no_stale(ctx, sweep_env_files(ctx, env_matcher(str(ctx.target)), value))
