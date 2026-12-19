from __future__ import annotations

import sys
from pathlib import Path

import yaml

from pkgmgr.actions.repository.configure import DeclarationError, load
from pkgmgr.actions.repository.configure.check import NAMES_ONLY_NOTE, check
from pkgmgr.actions.repository.configure.guided import Step
from pkgmgr.actions.repository.configure.live import (
    LiveError,
    gh_secret_set,
    gh_write,
    origin_slug,
)
from pkgmgr.actions.repository.configure.plan import Plan, plan
from pkgmgr.actions.repository.configure.secrets import (
    Rotation,
    check_rotation,
    read_value,
)
from pkgmgr.cli.context import CLIContext


def handle_repo(args, _ctx: CLIContext) -> None:
    directory = Path(args.directory)
    rotation = Rotation(tuple(args.rotate), args.rotate_all)
    if args.check and (rotation.selectors or rotation.everything):
        _fail("--rotate and --rotate-all need --dry-run or --apply")
    try:
        declaration = load(directory)
        if declaration is not None:
            check_rotation(declaration, rotation)
    except DeclarationError as exc:
        _fail(str(exc))
    if declaration is None:
        print(f"[repo configure] {directory}: not configured")
        return
    try:
        slug = origin_slug(directory)
        if args.check:
            _check(slug, declaration)
        elif args.dry_run:
            _dry_run(slug, declaration, rotation)
        else:
            _apply(slug, declaration, rotation)
    except LiveError as exc:
        _fail(str(exc))


def _label(step: Step) -> str:
    return "guided" if step.verifiable else "check by hand"


def _fail(message: str) -> None:
    print(f"[ERROR] {message}", file=sys.stderr)
    sys.exit(2)


def _dry_run(slug: str, declaration: dict, rotation: Rotation) -> None:
    writes = plan(declaration, slug, rotation)
    print(yaml.safe_dump(declaration, sort_keys=False), end="")
    for item in [*writes.calls, *writes.secrets]:
        print(f"# write: {item}")
    for line in writes.skipped:
        print(f"# skipped: {line}")
    for step in writes.guided:
        print(f"# {_label(step)}: {step}")
    count = len(writes.calls) + len(writes.secrets)
    print(f"# [repo configure] {slug}: {count} writes planned")


def _apply(slug: str, declaration: dict, rotation: Rotation) -> None:
    writes = plan(declaration, slug, rotation)
    _send(slug, writes)
    for line in writes.skipped:
        print(f"[skipped] {line}")
    count = len(writes.calls) + len(writes.secrets)
    print(f"[repo configure] {slug}: {count} writes applied")
    if _report_steps(writes.guided):
        sys.exit(1)


def _send(slug: str, writes: Plan) -> None:
    for call in writes.calls:
        gh_write(call.method, call.path, call.body)
        print(f"[applied] {call}")
    for secret in writes.secrets:
        value = read_value(secret)
        gh_secret_set(slug, secret.environment, secret.item["name"], value)
        print(f"[applied] {secret}")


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
