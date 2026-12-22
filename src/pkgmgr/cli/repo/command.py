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
from pkgmgr.actions.repository.configure.plan import plan
from pkgmgr.actions.repository.configure.secrets import (
    Rotation,
    SecretWrite,
    check_rotation,
    check_sources,
    declared_secrets,
    read_value,
)
from pkgmgr.actions.repository.configure.sources import (
    SOURCES_KEY,
    SourcePolicy,
    source_policy,
)
from pkgmgr.cli.context import CLIContext
from pkgmgr.core.config.load import load_user_config


def handle_repo(args, ctx: CLIContext) -> None:
    directory = Path(args.directory)
    rotation = Rotation(tuple(args.rotate), args.rotate_all)
    try:
        declaration, policy, slug = _declaration(directory, rotation, args.check, ctx)
    except (DeclarationError, LiveError) as exc:
        _fail(str(exc))
    if declaration is None:
        print(f"[repo configure] {directory}: not configured")
        return
    try:
        slug = slug or origin_slug(directory)
        if args.check:
            _check(slug, declaration)
        elif args.dry_run:
            _dry_run(slug, declaration, rotation)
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
    _check_pinned(slug, policy)
    return declaration, policy, slug


def _check_pinned(slug: str, policy: SourcePolicy) -> None:
    if policy.repository_id is None:
        return
    live = repository(slug).get("id")
    if live != policy.repository_id:
        raise LiveError(
            f"{SOURCES_KEY}.{slug}.id: pins repository {policy.repository_id}, "
            f"but GitHub's {slug} is {live}"
        )


def _policy(user_config_path: str, slug: str) -> SourcePolicy:
    try:
        user_config = load_user_config(user_config_path)
    except (OSError, UnicodeDecodeError, yaml.YAMLError, TypeError) as exc:
        raise DeclarationError(f"user config: {exc}") from exc
    return source_policy(user_config, slug)


def _label(step: Step) -> str:
    return "guided" if step.verifiable else "check by hand"


def _fail(message: str) -> None:
    print(f"[ERROR] {message}", file=sys.stderr)
    sys.exit(2)


def _dry_run(slug: str, declaration: dict, rotation: Rotation) -> None:
    writes = plan(declaration, slug, rotation)
    print(yaml.safe_dump(declaration, sort_keys=False), end="")
    ordered = writes.ordered()
    for item in ordered:
        print(_comment(f"write: {item}"))
    for line in writes.skipped:
        print(_comment(f"skipped: {line}"))
    for step in writes.guided:
        print(_comment(f"{_label(step)}: {step}"))
    print(_comment(f"[repo configure] {slug}: {len(ordered)} writes planned"))


def _comment(text: str) -> str:
    return "# " + text.encode("unicode_escape").decode("ascii")


def _apply(
    slug: str, declaration: dict, rotation: Rotation, policy: SourcePolicy
) -> None:
    writes = plan(declaration, slug, rotation)
    values = iter([read_value(secret, policy) for secret in writes.secrets])
    ordered = writes.ordered()
    for item in ordered:
        if isinstance(item, SecretWrite):
            gh_secret_set(slug, item.environment, item.item["name"], next(values))
        else:
            gh_write(item.method, item.path, item.body)
        print(f"[applied] {item}")
    for line in writes.skipped:
        print(f"[skipped] {line}")
    print(f"[repo configure] {slug}: {len(ordered)} writes applied")
    if _report_steps(writes.guided):
        sys.exit(1)


def _report_steps(steps: list[Step]) -> bool:
    pending = [step for step in steps if step.verifiable]
    by_hand = [step for step in steps if not step.verifiable]
    _print_steps("guided", pending)
    _print_steps("check by hand", by_hand)
    if pending:
        names = ", ".join(str(step) for step in pending)
        print(f"[repo configure] {len(pending)} guided steps not done: {names}")
        print("[repo configure] set them by hand, then run --check")
    if by_hand:
        names = ", ".join(str(step) for step in by_hand)
        print(f"[repo configure] check by hand, no API verifies: {names}")
    return bool(pending)


def _print_steps(heading: str, steps: list[Step]) -> None:
    for number, step in enumerate(steps, start=1):
        print(f"[{heading} {number}/{len(steps)}] {step}: {step.detail}")
        print(f"    settings page: {step.url}")


def _check(slug: str, declaration: dict) -> None:
    report = check(declaration, slug)
    for line in report.drift:
        print(f"[drift] {line}")
    for line in report.unverified:
        print(f"[unverified] {line}")
    for step in report.guided:
        print(f"[{_label(step)}] {step}")
    if report.names_only:
        print(NAMES_ONLY_NOTE)
    print(f"[repo configure] {slug}: {len(report.drift)} drift")
    if report.drift:
        sys.exit(1)
