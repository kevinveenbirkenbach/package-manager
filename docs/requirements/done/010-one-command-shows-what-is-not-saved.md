# 010 - One command shows what is not saved yet

## User Story

At the end of the day nobody knows in which of fifty repositories something is
left that exists only on this computer. Today *pkgmgr status* prints pages of
text and still keeps quiet about a stash or a forgotten branch. From now on
*pkgmgr unsaved* prints one line for each place that holds such work, says what
it is, and names what it did not check.

As a developer with many repositories, I want one short answer to "is anything
only here?", so that I can close the computer in the evening, or know what to
look at before I give it away.

## Reason: what happens today

Tried on 2026-12-24 with version 2.22.0 and 49 repositories. Seven of them held
work that was on no server. The repository *r17* had a stash, *r20* a branch
that was never pushed.

| Command | What it shows | What is missing |
| --- | --- | --- |
| *pkgmgr status* with a filter for the 49 | 263 lines | The stash in *r17* and the branch in *r20*. Both read "nothing to commit, working tree clean". |
| *pkgmgr branch tree* | 3249 lines of JSON | A stash. No line of the output has the word. |
| *pkgmgr gc --report --all* | linked worktrees with edits | An edited file in the main folder of a repository. |
| *pkgmgr delete --all --list* | All seven, each with its reason, in 1.9 s | JSON and an exit code. And nobody looks for this answer below *delete*. |

So most of the check exists. It is the function *unsaved_work* in
*src/pkgmgr/actions/repository/guards/unsaved.py*, and only *delete* calls it.

