# 002 - Cleanups never delete work that exists nowhere else

## User Story

A developer lets pkgmgr tidy up finished branches and worktrees, because they
fill the disk. Until now that could also delete something nobody can bring
back: a password file git ignores, the database of a running app, or commits
that were only on the server. From now on every command that deletes keeps such
things and says why, so that tidying up is safe enough to run without checking
each folder first.

As a developer with many branches and worktrees, I want pkgmgr to delete only
what git or a rebuild can bring back, so that I can run a cleanup without
looking into each folder first.

## Decisions (2026-12-22, confirmed with the approval of this file)

1. **Keep it and say why**: what would be lost keeps the whole item, and the
   plan names the reason. No flag overrides that: whoever wants the item gone
   saves or deletes the named thing first. Rejected: a *--force* flag (scripts
   and agents would always pass it); a question per item (a cleanup runs
   without a terminal). Only *branch purge* and *branch drop*, which exist to
   delete unmerged work, ask, and the question names the loss.
2. **Ignored files count by their name**: the name of a secret, another
   checkout or a directory nobody can read keeps the worktree; caches,
   dependencies and virtualenvs do not. Rejected: keeping every ignored file
   (every build leaves some, so nothing would ever be cleaned); reading their
   content (slow, and pkgmgr would handle secrets).
3. **Only the user's own config releases a path**: *worktree-disposable* below
   *worktree_hooks.\<provider>/\<owner>/\<repository>* lists the exact ignored
   paths that may go, such as a generated *.env*. Rejected: the same key in the
   repository (any branch could then give away what it did not write).
4. **Stacks**: a compose stack that is not stopped keeps its worktree, and
   pkgmgr never stops one for a cleanup. Volumes go only together with a merged
   branch, and only when no other checkout can own them. Docker finds them by
   the project name alone, so the project must have the name Compose gives this
   folder, all its containers must have been started in it, and no other
   checkout of the repository may get the same name. Otherwise the containers
   go, the volumes stay, and the plan says so. *branch purge* applies the same
   rule to an unmerged branch, and its question names the volumes.
