# src/pkgmgr/core/credentials/providers/env.py
from __future__ import annotations

import os
from dataclasses import dataclass

from ..store_keys import env_var_candidates
from ..types import TokenRequest, TokenResult


@dataclass(frozen=True)
class EnvTokenProvider:
    """Resolve tokens from environment variables."""

    def get(self, request: TokenRequest) -> TokenResult | None:
        for key in env_var_candidates(
            request.provider_kind, request.host, request.owner
        ):
            token = os.environ.get(key, "").strip()
            if token:
                return TokenResult(token=token, source=key)
        return None
