from __future__ import annotations

import sys
from pathlib import Path

import yaml

from pkgmgr.actions.repository.configure import DeclarationError, load
from pkgmgr.actions.repository.configure.check import NAMES_ONLY_NOTE, check
from pkgmgr.actions.repository.configure.live import LiveError, gh_write, origin_slug
from pkgmgr.actions.repository.configure.plan import plan
from pkgmgr.cli.context import CLIContext


def handle_repo(args, _ctx: CLIContext) -> None:
    directory = Path(args.directory)
    try:
        declaration = load(directory)
    except DeclarationError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(2)
    if declaration is None:
        print(f"[repo configure] {directory}: not configured")
        return
    try:
        slug = origin_slug(directory)
        if args.check:
            _check(slug, declaration)
        elif args.dry_run:
            _dry_run(slug, declaration)
        else:
            _apply(slug, declaration)
    except LiveError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(2)


def _dry_run(slug: str, declaration: dict) -> None:
    writes = plan(declaration, slug)
    print(yaml.safe_dump(declaration, sort_keys=False), end="")
    for call in writes.calls:
        print(_comment(f"write: {call}"))
    for line in writes.skipped:
        print(_comment(f"skipped: {line}"))
    print(_comment(f"[repo configure] {slug}: {len(writes.calls)} writes planned"))


def _comment(text: str) -> str:
    return "# " + text.replace("\\", "\\\\").replace("\r", "\\r").replace("\n", "\\n")


def _apply(slug: str, declaration: dict) -> None:
    writes = plan(declaration, slug)
    for call in writes.calls:
        gh_write(call.method, call.path, call.body)
        print(f"[applied] {call}")
    for line in writes.skipped:
        print(f"[skipped] {line}")
    print(f"[repo configure] {slug}: {len(writes.calls)} writes applied")


def _check(slug: str, declaration: dict) -> None:
    report = check(declaration, slug)
    for line in report.drift:
        print(f"[drift] {line}")
    for line in report.unverified:
        print(f"[unverified] {line}")
    if report.names_only:
        print(NAMES_ONLY_NOTE)
    print(f"[repo configure] {slug}: {len(report.drift)} drift")
    if report.drift:
        sys.exit(1)
