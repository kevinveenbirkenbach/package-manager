from __future__ import annotations

import json
import sys

from pkgmgr.cli.context import CLIContext
from pkgmgr.core.prompt import confirmed
from pkgmgr.core.text import visible
from pkgmgr.github.workflow_runs import (
    Failures,
    WorkflowRun,
    WorkflowRunError,
    approve_run,
    collect_pending,
    collect_repositories,
    get_run,
    refusal,
    shown,
    validate_owner,
    validate_repo,
)


def _configured_owners(ctx: CLIContext) -> list[str]:
    return sorted(
        {
            repo["account"]
            for repo in ctx.all_repositories
            if repo.get("provider") == "github.com" and repo.get("account")
        }
    )


def _target_repos(args, ctx: CLIContext) -> tuple[list[str], Failures]:
    repos = [validate_repo(repo) for repo in args.repos]
    owners = [validate_owner(owner) for owner in args.owner]
    if not repos and not owners:
        owners = [validate_owner(owner) for owner in _configured_owners(ctx)]
        if not owners:
            raise WorkflowRunError(
                "no github.com repository in the pkgmgr config; pass --owner or --repos"
            )
    listed, errors = collect_repositories(owners)
    return sorted(set(repos + listed)), errors


def _pulls(run: WorkflowRun) -> str:
    return shown(", ".join(f"#{number}" for number in run.pull_requests))


def _print_run(run: WorkflowRun) -> None:
    print(f"{run.repo} run {run.run_id}: {shown(run.workflow)}")
    print(f"  event {shown(run.event)}, branch {shown(run.branch)}, PR {_pulls(run)}")
    print(f"  actor {shown(run.actor)}, created {shown(run.created_at)}")
    print(f"  {shown(run.url)}")
    print(f"  approve: {run.approve_command}")


def _report(errors: Failures) -> None:
    for name, error in errors:
        print(f"[ERROR] {name}: {visible(error)}", file=sys.stderr)


def _show(runs: list[WorkflowRun], scanned: int, as_json: bool) -> None:
    if as_json:
        print(json.dumps([run.as_dict() for run in runs], indent=2))
        return
    for run in runs:
        _print_run(run)
    print(
        f"[actions] {len(runs)} run(s) await approval in {scanned} repositories "
        "that your gh login can see."
    )


def _pending(args, ctx: CLIContext) -> int:
    repos, errors = _target_repos(args, ctx)
    if errors and not repos:
        _report(errors)
        return 1
    runs, failed = collect_pending(repos)
    errors.extend(failed)
    _report(errors)
    _show(runs, len(repos), args.json)
    return 1 if errors else 0


def _confirm(yes: bool) -> bool:
    if yes:
        return True
    if not sys.stdin.isatty():
        raise WorkflowRunError("no TTY to confirm on; rerun with --yes")
    return confirmed("Approve this run?")


def _approve(args) -> int:
    run = get_run(args.repo, args.run_id)
    if not run.awaits_approval:
        raise WorkflowRunError(refusal(run))
    print(f"Repository: {run.repo}")
    print(f"Run:        {run.run_id}")
    print(f"Workflow:   {shown(run.workflow)}")
    print(f"Event:      {shown(run.event)}")
    print(f"Branch:     {shown(run.branch)}")
    print(f"PR:         {_pulls(run)}")
    print(f"Actor:      {shown(run.actor)}")
    print(f"Head:       {shown(run.head_sha[:7])}")
    if not _confirm(args.yes):
        print("[actions] Aborted; nothing approved.")
        return 1
    approve_run(run)
    print(f"[actions] Approved run {run.run_id}: {shown(run.url)}")
    return 0


def handle_actions(args, ctx: CLIContext) -> None:
    """
    Args:
        args: parsed ``pkgmgr actions`` arguments.
        ctx: CLI context; its repositories give the default owners.

    Raises:
        SystemExit: 1 on invalid input, an API error, a refused or an
            aborted approval.
    """
    try:
        if args.subcommand == "pending":
            code = _pending(args, ctx)
        else:
            code = _approve(args)
    except WorkflowRunError as exc:
        print(f"[ERROR] {visible(str(exc))}", file=sys.stderr)
        sys.exit(1)
    if code:
        sys.exit(code)
