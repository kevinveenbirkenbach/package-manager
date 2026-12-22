from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from datetime import datetime, timedelta
from pathlib import Path

from . import envfiles
from .context import RotationContext
from .errors import RotationAborted, RotationError
from .io import RunResult

CLOCK_SKEW = timedelta(minutes=1)


def confirm_done(ctx: RotationContext, what: str) -> None:
    if not ctx.io.confirm("  Done?"):
        raise RotationAborted(f"Stopped before: {what}.")


def browser_step(ctx: RotationContext, url: str, action: str) -> None:
    """
    Args:
        ctx: The running rotation; prints and asks through its io.
        url: the page the operator works on.
        action: what to do there, completing "Open URL and ...".

    Raises:
        RotationAborted: the operator did not confirm the step.
    """
    ctx.say(f"Open {url}")
    ctx.say(f"and {action}.")
    if ctx.io.confirm("  Open it in the browser now (xdg-open)?"):
        ctx.io.open_url(url)
    confirm_done(ctx, action)


def prompt_secret(ctx: RotationContext, label: str) -> str:
    value = ctx.io.secret(f"  Paste the new {label} (hidden input): ")
    if not value:
        raise RotationAborted(f"No {label} entered.")
    ctx.say(f"Received the new {label}: {ctx.fingerprint(value)}")
    return value


def run_checked(
    ctx: RotationContext,
    argv: Sequence[str],
    *,
    stdin: str | None = None,
    env: Mapping[str, str] | None = None,
) -> RunResult:
    result = ctx.io.run(argv, stdin=stdin, env=env)
    if result.returncode != 0:
        raise RotationError(
            f"'{' '.join(argv[:3])}' failed with exit {result.returncode}."
        )
    return result


def run_tty(ctx: RotationContext, argv: Sequence[str]) -> None:
    code = ctx.io.run_interactive(argv)
    if code != 0:
        raise RotationError(f"'{' '.join(argv[:3])}' failed with exit {code}.")


def _json_rows(text: str) -> list[dict]:
    """
    Raises:
        json.JSONDecodeError: the text is neither empty nor JSON.
    """
    if not text:
        return []
    data = json.loads(text)
    return (
        [row for row in data if isinstance(row, dict)] if isinstance(data, list) else []
    )


def gh_json(ctx: RotationContext, argv: Sequence[str]) -> list[dict]:
    try:
        return _json_rows(run_checked(ctx, argv).stdout)
    except json.JSONDecodeError as exc:
        raise RotationError(f"'{' '.join(argv[:3])}' printed no JSON list.") from exc


def set_github_secret(ctx: RotationContext, name: str, value: str) -> None:
    for repo in ctx.repos:
        run_checked(ctx, ["gh", "secret", "set", name, "--repo", repo], stdin=value)
        ctx.say(f"{name} set in {repo}.")


def _parse_time(text: str) -> datetime | None:
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except (AttributeError, ValueError):
        return None


def _secret_updated_at(ctx: RotationContext, repo: str, name: str) -> datetime | None:
    result = ctx.io.run(
        ["gh", "secret", "list", "--repo", repo, "--json", "name,updatedAt"]
    )
    if result.returncode != 0:
        return None
    try:
        rows = _json_rows(result.stdout)
    except json.JSONDecodeError:
        return None
    for row in rows:
        if row.get("name") == name:
            return _parse_time(str(row.get("updatedAt", "")))
    return None


def github_secret_updated(ctx: RotationContext, name: str) -> bool:
    """
    Returns:
        True when every repository lists the secret with an updatedAt at or
        after the rotation start; without a start, when it lists the secret.
    """
    fresh_all = True
    for repo in ctx.repos:
        updated = _secret_updated_at(ctx, repo, name)
        since = ctx.started_at - CLOCK_SKEW if ctx.started_at else None
        fresh = updated is not None and (since is None or updated >= since)
        shown = updated.isoformat() if updated else "missing"
        ctx.say(f"{repo}: {name} updated {shown}{'' if fresh else ' (NOT updated)'}")
        fresh_all = fresh_all and fresh
    return fresh_all


def sweep_env_files(
    ctx: RotationContext, matcher: envfiles.LineMatcher, new: str
) -> int:
    """
    Args:
        ctx: The running rotation; gives the --root and the old digests.
        matcher: selects the lines carrying the rotated credential.
        new: the new value, compared and written in memory only.

    Returns:
        The number of stale lines left after the operator's choice. A line is
        stale only when its value matches a digest of ctx.old_digests; any
        other value is reported as unrelated and left alone.
    """
    root = ctx.root
    if not root:
        ctx.say("No --root given; no env file was swept.")
        return 0
    old = ctx.old_digests()

    def is_old(value: str) -> bool:
        return ctx.fingerprint(value) in old

    counts = envfiles.sweep(Path(root).expanduser(), matcher, new, is_old)
    for count in counts:
        ctx.say(
            f"{count.path}: {count.stale} stale, {count.current} current, "
            f"{count.unrelated} unrelated line(s)"
        )
    unrelated = sum(count.unrelated for count in counts)
    if unrelated:
        ctx.say(f"{unrelated} line(s) carry another value: unrelated, left alone.")
    stale = sum(count.stale for count in counts)
    files = sum(1 for count in counts if count.stale)
    ctx.say(f"Env files under {root}: {stale} stale line(s) in {files} file(s).")
    if stale and ctx.io.confirm(
        f"  Rewrite the {stale} stale line(s) with the new value?"
    ):
        written = envfiles.replace_values(counts, matcher, new, is_old)
        ctx.say(f"Rewrote {written} line(s).")
        stale -= written
    return stale


def require_no_stale(ctx: RotationContext, stale: int) -> None:
    if stale and not ctx.options.force:
        raise RotationError(
            f"{stale} env line(s) still carry the old value; rewrite them or pass --force."
        )
