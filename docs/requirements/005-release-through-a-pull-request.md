# 005 - A release goes through a pull request

## User Story

The main branch should change only after somebody could look at the change and
the tests ran. Until now *pkgmgr release* wrote the new version number straight
to main, so a rule that protects main would stop every release. From now on the
version number travels inside the pull request, and after the merge pkgmgr only
puts the version tag on it.

As a maintainer, I want to release without ever pushing to main, so that the
rule "main changes only through a pull request" holds for everybody, also for
me.

## Decisions (2026-12-23, confirmed with the approval of this file)

1. **Two steps**: *pkgmgr release minor --prepare* writes the version files and
   the changelog entry into the checkout and stages them; it commits, tags and
   pushes nothing. After the merge *pkgmgr release --finish* sets the tag,
   moves *latest* and publishes. Rejected: a release pull request that pkgmgr
   opens on its own (one more complete CI run per release; whoever wants one
   prepares in a new branch).
2. **The changelog is the source**: the newest entry of *CHANGELOG.md* names the
   version and the text of the tag. Every release writes it, also where there is
   no *pyproject.toml*. Rejected: naming the version again at *--finish* (two
   places that can disagree).
3. **The tag marks the commit of main that brought the entry**, also when main
   has moved on since. Everything is checked in that commit, not in the newest
   one. When its files name two versions, or a later pull request changed the
   entry, the tag marks the first later commit where the files agree and the
   entry reads as it does now, so that nothing the text names is missing. With
   *--expect-tree* it marks the first of them with that tree, which also covers
   a pull request that GitHub rebased into several commits.
   Rejected: the newest commit of main (it can hold changes the changelog does
   not name).
4. **Only the tag goes to the server that has the rule.** Mirrors get main and
   the tag, as before. *latest* moves last, so as long as it does not mark the
   tagged commit, the same command goes on where the release stopped.
5. **The server decides what is released**: *--finish* pulls main first, before
   it shows a preview, and compares the commit and the released versions with
   the server itself. That server is *origin*; where main belongs to another
   remote, as in a fork, *--finish* stops. Rejected: trusting the last fetch (a
   preview would then judge the state before the merge); guessing which remote
   of a fork is meant (the tag would end up where nobody looks for it).
6. **The repository says that its main is closed**: when
   *.github/repository.yml* protects the default branch from everybody, admins
   included, and asks there for a pull request or for checks, *release* on main,
   *release --close* and *branch close* stop before their first change and name
   the way that works. Where only the server knows the rule, or the file exempts
   somebody from it, its refusal leaves nothing online, and the output prints
   the commands that still bring the commit to main. *pkgmgr push* needs no stop
   of its own, because nothing else has happened when git refuses it. Rejected:
   asking GitHub before every release (only an admin may read the protection of
   a branch). Changed on 2026-12-27, 08:06 UTC, in message d5758ec0371d4f0c: the
   one-step release asks GitHub for the rulesets of the branch and stops when
   they take changes only through a pull request and the user may not bypass
   them.
7. **The one-step release stays** for repositories without the rule, and for a
   branch that a pull request brings to main afterwards. The tag of such a
   branch is online before its checks ran, which the two steps avoid.

## Approach

```mermaid
flowchart TD
    subgraph A["🌿 A · In the pull request"]
        A1["✏️ Change and its tests"] --> A2["📝 release minor --prepare"]
        A2 --> A3["📦 One commit, one push"]
        A3 --> A4{"🧪 CI green, review done?"}
        A4 -- "🔴 no: fix" --> A1
    end
    A4 -- "🟢 yes" --> B1
    subgraph B["🏷️ B · After the merge"]
        B1["🔀 Merge on GitHub"] --> B2["🏁 release --finish"]
        B2 --> B3{"🔎 Entry new, version higher, tree as audited?"}
        B3 -- "🔴 no" --> B4["🛑 Stop, nothing tagged"]
        B3 -- "🟢 yes" --> B5["🏷️ Tag, latest, upload"]
    end
    B5 --> C1
    subgraph C["🔒 C · The rule"]
        C1["⬆️ This version is installed"]
        C1 --> C2["🧰 Release skill and rows use both steps"]
        C2 --> C3{"💬 Operator switches the rule on?"}
        C3 -- "👍 yes" --> C4["🔒 repo configure --apply, one by one"]
    end
```

## Acceptance Criteria

### Prepare

- [x] *release minor --prepare* changes only the files a release writes, also a
      module that holds the version, and stages them beside other staged
      changes; HEAD and the server stay as they were
      (*test_the_version_is_staged_beside_the_change*).
- [x] It exits 1 and changes nothing while the server has no tag for the newest
      entry of *CHANGELOG.md*: that version is prepared already
      (*test_a_prepared_version_is_not_written_twice*), or it was released
      without one, and the output says how to set it
      (*test_a_version_released_without_a_tag_gets_one_first*).
- [x] It exits 1 and changes nothing when one of its files has changes that are
      not staged (*test_unfinished_edits_are_not_staged*), was deleted without
      staging that (*test_a_deleted_file_with_the_version_is_noticed*) or is
      reached through a symbolic link
      (*test_a_link_is_not_staged_in_place_of_the_version*), when
      *pyproject.toml* or *Cargo.toml* declares a version it cannot replace
      (*test_a_version_file_that_cannot_be_written_stops_all*), or when the text
      is refused (*test_a_refused_text_leaves_no_version_behind*); it leaves out
      what git ignores (*test_a_lock_file_that_git_ignores_stays_out*).

