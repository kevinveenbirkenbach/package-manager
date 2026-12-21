from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

from ..gh import DBUS_ADDRESS, NO_KEYRING, env_api, env_token, runtime_env, token_of
from ..paths import HOSTS, stored_token
from ..report import Report
from ..tokens import digest, kind

ANONYMOUS_LIMIT = 60
FINGERPRINT = 12
EXPIRY_HEADER = "github-authentication-token-expiration"
SECONDS_PER_DAY = 86400


def core_limit(body: dict) -> object:
    """
    Args:
        body: the JSON object GET /rate_limit answered.

    Returns:
        Its resources.core.limit, None when the answer holds none.
    """
    resources = body.get("resources")
    core = resources.get("core") if isinstance(resources, dict) else None
    return core.get("limit") if isinstance(core, dict) else None


def check_login(
    report: Report, label: str, env: dict[str, str]
) -> dict[str, str] | None:
    """
    Args:
        report: the report receiving the line.
        label: whose login this is, for the line.
        env: the environment of the gh holding the login.

    Returns:
        The /rate_limit answer's headers when the login authenticates,
        else None.
    """
    status, headers, body = env_api(env, "GET", "/rate_limit")
    limit = core_limit(body) if status == 200 else None
    ok = status == 200 and isinstance(limit, int) and limit > ANONYMOUS_LIMIT
    report.check(
        ok,
        f"{label} login authenticates: HTTP {status}, core rate limit {limit} "
        f"(anonymous is {ANONYMOUS_LIMIT})",
    )
    return headers if ok else None


def check_operator(report: Report, operator_dir: Path) -> str:
    """
    Args:
        report: the report receiving the lines.
        operator_dir: the operator's gh config dir.

    Returns:
        The operator's token, empty when the login there yields none.
    """
    env = runtime_env(operator_dir, {})
    operator = env_token(env)
    if not operator:
        report.line(
            "WARN",
            f"the operator's login in {operator_dir} yields no token, so the "
            "stored tokens cannot be compared with it",
        )
        return ""
    check_login(report, "the operator's", env)
    return operator


def check_served(report: Report, owner: str, config_dir: Path, operator: str) -> str:
    """
    Args:
        report: the report receiving the lines.
        owner: the owner login, for the lines.
        config_dir: the owner's gh config dir.
        operator: the operator's token, empty when unknown.

    Returns:
        The token stored in the hosts.yml of config_dir.
    """
    stored = stored_token(config_dir)
    served = token_of(config_dir)
    report.check(
        bool(stored) and digest(served) == digest(stored),
        f"{owner}: gh in {config_dir} answers with the token in its {HOSTS} "
        f"(length {len(stored)}, {kind(stored)}, sha256 compared)",
    )
    if operator:
        report.check(
            digest(stored) != digest(operator),
            f"{owner}: the token differs from the operator's (sha256 compared)",
        )
    return stored


def _fingerprint(token: str) -> str:
    return f"sha256 {digest(token)[:FINGERPRINT]}..., length {len(token)}"


def check_shadow(report: Report, owner: str, config_dir: Path, stored: str) -> None:
    """
    Args:
        report: the report receiving the line.
        owner: the owner login, for the line.
        config_dir: the owner's gh config dir.
        stored: the token its hosts.yml holds.
    """
    seen = env_token(runtime_env(config_dir, {}))
    hosts = config_dir / HOSTS
    if stored and digest(seen) == digest(stored):
        report.check(
            True,
            f"{owner}: a gh started with only GH_CONFIG_DIR={config_dir} answers "
            f"with the token in {hosts} (sha256 compared)",
        )
        return
    report.check(
        False,
        f"{owner}: a gh started with only GH_CONFIG_DIR={config_dir} answers with "
        f"another token ({_fingerprint(seen)}) than {hosts} holds "
        f"({_fingerprint(stored)}): a keyring entry likely shadows the dir. Set "
        f"{DBUS_ADDRESS}={NO_KEYRING} for every gh that uses it, or re-login the "
        "operator's gh with --insecure-storage so the keyring holds no "
        "github.com entry",
    )


def parse_expiry(value: str) -> datetime | None:
    """
    Args:
        value: the token expiry header, such as `2026-12-31 10:00:00 UTC`.

    Returns:
        The aware expiry time, None when the value does not parse.
    """
    text = value.strip().replace(" UTC", " +0000")
    try:
        return datetime.strptime(text, "%Y-%m-%d %H:%M:%S %z")
    except ValueError:
        return None


def check_expiry(
    report: Report, owner: str, headers: dict[str, str], warn_days: int
) -> None:
    """
    Args:
        report: the report receiving the line.
        owner: the owner login, for the line and the setup hint.
        headers: the lower-cased headers of an authenticated call.
        warn_days: warn when the token expires within this many days.
    """
    raw = headers.get(EXPIRY_HEADER)
    rotate = (
        f"rotate it, then run pkgmgr credentials github-readonly setup --owner {owner}"
    )
    if not raw:
        report.check(True, f"{owner}: GitHub reports no token expiry")
        return
    ends = parse_expiry(raw)
    if ends is None:
        report.line("WARN", f"{owner}: token expiry {raw!r} not parseable")
        return
    days = (ends - datetime.now(timezone.utc)).total_seconds() / SECONDS_PER_DAY
    if days <= 0:
        report.check(False, f"{owner}: token expired at {raw}: {rotate}")
    elif days <= warn_days:
        report.line(
            "WARN",
            f"{owner}: token expires at {raw}, in {days:.1f} days "
            f"(<= {warn_days}): {rotate}",
        )
    else:
        report.check(True, f"{owner}: token expires at {raw}, in {days:.0f} days")
