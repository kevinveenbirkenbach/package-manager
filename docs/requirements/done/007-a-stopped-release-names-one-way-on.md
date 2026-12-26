# 007 - A stopped release names one way on

## User Story

A release has many steps, and each of them can fail. Until now somebody then sat
in front of a half finished release and had to know git well to get out of it.
From now on a release that stops takes back what it has made, or its message
names the command that goes on.

## Decisions (2026-12-24, taken without a question, open for the review)

1. **While no server has the version, everything goes back**: when a hook, the
   signature, the tag or the disk fails, or somebody presses Ctrl-C before the
   push, the run removes its tag, its commit and its text from the files. A
   second Ctrl-C does not stop it. The message ends with the command that tries
   again in this directory, with the text from the editor in it. Rejected:
   keeping the commit and printing how to drop it (the user has to understand
   git, and until now the next release skipped a version); releasing in a second
   checkout (hooks, editor and signature would run somewhere else).
2. **Only what this run has made goes back**: when somebody has already put work
   on top of the release commit, or gave it a branch or tag, it stays, and the
   message names the *git revert* that takes back only the version. A file that
   changed after the release wrote it stays as it is, and so does what somebody
   else has staged; the printed command asks for each part. No printed command
   throws away an edit without asking,
   also when somebody runs it twice or has committed since. When somebody
   switched to another branch, no tag is set. Rejected: *git reset --hard* and
   *git stash* (both reach work of others).
3. **As soon as a server has the version, nothing goes back**, also when one
   does not answer; the message then says which one. Ctrl-C during the push
   counts the same, because no server is asked after it. The message names
   *release --retry* with the directory and with what was asked for after the
   push. Rejected: deleting the tag on the server (somebody can have it
   already).
4. **When somebody else pushed the branch meanwhile**, the server refuses this
   release for good. As long as no server has the version, the run takes it
   back. When every server had taken it before, *--retry* pushes nothing and
   does the rest; when one misses the tag, the message names the command that
   sends it. A tag of the same name that somebody else made counts as their
   push, not as this version. Rejected: merging the new commits (nobody has
   tested that state).
5. **The release commit holds only the files the release writes**, and what the
   hooks of the repository add. Edits of other files stay uncommitted. When one
   of its own files changes before the first write, the release stops. The same
   holds for a link that leads a file it writes out of the repository. Rejected:
   one more check for a clean checkout before *commit --all* (somebody can still
   edit a file between the check and the commit).
6. **--retry --close closes the branch**, with the same question as the first
   run. The printed command names the tree of its version, so it closes nothing
   when another release is checked out by then. Rejected: naming *branch close*
   as a second command.
7. **Publishing tries every repository** and ends with one command for exactly
   those that are missing. Rejected: a file that remembers them (one more state
   that can be wrong).
8. **When only the tag *latest* cannot be moved** (it always marks the newest
   version), every way to release uses the same code and the same words, and the
   exit code stays 0, because the release is done. The tags of the server decide
   which version is the newest. Rejected: exit code 1 (a script would repeat a
   finished release).
9. **A printed git command contains its directory**, so that it cannot hit
   another repository when it is pasted elsewhere; for a pkgmgr command the
   message says where to run it. Rejected: naming the directory only beside git
   commands too (a copied line loses it, and some of them move commits or tags).

10. **What goes out is the release and nothing else**: when somebody switches
    the branch or commits between the tag and the push, nothing is pushed; between
    the push and the upload, the message names the commands that upload the right
    version, and *--close* keeps the branch. It merges the released commit, never
    the branch as it is by then. Rejected: checking only once at the start (a
    signature can wait minutes for its passphrase).

No option or command is new. What stays: a process that is killed, or a power
cut, leaves what was made until then. An edit in the milliseconds between the
last look at a file and git taking it into the commit goes along.

## Approach

```mermaid
flowchart TD
    A["🏁 release"] --> B{"✏️ Files as checked?"}
    B -- "🔴 no" --> S["🛑 Stop, nothing written"]
    B -- "🟢 yes" --> C["📝 Files, commit, signature, tag"]
    C -- "🔴 fails" --> D{"👥 Somebody put work on top?"}
    D -- "🟢 no" --> E["↩️ Nothing left: one command tries again"]
    D -- "🔴 yes" --> F["🧷 It stays: git revert"]
    C -- "🟢 done" --> P["⬆️ Push branch and tag"]
    P -- "🔴 refused, server has newer commits" --> D
    P -- "🔴 refused otherwise" --> R["🔁 release --retry"]
    P -- "🟢 done" --> L["🏷️ latest, upload, close"]
    L -- "🔴 fails" --> W["➡️ Release done: one command for the rest"]
```

## Acceptance Criteria

One command proves all of them; it needs *ssh-keygen*, without which the signed
releases are skipped:

