# 017 - Older releases in files of their own

## User Story

A changelog grows with every release. After thirty of them nobody finds the
newest one in it, and each release looks different, so a reader cannot see at a
glance what is new, what is repaired and who made it.

As somebody who releases with pkgmgr, I want the newest releases in
*CHANGELOG.md* and every older one in a file of its own, and I want pkgmgr to
refuse a text that does not have the agreed form, so that the changelog stays
short without work by hand and always reads the same.

## Decisions

Status: proposal of an agent, open until the operator confirms it.

The operator confirmed the form of the text and the split between the tools as
requirement 046 of *infinito-nexus/quality* on 2026-12-28 (decision
886b8d34135963d6). Its decision 8 gives the archive to `pkgmgr release`. The
points below are what an agent made of that part.

1. **The folder is the switch.** Archive and form apply where *docs/changelog/*
   exists. A repository without it sees no difference. Rejected: an option or a
   setting, because the folder has to be there anyway.
2. **Seven releases stay**, counted from the top of the file. Each older one
   gets *docs/changelog/MMM.mmm.ppp-YYYY-MM-DD.md*, with three digits for each
   number, and *CHANGELOG.md* ends with a list of these files, the highest
   version first. The names, the list and the text of a file are those of the
   tool in *infinito-nexus/core*, so its files stay as they are. The text moves
   unchanged, so a relative link in it leads nowhere from there. Rejected: to
   write such links anew, because then the same text would differ between the
   file, the tag and that tool.
3. **It happens in the release commit**, for the release in one step and for
   *--prepare*. *--finish* writes no file: the pull request brought them.
4. **Nothing gets lost and nothing stands twice.** pkgmgr stops before its
   first change when a release would stand twice, replace another text, get a
   file that git ignores, or has no date for its file. It also stops when a
   section that is no release would move with the one above it, when a code
   block hides where a release starts, or when the list holds a line that
   writing it anew would lose. Rejected: to keep the file and
   drop the entry, because then a text could be lost without a word. The
   addresses of links at the end stay, and a file gets those it refers to.
5. **The archive is what git knows.** A file there that git does not know, or
   that was deleted without staging that, stops the release, because the list
   would name something else than the commit holds. So does a folder behind a
   symbolic link.
6. **pkgmgr checks the form and writes nothing itself.** The message names each
   line and what to write there. Without a text there is no release where the
   folder exists, because `Release X.Y.Z` names nobody.
7. **--finish checks the form too**, because it writes the text into the tag. A
   release whose tag the server has already goes on without that check.

## The form of a text

One sentence stands first. Below it come these groups, in this order and only
those that have a point: ⚠️ Breaking, ✨ Added, 🔧 Changed, 🐛 Fixed, 🔒 Security,
🗑️ Removed, ⬆️ Upgrade notes, 👥 Contributors. The last one is always there, and
each of its points links to an *https://* address. The other groups have at most
25 points together.

```text
READMEs now welcome you: quality checks picture, diagram and length.

✨ Added:

- README: a missing picture or diagram is reported

👥 Contributors:

- [Kevin Veen-Birkenbach](https://veen.world): README
```

## Approach

```mermaid
flowchart TD
    subgraph A["📝 A · Before the first change"]
        A1["✍️ Text of the release"] --> A2{"📁 docs/changelog/ there?"}
        A2 -- "🟢 yes" --> A3{"📏 Form right?"}
        A3 -- "🔴 no" --> A4["✋ Each line is named"]
        A4 --> A1
        A3 -- "🟢 yes" --> A5{"🔎 Every release in one place?"}
        A5 -- "🔴 no" --> A6["✋ The release is named"]
    end
    A2 -- "⚪ no" --> B3
    A5 -- "🟢 yes" --> B1
    subgraph B["📦 B · Release commit"]
        B1["🗂️ Older releases get their files"] --> B2["📋 The list is written anew"]
        B2 --> B3["💾 Commit and tag"]
    end
    B3 --> C1{"🚦 Did a step fail?"}
    C1 -- "🔴 yes" --> C2["↩️ Files and entry are taken back"]
    C1 -- "🟢 no" --> C3["🏁 Pushed"]
```

## Acceptance Criteria

### Archive

- [x] The release commit moves every release beyond the seventh into its file
      and holds nothing else
      (*test_the_release_commit_moves_what_lies_beyond_the_seventh*,
      *test_the_seventh_release_moves_none*).
- [x] *--prepare* stages the files, and *--finish* tags the merge that brought
      them (*test_a_prepared_release_brings_the_files_and_is_finished*).
- [x] The first run moves all older releases at once, each later run one
      (*test_the_first_run_moves_all_at_once_and_each_later_run_one*).
- [x] After each run every release stands exactly once, and the list names each
      file once (the same test,
      *test_the_list_is_written_anew_wherever_and_however_it_stood*).
- [x] A page below *docs/changelog/details/* is not moved and not listed
      (*test_a_page_with_details_is_no_archived_release*).
- [x] Without *docs/changelog/* the files are the same, byte for byte
      (*test_without_the_folder_only_the_entry_is_new*).
- [x] A release that would get lost or stand twice stops before the first change
      (*RefusedMoveTests*,
      *test_a_release_that_would_get_lost_or_doubled_is_refused*).
- [x] What is no release does not move or go away with one
      (*test_a_section_that_would_move_with_a_release_is_refused*,
      *test_a_line_the_new_list_would_lose_is_refused*,
      *test_a_release_in_a_code_block_is_refused*,
      *test_the_addresses_of_links_stay_and_go_along_with_their_release*).

### Every reader finds a release again

- [x] *--finish* finds the entry, the merge that brought it and the tested tip
      of a branch (*test_a_prepared_release_brings_the_files_and_is_finished*,
      *test_the_tested_tip_of_a_merged_branch_gets_the_tag*), and goes on after
      a stop (*test_finish_goes_on_with_a_tag_the_server_has*).
- [x] *--finish* names a release that waits for its tag also when it has moved
      (*test_finish_names_a_moved_release_that_waits_for_its_tag_too*).
- [x] *--retry*, *publish*, *version* and a second *--prepare* do what they did
      (*test_retry_sends_the_release_with_its_files*,
      *test_publish_takes_the_tag_of_a_release_with_an_archive*,
      *test_the_version_of_the_changelog_is_the_newest_one*,
      *test_a_second_prepare_is_refused_as_before*).
- [x] A failed release and a failed *--prepare* take the files back
      (*TakenBackTests*).

### Form

- [x] A text of another form is refused in the release, in a preview and with
      *--prepare*, and nothing has changed
      (*test_a_text_of_another_form_is_refused_before_a_change*,
      *test_a_text_that_loses_its_form_in_the_changelog_is_refused*).
- [x] The message names the line and what to write there, for each rule of the
      form (*FormTests* in *test_changelog_form.py*).
- [x] The editor opens again until the text has the form
      (*test_the_editor_opens_again_until_the_text_has_the_form*).
- [x] *--finish* gives no tag to an entry of another form
      (*test_finish_gives_no_tag_to_an_entry_of_another_form*).
- [x] The same text stands in *CHANGELOG.md* and in the tag, and line by line in
      the Debian and RPM changelogs
      (*test_the_same_text_stands_in_all_four_places*), and the package tools of
      the supported distributions read it, emoji included (*PackageToolTests*).
- [ ] The operator has confirmed this requirement.
- [ ] One repository has taken the form and was released this way.

### Tests

- Unit: the names, the list and the split of a changelog, and each rule of the
  form.
- Integration: a release, its failure, its retry and its finish, with local
  servers.
- Container: the Debian and RPM tools of the base images read a released text.
- E2E: n/a: only text files are read and written, and the push is the one of
  before.