**How sure is it that somebody needs this?** Sure for the developer. A question
on Stack Overflow, [how to manage many
repositories](https://stackoverflow.com/questions/816619/managing-many-git-repositories),
had 124 votes and 80,000 views on 2026-12-24. One person uses such a command
[at the end of the day](https://news.ycombinator.com/item?id=19074808), another
one ["all the time"](https://news.ycombinator.com/item?id=30649022). Against it:
one person answers such a tool with [a line of
shell](https://news.ycombinator.com/item?id=45991725). That line does not see a
stash or a branch either. For agents it is likely, not proven.

## Decisions (proposals of an agent of 2026-12-24, not confirmed)

1. **A command of its own**: *pkgmgr unsaved*. It only reads. Rejected: *status
   --unsaved* (*status* hands its words to git and prints what git prints); a
   better text for *delete --list* (a person who is afraid to lose work does not
   type *delete*).
2. **One rule for both commands**: *unsaved* and *delete* ask the same function.
   It returns the kind of work and the names, and each command decides what it
   does with a kind. Rejected: a second, shorter rule (the two would drift
   apart, and one of them would be wrong on the day it counts).
3. **Linked worktrees are looked into.** Each one with unsaved work gets its own
   line. Branches, stashes and notes belong to the repository and count once. A
   linked worktree alone is no unsaved work, although *delete* stops for it.
   Neither is a mounted folder.
4. **It says what it does not check**, in the last lines, each time: tags (git
   does not note whether a tag is on the server), work inside submodules (the
   scans of pkgmgr stay out of them on purpose, because their git config is
   foreign), ignored files that do not look like a secret (*data.sqlite* is not
   named, *.env* is, but not in a cache), and folders that are in no config. When
   there is one, also a linked worktree whose folder is gone, and a repository
   with content of Git LFS or git-annex (git holds only a pointer to it).
   Rejected: naming all of that as unsaved (each build leaves ignored files, so
   the list would never be empty, and such a list is soon not read); keeping
   quiet about it (somebody would wipe a computer after "all clean").
5. **Without a name it looks at all cloned repositories, also at those marked
   *ignore***. The mark says that *--all* should not install them, not that
   their work is worth nothing. *config init* sets it for each entry. Names and
   filters choose as in every other command, but they do not drop these entries
   here. Rejected: only the current repository (the question is about the place
   one forgot).
6. **Clean repositories are counted, not listed.** So are those that are not
   cloned. Rejected: a row for each repository (the seven that matter would
   again stand between 42 others).
7. **No network.** A commit counts as saved when a remote had it at the last
   fetch, as in *delete*. The help says so. Rejected: a fetch first (fifty
   connections, and no answer on a train).
8. **It does not say what is new on the server**, nor which branch is checked
   out. That is another question, and *branch tree* answers it.
9. **Exit codes**: 0 when nothing is unsaved, 3 when something is. 1 and 2 keep
   the meaning they have in *docs/concepts.md*: 1 when a place or the config
   cannot be read, a named repository is not cloned or a filter matches nothing,
   and 2 when a name is wrong. A branch, a stash or a worktree that git passes
   over because its file is damaged cannot be read either. A 1 wins over a 3.
   Rejected: 1 for "found" (a broken config exits 1 too, so a script could not
   tell them apart).
10. ***--json* for scripts**, with every name that the check finds. In an
    ignored folder it stops at the first secret, as today, because one is enough
    to look there. The text for people names five and counts the rest, as
    *delete* does. Rejected: names only in the text (a script would have to take
    sentences apart).

## Approach

```mermaid
flowchart TD
    subgraph A["🔎 A · Look"]
        A1["📋 Repositories of the config"] --> A2{"📁 Cloned?"}
        A2 -- "yes" --> A3["🌿 Main folder and worktrees"]
        A3 --> A4["🧠 The check that delete uses"]
    end
    A2 -- "no" --> B4
    A4 --> B1
    subgraph B["📝 B · Say it"]
        B1{"❓ What was found?"}
        B1 -- "work" --> B2["🟡 One line with the reason"]
        B1 -- "not readable" --> B3["🔴 One line with the error"]
        B1 -- "nothing" --> B4["🔢 Counts, and what was not checked"]
        B2 --> B4
        B3 --> B4
    end
```

An example with other numbers than the table above. For people:

```text
r05  README.md is changed
r17  stashed changes
r20  not pushed: feature/idea
r20  README.md is changed
     in the worktree feature/two

Looked at 49 repositories.
3 hold work that is only here.
46 are clean. 10 are not cloned.
Not checked: tags, submodules (r31),
ignored files such as data.sqlite and caches,
folders that are in no config.
```

For scripts:

```json
{
  "repositories": [
    {
      "identifier": "git.example.org/kim/r17",
      "directory": "/home/kim/r17",
      "state": "unsaved",
      "places": [
        {
          "directory": "/home/kim/r17",
          "losses": [{"kind": "stash", "names": []}]
        }
      ],
      "unchecked": []
    },
    {
      "identifier": "git.example.org/kim/r31",
      "directory": "/home/kim/r31",
      "state": "clean",
      "places": [],
      "unchecked": ["submodules"]
    }
  ]
}
```

*state* is *clean*, *unsaved*, *unreadable* or *absent*. *repositories* holds
all selected ones, also the clean ones. *reason* stands only beside *unreadable*
and says why. *unchecked* can hold *submodules*, *large-files* for Git LFS or
git-annex, and *worktrees* for a linked worktree whose folder is gone. *kind* is
one of *files*, *commits*, *ignored*, *stash* and *operation* (a rebase or merge
that stopped).

## Acceptance Criteria

### What it finds

- [x] An edited file, a new file, also one whose name differs from another only
      in its case, a commit on a branch that is not checked out or on another
      ref, a stash, a git note, an ignored *.env* and a rebase or a merge of
      notes that stopped half way are each named, with the repository
      (*test_each_kind_of_unsaved_work_is_named*).
- [x] An edit in a linked worktree has its own line with the name of the
      worktree. A branch that both folders see is named once
      (*test_a_linked_worktree_is_looked_into*).
- [x] A repository with a clean linked worktree, also one in an ignored folder
      of the repository, is clean (*test_a_clean_worktree_is_no_loss*).
- [x] An entry marked *ignore* is looked at like each other one, also with
      *--all* and with a filter (*test_ignored_entries_are_looked_at*).
- [x] *delete --list* refuses each repository that *unsaved* names. It refuses
      no other one, except for a linked worktree, a submodule, a mounted folder,
      a repository that borrows its git objects or content of Git LFS or
      git-annex
      (*test_unsaved_and_delete_judge_alike*).

### What it admits

- [x] The last lines name tags, submodules, other ignored files and folders in
      no config, also when all is clean (*test_the_answer_names_its_limits*).
- [x] A repository with a submodule is named there, and in the JSON below
      *unchecked* (*test_a_submodule_is_named_as_not_checked*).
- [x] A repository with content of Git LFS or git-annex is named there as well
      (*test_files_that_git_only_points_to_are_named_as_not_checked*).
- [x] Clean repositories and those that are not cloned appear only as numbers
      (*test_clean_repositories_are_only_counted*).
- [x] A symbolic link, a folder inside another repository and a folder that is
      no repository are *unreadable*, with the reason in the text and in the
      JSON (*test_a_place_that_is_no_working_copy_is_unreadable*).

### What it leaves alone

- [x] All files below the repository, those of *.git* included, have the same
      content before and after (*test_looking_changes_no_file*).
- [x] A filter, a hook and a file monitor in the git config of the repository or
      of a linked worktree are not started
      (*test_looking_starts_no_program_of_the_repository*).
- [x] It gives the same answer when the address of the remote does not exist
      (*test_looking_needs_no_network*), and *pkgmgr unsaved --help* says that
      the last fetch counts.
- [x] A secret in an ignored file is named by its path, and its content is not
      in the output (*test_the_content_of_a_secret_is_not_printed*).
- [x] Control characters in the name of a file, folder or branch or in a message
      of git do not reach the terminal as they are
      (*test_a_name_does_not_steer_the_terminal*).

### What a script gets

- [x] The exit codes are 0, 1, 2 and 3 as in decision 9, also with *--json*
      (*test_the_exit_code_tells_unsaved_from_unreadable*, and
      *test_a_config_that_cannot_be_read_exits_1* for the config).
- [x] With twelve new files all twelve names are in the JSON
      (*test_the_json_holds_every_name*).
- [x] *pkgmgr --version --json* lists the feature *unsaved*.

### Texts

- [x] *docs/commands/repositories/unsaved.md* exists. *docs/README.md* links it,
      *docs/concepts.md* names it beside *list* as a command that shows all, and
      the page of *delete* points to it: *grep -l unsaved docs/README.md
      docs/concepts.md docs/commands/repositories/install.md* prints all three.

### Tests

- Unit: the texts and the JSON from given kinds and names, and the exit codes.
- Integration: all criteria above against real repositories in a temporary
  folder, with a local folder as remote.
- E2E: n/a: the command starts git only, so no distribution differs.

## Cost and risk

- **Effort**: small to medium. The check, the selection of repositories and the
  way to print names safely exist. New are the command, the look into worktrees
  and the JSON. The helpers in *src/pkgmgr/actions/branch/sweep/holds/losses.py*
  return ready sentences and mix "cannot be read" with real losses, so they have
  to return the kind too.
- **Risk**: low, because it only reads. The risky step is the change of
  *unsaved_work* and those helpers. *delete*, the clean-up of branches
  (*holds/skips.py*) and four files below *src/pkgmgr/actions/gc* use them, and
  their texts have to stay. *test_repository_delete.py*,
  *test_branch_gc_losses.py*, *test_branch_purge.py* and the unit tests of *gc*
  have to pass unchanged.
- **Licences**: no new dependency, no code from another project.