```bash
PYTHONPATH=$PWD/src python -m pytest -q tests/integration/release tests/integration/publish tests/unit/pkgmgr/actions/release
```

### Nothing is left

- [x] After a failed signature HEAD, files and tags are as before, and the
      printed command releases the same version, whatever a hook writes into the
      message of the commit (*test_a_failed_signature_leaves_nothing*). The same
      holds for a tag that cannot be set, a refused commit and a full disk
      (*test_a_refused_tag_commit_or_file_leaves_nothing*), for Ctrl-C while git
      signs, commits or sets the tag, also when a hook gave the commit another
      subject (*test_an_interrupted_step_leaves_nothing*)
      and for a branch that somebody pushed meanwhile, also with a release of
      the same version (*test_a_release_that_the_server_outran_leaves_nothing*).
      A second Ctrl-C does not stop it
      (*test_a_second_interrupt_does_not_stop_the_way_back*).
- [x] The text from the editor is part of the printed command, also for
      *--prepare* (*test_the_text_from_the_editor_goes_with_the_command*) and
      when it starts like an option
      (*test_a_text_like_an_option_goes_with_the_command*). An empty text is not
      (*test_an_empty_text_is_not_part_of_the_command*).
- [x] A release that somebody outran on a fork leaves nothing either
      (*test_a_release_that_a_fork_outran_leaves_nothing*), and a branch without an
      upstream knows the versions of the server
      (*test_a_branch_without_an_upstream_knows_the_tags_of_the_server*).
- [x] After Ctrl-C in *--prepare* the staged changes of the user are staged as
      before (*test_an_interrupted_prepare_keeps_what_was_staged*).
- [x] A changelog that git does not have gets its old content back
      (*test_a_changelog_that_git_does_not_have_yet_is_put_back*), and so does
      the file behind a link
      (*test_the_file_behind_a_link_is_released_and_put_back*). A file that the
      disk has no room for is not cut off
      (*test_a_disk_without_room_leaves_the_file_as_it_was*).

### Work of others stays

- [x] What somebody edits or stages while the editor is open is in no release
      commit and still there
      (*test_what_somebody_changes_meanwhile_is_not_released*). A changed
      release file or a new commit stops the release before its first change
      (*test_a_release_file_that_changes_meanwhile_stops_the_release*), and so
      does a link out of the repository
      (*test_a_file_outside_of_the_repository_is_not_changed*). A shared
      *flake.nix* without a version is no reason to stop
      (*test_a_shared_file_without_a_version_does_not_stop_a_release*).
- [x] What a hook adds to the release commit leaves a clean checkout
      (*test_what_a_hook_adds_is_released_and_stays*). When a later step fails,
      the printed command asks for it (*test_what_a_hook_changed_is_asked_for*),
      as for every other edit that would stop the next try
      (*test_what_somebody_changed_before_a_failure_is_asked_for*), but never
      offers to delete a new file that the hook only took along
      (*test_a_new_file_that_a_hook_takes_is_not_offered_for_removal*).
- [x] A release commit that somebody built on stays, and the printed command
      takes back only the version
      (*test_a_release_commit_that_somebody_built_on_stays*). So does one whose
      message somebody changed (*test_a_message_that_somebody_amended_stays*),
      and another branch that somebody switched to gets no tag
      (*test_a_branch_that_somebody_switched_to_gets_no_tag*). Work on a
      detached HEAD gets a branch before the printed command leaves it
      (*test_work_on_a_detached_head_gets_a_branch*), or stops it
      (*test_the_way_back_leaves_no_work_without_a_branch*). A commit of
      somebody else stays too
      (*test_a_commit_that_somebody_made_before_the_release_one_stays*,
      *test_a_commit_in_the_place_of_the_release_one_stays*), and so does an
      edit in a file that the release had written
      (*test_a_change_after_the_version_was_written_is_kept*), also while
      another git command locks the index
      (*test_an_index_that_is_locked_costs_no_edit*) and whatever the file is
      called (*test_odd_names_of_files_are_taken_as_they_are*).
- [x] An edit that somebody makes while the release is still writing its files is
      kept (*test_an_edit_between_two_files_is_kept*), and it stops the release
      when it is in a file that is still to be written
      (*test_an_edit_while_the_changelog_is_checked_stops_the_release*). A file
      that the release writes twice goes back too when only the second time fails
      (*test_a_second_text_that_does_not_fit_leaves_nothing*). What somebody
      stages in one of them stays staged, before the release has staged its own
      text
      (*test_what_somebody_stages_before_the_release_does_stays_staged*) and
      after it, also while another git command locks the index
      (*test_what_somebody_stages_after_the_release_did_stays_staged*); the same
      holds for a file that somebody takes out of git
      (*test_a_file_that_somebody_took_out_of_git_stays_out*). The printed
      command also takes back a changelog that the release has made
      (*test_a_new_changelog_with_staged_work_goes_with_the_command*). The
      printed *git revert* goes to the released branch first
      (*test_the_way_back_works_on_the_released_branch_only*).
