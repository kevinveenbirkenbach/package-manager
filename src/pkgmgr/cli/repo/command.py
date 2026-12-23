from __future__ import annotations

import sys
from pathlib import Path

import yaml

from pkgmgr.actions.repository.configure import DeclarationError, load
from pkgmgr.actions.repository.configure.check import (
    NAMES_ONLY_NOTE,
    check,
    repository,
)
from pkgmgr.actions.repository.configure.guided import Step
from pkgmgr.actions.repository.configure.live import (
    LiveError,
    gh_secret_set,
    gh_write,
    origin_slug,
)
from pkgmgr.actions.repository.configure.plan import plan, require_pinned
from pkgmgr.actions.repository.configure.secrets import (
    Delivery,
    Rotation,
    check_rotation,
    check_sources,
    declared_secrets,
    read_value,
)
from pkgmgr.actions.repository.configure.sources import SourcePolicy, source_policy
from pkgmgr.cli.context import CLIContext
from pkgmgr.core.config.load import UserConfigError, load_user_config
from pkgmgr.core.text import visible


def handle_repo(args, ctx: CLIContext) -> None:
    directory = Path(args.directory)
    rotation = Rotation(tuple(args.rotate), args.rotate_all)
    try:
        declaration, policy, slug = _declaration(directory, rotation, args.check, ctx)
    except (DeclarationError, LiveError) as exc:
        _fail(str(exc))
    if declaration is None:
        _say(f"[repo configure] {directory}: not configured")
        return
    try:
        slug = slug or origin_slug(directory)
        if args.check:
            _check(slug, declaration)
        elif args.dry_run:
            _dry_run(slug, declaration, rotation, policy.repository_id)
        else:
            _apply(slug, declaration, rotation, policy)
    except LiveError as exc:
        _fail(str(exc))


def _declaration(
    directory: Path, rotation: Rotation, check_only: bool, ctx: CLIContext
) -> tuple[dict | None, SourcePolicy, str | None]:
    if check_only and (rotation.selectors or rotation.everything):
        raise DeclarationError("--rotate and --rotate-all need --dry-run or --apply")
    declaration = load(directory)
    check_rotation(declaration or {}, rotation)
    if declaration is None or check_only:
        return declaration, SourcePolicy((), ()), None
    slug = origin_slug(directory)
    policy = _policy(ctx.user_config_path, slug)
    check_sources(declared_secrets(declaration), policy)
    return declaration, policy, slug


def _recheck_pinned(slug: str, pinned: int | None) -> bool:
    require_pinned(slug, repository(slug), pinned)
    return True


def _policy(user_config_path: str, slug: str) -> SourcePolicy:
    try:
        user_config = load_user_config(user_config_path)
    except (OSError, UnicodeDecodeError, yaml.YAMLError, UserConfigError) as exc:
        reason = " ".join(str(exc).split())
        raise DeclarationError(f"user config: {reason}") from exc
    return source_policy(user_config, slug)


def _label(step: Step) -> str:
    return "guided" if step.verifiable else "check by hand"


def _fail(message: str) -> None:
    print(f"[ERROR] {visible(message)}", file=sys.stderr)
    sys.exit(2)


def _say(line: str) -> None:
    print(visible(line))


def _dry_run(
    slug: str, declaration: dict, rotation: Rotation, pinned: int | None
) -> None:
    writes = plan(declaration, slug, rotation, pinned)
    print(yaml.safe_dump(declaration, sort_keys=False), end="")
    ordered = writes.ordered()
    for item in ordered:
        _say(f"# write: {item}")
    for line in writes.skipped:
        _say(f"# skipped: {line}")
    for step in writes.guided:
        _say(f"# {_label(step)}: {step}")
    _say(f"# [repo configure] {slug}: {len(ordered)} writes planned")


def _apply(
    slug: str, declaration: dict, rotation: Rotation, policy: SourcePolicy
) -> None:
    pinned = policy.repository_id
    writes = plan(declaration, slug, rotation, pinned)
    values = iter([read_value(item, policy) for item in writes.deliveries])
    ordered = writes.ordered()
    checked = pinned is None
    for item in ordered:
        if isinstance(item, Delivery):
            checked = checked or _recheck_pinned(slug, pinned)
            gh_secret_set(slug, item.environment, item.item["name"], next(values))
        else:
            gh_write(item.method, item.path, item.body)
        _say(f"[applied] {item}")
    for line in writes.skipped:
        _say(f"[skipped] {line}")
    _say(f"[repo configure] {slug}: {len(ordered)} writes applied")
    if _report_steps(writes.guided):
        sys.exit(1)


def _report_steps(steps: list[Step]) -> bool:
    pending = [step for step in steps if step.verifiable]
    by_hand = [step for step in steps if not step.verifiable]
    _print_steps("guided", pending)
    _print_steps("check by hand", by_hand)
    if pending:
        names = ", ".join(str(step) for step in pending)
        _say(f"[repo configure] {len(pending)} guided steps not done: {names}")
        _say("[repo configure] set them by hand, then run --check")
    if by_hand:
        names = ", ".join(str(step) for step in by_hand)
        _say(f"[repo configure] check by hand, pkgmgr cannot verify: {names}")
    return bool(pending)


def _print_steps(heading: str, steps: list[Step]) -> None:
    for number, step in enumerate(steps, start=1):
        _say(f"[{heading} {number}/{len(steps)}] {step}: {step.detail}")
        _say(f"    settings page: {step.url}")


def _check(slug: str, declaration: dict) -> None:
    report = check(declaration, slug)
    for line in report.drift:
        _say(f"[drift] {line}")
    for line in report.unverified:
        _say(f"[unverified] {line}")
    for step in report.guided:
        _say(f"[{_label(step)}] {step}")
    if report.names_only:
        _say(NAMES_ONLY_NOTE)
    counts = f"{len(report.drift)} drift, {report.unread} unverified"
    _say(f"[repo configure] {slug}: {counts}")
    if report.drift:
        sys.exit(1)
    if report.unread:
        _fail(
            "GitHub did not show every declared setting: the login may not read it, "
            "or there is no setting of that name; see the [unverified] lines"
        )
