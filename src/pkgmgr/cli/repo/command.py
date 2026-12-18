from __future__ import annotations

import sys
from pathlib import Path

import yaml

from pkgmgr.actions.repository.configure import DeclarationError, load
from pkgmgr.actions.repository.configure.check import NAMES_ONLY_NOTE, check
from pkgmgr.actions.repository.configure.live import LiveError, origin_slug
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
    if args.dry_run:
        print(yaml.safe_dump(declaration, sort_keys=False), end="")
        return
    if args.check:
        _check(directory, declaration)
        return
    print(
        "[ERROR] --apply is not available yet; the declaration is valid",
        file=sys.stderr,
    )
    sys.exit(2)


def _check(directory: Path, declaration: dict) -> None:
    try:
        slug = origin_slug(directory)
        report = check(declaration, slug)
    except LiveError as exc:
        print(f"[ERROR] {exc}", file=sys.stderr)
        sys.exit(2)
    for line in report.drift:
        print(f"[drift] {line}")
    for line in report.unverified:
        print(f"[unverified] {line}")
    if report.names_only:
        print(NAMES_ONLY_NOTE)
    print(f"[repo configure] {slug}: {len(report.drift)} drift")
    if report.drift:
        sys.exit(1)