5. **Merged** means: contained in the default branch or a *--merged-into*
   line, or a pull request merged into one of them. The default branch of every
   configured remote counts, because a fork and its upstream need that and the
   commits are there. A pull request counts only in the repository of origin or
   in one that it is a fork of: elsewhere its merge says nothing about where the
   commits of origin are, so the branch stays and the plan names the pull
   request. A pull request merged into another feature branch proves
   nothing. Branches below *archive/* and the *--merged-into* branches
   themselves stay.
6. **Look again right before the delete**: files, HEAD, containers and remotes
   of an item are read anew; an item that changed since the plan stays.
7. **close and drop count commits, not names**: *branch close* merges the
   branch, never a tag of the same name, and deletes it on origin only at the
   commit that was merged. It stops when the local base has other commits that
   origin lacks, and deletes nothing when the merge did not bring the branch
   into the base. *branch drop* refuses commits that exist only on
   this computer, also with *-f*; its question counts those that no other
   branch or tag has. Both stop when origin has commits the local branch lacks.
   A no or a closed input changes nothing and exits 1.
8. **A cleanup runs no program a repository names**: neither from its config
   nor a hook of a remote on the same machine. Such a fetch or push is left
   out and named. Hooks run only when the user's config pins them.
9. **A run that could not look is no success**: *--apply* does the rest and
   exits 1 when it left out an item because a fetch failed, docker did not
   answer or git could not read it. A machine without docker has no stacks, so
   that is no failure. A forge that does not answer leaves its items out
   without one, because a cleanup has to work offline.
10. **delete follows the same rule**: it refuses a working copy with changed or
    untracked files, a stash, git notes, commits that are on no remote, other
    checkouts that need it, submodules, ignored secrets, a mount, a stopped
    operation or another repository of the config that borrows its objects. A
    remote that lies in the working copy itself does not count. It asks once,
    looks again after the answer and removes exactly the folder it looked at.
11. **deinstall asks one question** that names every link and *make deinstall*.
    No leaves everything as it is and exits 1. Links that pkgmgr cannot have
    made for this repository stay, and the output names them.
12. **archive stays in its repository**: it deletes what it archived, so it
    works only on files of the repository around the current directory and
    through no symbolic link. Only an index the user names with *--readme* may
    lie elsewhere.
13. **Accepted limits**: the last fetch decides whether a commit is on a remote
    (asking the server would need the network for every item). *delete* does
    not notice commits that only a tag of this machine holds, nor a clone
    in no config that borrows its objects. Files that Git LFS or a line-ending
    rule changes on checkout, worktrees whose directory is gone, and git notes
    the server has too (a normal fetch does not bring them) make it refuse
    although nothing would be lost. Two stacks can still share volumes unseen:
    when another repository has a checkout in a folder of the same name, or
    when the compose file fixes a name that happens to be the folder's name.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["🔎 Model-led audit of every deleting command"]
        P1 --> P2["🧪 Each finding reproduced"]
    end
    P2 --> A1
    subgraph A["🛠️ A · Fixes"]
        A1["🧩 Rules for loss, stacks, merges and programs"]
        A1 --> A2{"🧪 New tests fail on the release, pass here?"}
        A2 -- "🔴 no: fix" --> A1
        A2 -- "🟢 yes" --> A3["🔍 Review by a second model"]
        A3 --> AF{"💬 Operator approves the commit?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> R1
    subgraph R["🚀 B · Rollout"]
        R1["📦 Release"] --> R2["📌 Pin the generated files of our own repositories"]
        R2 --> R3["🧹 First cleanup run, plan read before --apply"]
    end
    R3 --> D1["🏁 Hand-over"]
```

## Acceptance Criteria

### Worktrees

- [x] An ignored secret, checkout or unreadable directory keeps the worktree
      under *worktree cleanup* and *gc*, and the plan names it
      (*test_what_nothing_brings_back_keeps_the_worktree*,
      *test_an_unreadable_ignored_directory_keeps_the_worktree*).
- [x] An untracked directory that git cannot open keeps it as well, although
      git lists nothing of it
      (*test_an_unreadable_untracked_directory_keeps_the_worktree*).
- [x] A file that the *worktree-fini* hook writes keeps it, also an ignored
      secret (*test_fini_hook_output_keeps_the_worktree*).
- [x] Caches, dependencies and links do not keep it
      (*test_caches_dependencies_and_links_do_not_keep_it*).
- [x] Exactly the paths pinned as *worktree-disposable* may go
      (*test_a_pinned_path_may_go_and_no_other*,
      *test_a_pinned_path_below_an_ignored_directory_may_go*).
- [x] A mount at or below it keeps the worktree, also in a purge
      (*test_a_mount_below_the_worktree_keeps_it_even_in_a_purge*).
- [x] An edit that *git status* hides keeps it
      (*test_an_edit_git_status_hides_keeps_the_worktree*).
- [x] The git history of a submodule that was removed from it keeps it, and a
      purge names it
      (*test_the_history_of_a_removed_submodule_keeps_the_worktree*,
      *test_a_purge_names_the_history_of_a_removed_submodule*).
- [x] A rebase, merge or bisect that stopped half way keeps it
      (*test_a_stopped_rebase_keeps_the_worktree_with_its_autostash*).
- [x] A stack that is not stopped keeps it, and volumes go only with a merged
      branch (*test_a_stack_that_is_not_stopped_keeps_its_worktree*,
      *test_volumes_go_only_with_a_merged_branch*).
- [x] Volumes that another checkout may own stay, and the plan says what
      happens to them (*test_volumes_another_checkout_may_own_stay*,
      *test_volumes_of_a_checkout_with_the_same_folder_name_stay*,
      *test_the_plan_says_what_happens_to_the_volumes*).
- [x] *branch purge* names every commit and change that would be lost before it
      asks, and what stays with the reason
      (*test_the_commits_of_a_changed_worktree_are_counted*,
      *test_commits_only_the_server_has_are_counted*,
      *test_commits_and_changes_of_a_submodule_are_named*,
      *test_what_stays_is_named_with_its_reason_and_not_asked*,
      *test_what_nobody_can_check_stays_and_is_named*,
      *test_own_changes_beside_a_submodule_are_counted*,
      *test_a_checkout_in_the_worktree_is_named_and_watched*,
      *test_a_locked_worktree_in_the_worktree_keeps_it*).
- [x] What appears between the plan and the delete is kept
      (*test_a_secret_written_after_the_plan_keeps_the_worktree*,
      *test_work_added_while_the_purge_prompt_waits_is_kept*,
      *test_work_added_while_the_question_waits_is_kept*,
      *test_a_stack_started_after_the_plan_keeps_the_worktree*).
- [x] *branch tree* and *worktree orphans* give the same answer as the cleanup
      (*test_a_disposable_pin_reaches_the_tree*,
      *test_a_worktree_gc_would_keep_is_proposed_as_kept*).
- [x] *gc --risk low* keeps a scratch directory that holds a checkout at any
      depth (*test_a_checkout_deep_in_finished_scratch_is_kept*).

### Branches

- [x] A plan deletes nothing, also when a fetch would
      (*test_a_plan_deletes_no_branch_a_refspec_maps_to*,
      *test_a_plan_deletes_no_tag_that_is_only_here*).
- [x] A pull request into another feature branch is no proof of a merge
      (*test_a_pull_request_into_another_feature_branch_is_no_evidence*).
- [x] A pull request counts in the repository of origin and in one it is a fork
      of, and in no other (*test_a_merge_in_the_parent_of_origin_is_proof*,
      *test_a_merge_in_a_repository_that_is_no_parent_is_no_proof*).
- [x] A *--merged-into* REF that is not exactly one branch refuses the
      repository
      (*test_a_ref_that_is_not_exactly_one_branch_refuses_the_repository*).
- [x] A *--merged-into* branch is protected in every plan
      (*test_a_merged_into_branch_is_protected_in_a_non_local_plan_too*).
- [x] *branch close* loses no commit, neither one made or pushed meanwhile nor
      one behind a tag of the same name
      (*test_a_commit_made_while_closing_survives*,
      *test_a_commit_pushed_while_closing_survives*,
      *test_a_tag_of_the_same_name_is_not_what_gets_merged*,
      *test_a_merge_that_did_not_land_keeps_the_branch*).
- [x] *branch close* pushes nothing else that only the local base has
      (*test_commits_only_the_local_base_has_are_not_pushed_with_it*).
- [x] *branch drop* refuses what was never pushed, also with *-f*, and its
      question counts the commits that no other branch or tag has
      (*test_work_that_was_never_pushed_stays*,
      *test_the_question_counts_the_commits_that_would_be_lost*).
- [x] Commits only origin has stop both
      (*test_commits_only_origin_has_stop_both*).
- [x] A no or a closed input leaves the branch and exits 1
      (*test_a_no_or_a_closed_input_changes_nothing_and_fails*).
- [x] A broken repository does not stop the others, and the run exits 2
      (*test_a_broken_repository_does_not_stop_the_others*).
- [x] An *--apply* that could not read something exits 1 after the rest; a plan
      and a machine without docker do not
      (*test_a_failed_fetch_fails_the_run_but_not_the_plan*,
      *test_docker_that_does_not_answer_fails_the_run_after_the_rest*,
      *test_an_unreadable_mount_table_fails_the_run*,
      *test_a_host_without_docker_is_no_failure*).
- [x] What the run could not have taken, or took after a yes, is not left out
      (*test_a_worktree_only_fails_a_run_that_could_have_taken_it*,
      *test_a_purge_that_took_what_nobody_could_read_succeeds*).

### Working copies, links and files

- [x] *delete* refuses unsaved work before it asks, names it and exits 1
      (*test_changed_and_untracked_files*, *test_a_stash*, *test_git_notes*,
      *test_commits_on_no_remote*, *test_a_linked_worktree*,
      *test_a_clone_inside_it*, *test_an_ignored_secret*,
      *test_a_mounted_directory*, *test_a_submodule*,
      *test_the_history_of_a_removed_submodule*,
      *test_a_stopped_operation*,
      *test_a_repository_that_lends_its_objects_stays*,
      *test_a_remote_that_goes_with_the_repository_saves_nothing*).
- [x] It removes only the folder it looked at
      (*test_a_folder_that_changed_places_after_the_check_stays*).
- [x] It refuses what nobody can check
      (*test_a_directory_that_is_no_git_repository*,
      *test_a_repository_git_cannot_read*,
      *test_a_symbolic_link_to_a_repository*).
- [x] Work that lands while the question waits is kept
      (*test_work_that_lands_while_the_question_waits*).
- [x] Without a terminal nothing is deleted and the exit code is 1
      (*test_deleting_without_a_terminal_deletes_nothing_and_fails*).
- [x] *deinstall* asks once per repository, and a no changes nothing there
      (*test_the_question_names_both_links_and_make*,
      *test_no_skips_the_links_and_make*,
      *test_the_next_repository_is_asked_about_after_a_no*).
- [x] Links of another repository or another tool stay and are named
      (*test_an_alias_link_to_another_repositorys_link_stays*,
      *test_an_alias_link_into_another_repositorys_directory_stays*,
      *test_a_link_another_tool_made_stays_and_is_named*).
- [x] *archive* changes nothing through a link or outside the repository
      (*test_a_linked_directory_or_parent_is_refused*,
      *test_a_directory_outside_the_repository_is_refused*,
      *test_a_linked_index_is_written_only_when_named*).
- [x] One failure ends in exit 1 after every other repository was attempted
      (*test_a_failure_ends_in_exit_code_1_after_every_repository*,
      *test_a_stuck_link_fails_after_every_repository*,
      *test_its_failure_fails_after_every_repository*).

### Programs

- [x] *worktree up* and the cleanups start no program that the repository's
      config names (*test_local_alternate_refs_command_skips_the_fetch*,
      *test_checkout_runs_no_config_hook*).
- [x] A remote on the same machine with a hook keeps its branches, also when
      the hook appears after the plan (*test_a_remote_with_a_hook_keeps_its_branches*,
      *test_a_hook_planted_after_the_plan_stops_the_item*).

### Tests

- Unit: the rules for merges, remotes, risk classes and prompts on their own.
- Integration: every command above against real repositories with a bare
  origin in a temporary directory; docker and gh are fakes.
- E2E: n/a: a test would have to delete real worktrees and containers of the
  machine it runs on.