- [x] A branch that somebody switches to before the push is not pushed
      (*test_a_switch_before_the_push_sends_nothing*), a commit made before the
      upload is no part of it (*test_a_commit_before_the_upload_is_no_part_of_it*),
      and *--close* merges neither
      (*test_unfinished_work_is_not_closed_with_the_branch*), nor one that is
      made while it closes (*test_a_commit_made_while_closing_is_not_merged*).
- [x] A tag that a server has is never deleted
      (*test_a_tag_that_a_server_has_is_never_deleted*).

### One command goes on

- [x] After a refused push the printed *release --retry* pushes, publishes and
      closes the branch
      (*test_a_retry_closes_the_branch_that_a_refused_push_kept*), after a
      refused upload too
      (*test_a_failed_upload_keeps_the_release_and_the_branch*). It asks before
      it closes (*test_a_retry_asks_before_it_closes*) and repeats
      *--no-publish* (*test_a_retry_repeats_that_nothing_is_published*). After
      Ctrl-C the upload and the closing name their command as well
      (*test_an_interrupted_upload_or_closing_names_the_way_on*). The printed
      command closes no branch of another release
      (*test_a_printed_retry_closes_no_branch_of_another_release*) and still
      names the way on after a new commit
      (*test_a_printed_retry_names_the_way_on_after_a_new_commit*). When only
      origin still has the branch, it deletes it there, unless it has other
      commits by then (*test_a_branch_that_only_origin_keeps_is_deleted_there*),
      also when origin was behind
      (*test_a_branch_that_is_behind_on_origin_is_deleted_there*). A branch that
      somebody renamed meanwhile is not deleted
      (*test_a_branch_that_was_renamed_meanwhile_is_not_deleted*).
- [x] When somebody else has pushed the branch by then, *--retry* names the
      command that takes the release back, keeps what is staged and changes
      nothing the second time
      (*test_a_retry_that_the_server_outran_names_the_way_back*), also when they
      pushed only a tag of the same name
      (*test_a_retry_with_a_tag_that_is_taken_names_the_way_back*), but not when
      the name of their branch only ends the same
      (*test_a_branch_whose_name_only_ends_the_same_is_another_one*), or when
      the tag marks a commit that is no release commit
      (*test_an_outrun_tag_on_real_work_names_no_reset*). A version that the
      server has already is still published
      (*test_a_retry_publishes_although_the_branch_has_moved_on*), and a mirror
      that misses it gets it with the printed command
      (*test_a_mirror_that_the_branch_passed_by_gets_the_tag*); one that has
      another tag of the same name keeps it
      (*test_a_mirror_with_another_tag_gets_no_command*), and a server that gets
      no push may miss it (*test_a_server_that_gets_no_push_may_miss_the_tag*).
      One that does not answer is named
      (*test_a_silent_server_is_not_said_to_have_the_tag*). When only the
      tag came to the server, the printed command merges its commit
      (*test_a_tag_that_came_without_its_commit_names_the_merge*). A fork gets
      its push whatever origin has
      (*test_a_retry_pushes_to_a_fork_whatever_origin_has*).
- [x] A version that was refused and has newer commits on top is sent with the
      command that *--retry* prints
      (*test_a_version_below_a_newer_commit_is_sent_with_the_command*).
- [x] The commands for a main branch that a server refuses move no other branch
      (*test_the_release_commit_gets_there_with_the_printed_commands*).
- [x] When only *latest* is refused, the one-step release, *--retry* and
      *--finish* print the same words, and the commands in them move it
      (*test_every_release_says_the_same_when_only_latest_is_refused*). It stays
      with a newer version of the server
      (*test_latest_is_left_to_a_newer_version_of_the_server*).
- [x] When a server refuses one of several uploads, the others are published,
      and the printed command publishes the missing one
      (*test_the_printed_command_publishes_what_the_server_refused*). The others
      are published after a full disk as well
      (*test_a_full_disk_does_not_stop_the_others*).
- [x] When the push is refused because the git config of the repository names a
      program, finding the way on does not run that program either
      (*test_a_refused_config_runs_no_program*,
      *test_a_config_that_changes_meanwhile_runs_no_program*), and no printed
      command names a remote that git would read as an option
      (*test_no_command_names_a_remote_that_is_an_option*).
- [x] A branch whose name git would read as an option, or that does not print
      as it is, stops the release before its first change, and the message names
      the command that renames it
      (*test_a_branch_that_no_command_can_name_is_not_released*).

### Tests

- Unit: the retry with its options, and what *pkgmgr release* hands on.
- Integration: the real command against local servers over SSH, and a local
  upload server, each of which refuses at one step. The printed commands run in
  them as they are, from another directory.
- E2E: n/a: it would need a server on the internet that refuses on demand.