### Finish

- [x] *release --finish* on main sets the annotated tag on the commit that
      brought the newest entry, with the text of that entry; the server refuses
      every push to main and still gets it, and mirrors get main and the tag
      (*test_the_merged_commit_gets_the_tag_on_every_server*).
- [x] At a terminal it pulls before the preview, and a no leaves no tag
      (*test_at_a_terminal_the_question_comes_after_the_pull*).
- [x] It exits 1 and tags nothing when the server has the version already
      (*test_each_version_is_released_once*), when the checkout is not the main
      branch of the server or *--expect-tree* names a tree no commit has
      (*test_only_the_audited_main_of_the_server_is_released*), when main belongs
      to another remote (*test_a_main_of_another_remote_is_not_released*), when
      two entries wait for a tag, of two versions
      (*test_two_versions_that_wait_are_named_and_none_is_skipped*) or of the
      same one (*test_two_entries_of_the_same_version_are_joined_first*), and
      when a shallow clone does not show the commit
      (*test_a_shallow_clone_does_not_guess_the_commit*).
- [x] When a later pull request adds to the entry, the tag marks that one
      (*test_the_merge_that_completed_the_entry_gets_the_tag*).
- [x] While the entry has no text or cannot be read, *pyproject.toml* is not
      valid, or that file or a packaging file names another version, it tags
      nothing; after a correction the corrected commit gets the tag
      (*test_the_first_commit_whose_files_agree_is_released*,
      *test_a_changelog_that_cannot_be_read_can_be_corrected*,
      *test_every_file_that_names_a_version_has_to_agree*), also when the
      version stands in a module that moved
      (*test_the_module_of_the_version_is_read_in_the_same_commit*).
- [x] When main has moved on, the tag marks the earlier commit, nothing is
      uploaded, and the exit code is 1; the two commands the output names upload
      it (*test_what_was_merged_later_is_not_part_of_the_release*).
- [x] Of the commits of a rebased pull request the one with the audited tree gets
      the tag
      (*test_the_audited_commit_of_a_rebased_pull_request_gets_the_tag*).
- [x] After the server or a mirror refused the push, the same command sends the
      same tag, moves *latest* and publishes
      (*test_after_a_refused_push_the_same_command_goes_on*), also from a main
      without an upstream
      (*test_a_main_without_an_upstream_gets_the_tag_of_the_server*) and for a
      version that somebody tagged by hand
      (*test_a_version_tagged_by_hand_is_finished*), unless the changelog or
      *pyproject.toml* of that commit names another one
      (*test_a_tag_that_marks_another_version_is_not_finished*); a packaging file
      that lags behind does not stop it, because no pull request can change the
      commit of a tag any more; a tag of that name on another commit is never
      moved
      (*test_a_tag_that_is_only_here_is_not_moved*). Which release is the latest
      follows from the tags of the server alone
      (*test_only_the_tags_of_the_server_decide_what_is_latest*).
- [x] Both steps have a preview that changes nothing
      (*test_a_preview_changes_nothing*) and prints what the repository says
      without letting it steer the terminal
      (*test_words_of_the_repository_do_not_steer_the_terminal*); options that do
      not fit a step exit with 2
      (*test_options_that_do_not_fit_together_release_nothing*).

### A closed main

- [x] With a *.github/repository.yml* that closes the default branch, *release
      patch* on main, *release patch --close* and *branch close* exit 1 before
      the first change and name the way that works
      (*test_commands_that_push_main_stop_before_the_first_change*); a rule that
      exempts somebody stops nothing here
      (*test_only_a_rule_that_holds_for_everybody_closes_main*), nor does a rule
      for another default branch
      (*test_the_rule_of_the_default_branch_closes_only_that_one*).
- [x] Where only the server refuses main, *release patch* leaves nothing online,
      also on no mirror (*test_a_refused_main_goes_to_no_mirror*), and the
      printed commands bring the same commit through a pull request, also
      when GitHub squashes it; they drop the local commit only after its branch
      is online (*test_the_release_commit_gets_there_with_the_printed_commands*).
      They are not printed when only a mirror refused
      (*test_a_mirror_that_refuses_main_needs_only_a_retry*) or main goes to
      another remote (*test_a_main_that_goes_to_another_remote_needs_only_a_retry*).
- [x] A branch is still released in one step there
      (*test_a_branch_is_still_released_in_one_step*).

### Rollout

- [x] pkgmgr's own next release goes through both steps.
- [ ] *kvb-release-cut* and the merge row use both steps before the first
      repository gets the rule.

### Tests

- Unit: the newest entry of a changelog, also below an unreleased one, without
  text and in a file that names no version
  (*test_the_newest_version_comes_with_its_own_text_only*), and the options of
  each step.
- Integration: prepare, commit, merge and finish against local servers over SSH,
  one of which refuses main; every stop of the lists above.
- E2E: n/a: a container has no GitHub repository of its own; pkgmgr's next
  release through both steps is the proof.
