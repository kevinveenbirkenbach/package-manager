# 012 - A repository is added by its address or its folder

## User Story

You find a project on the web and want it on your computer, or you have fifty
folders from before pkgmgr. Today you take the address apart and type its three
parts behind three flags, once for each repository. From now on you give pkgmgr
the address or the folder, and it reads the rest itself.

As somebody who starts with pkgmgr, I want to paste an address or name my
folders, so that my repositories are in the config after a minute and not after
an evening.

## Reason: what happens today

Measured on 2026-12-24 with version 2.22.0. ADDRESS stands for
<https://github.com/octocat/Spoon-Knife>, a public project.

| Command | Result |
| --- | --- |
| *pkgmgr config add ADDRESS* | exit code 2, "unrecognized arguments" |
| *pkgmgr clone ADDRESS* | exit code 2, "did not match any repository in config" |
| *pkgmgr config add* with its three flags, for 48 repositories | 144 values to type |
| *pkgmgr status* in a clone at *~/old/old-one* | exit code 1. It says to use *config add*, which has no flag for a folder |
| *pkgmgr config init* | finds only folders at the place *provider/account/repository* and pins the commit of today, so the next *pull* after a change on the server fails |

Two parts exist already. *create* takes an address
(*src/pkgmgr/actions/repository/create/parser.py*), and an entry may have the
key *directory* (*src/pkgmgr/core/repository/dir.py*).

## Decisions

Status: confirmed. The owner confirmed 1 to 3 on 2026-12-25 and this whole
document on 2026-12-26, 20:56 UTC, in message 86519a990036d8fa. Do not
re-litigate the decisions.

1. **A new entry belongs to *--all* at once, and the output says so.** *install
   --all* and *update --all* will run its code from then on. The last lines name
   the command that prevents it. Rejected: marking new entries as *ignore* until
   somebody switches them on (then *status --all* and *pull --all* pass over
   them too, and nobody notices).
2. **Only *clone* and *config add* take an address, *install* does not.** First
   fetch, then look, then *install NAME*, so no code runs that nobody has seen.
   Rejected: one step for all (one command less, but foreign code runs at once).
3. **A folder stays where it is.** The entry gets the key *directory*, unless
   the folder lies at the usual place. Rejected: moving it (open programs,
   scripts and worktrees know the old place).
4. ***config add* takes addresses and folders**, one or many: *pkgmgr config add
   ADDRESS*, *pkgmgr config add ~/old/\**. The flags stay for everything else.
   *--preview* shows the entries first, because one line can add fifty.
   Rejected: a new command such as *get* (a second word for the same thing).
5. ***clone ADDRESS* adds and clones** in one step. When the entry exists, it
   only clones.
6. **What counts as what**: an argument with *://* or a leading *git@* is an
   address. Any other one is a folder when it exists here, else
   *provider/account/name*. *clone* knows only the first kind. For *clone
   github.com/alice/mytool* it exits 2 as today, and the message says to put
   *https://* in front (a typing error should not fetch a foreign project).
7. **One function reads what a user types**, the one of *create*. It takes https
   and SSH, with and without *.git*, and learns capital letters and dots in
   names. The rule that *create* has for the name of a new project stays in
   *create*. The port of an SSH address goes into the key *port*, which exists.
8. **The address decides how to clone.** An https address uses https, and a new
   entry remembers it with the new key *clone_mode: https*, so *install* and
   *update* do the same later. *--clone-mode* wins over both, and without it SSH
   stays the default. Rejected: always SSH (a stranger has no key at the
   server).
9. **Nothing is pinned, and no alias is made up**, neither here nor by *config
   init*. The commit of today is no reason to trust a repository. *config init*
   keeps its mark *ignore*, because it finds folders that nobody named. Pins
   that are in a config stay.
10. **What is refused**: a password or token in the address, a user name other
    than *git*, a scheme other than https and SSH, a part that is only dots or
    starts with *-*, spaces and control characters, a path with more than two
    parts, and https with a port of its own. A folder whose *origin* has such an
    address is left out, and the others go on. The message names the reason and
    never repeats a password.
11. **What is in the config stays as it is.** The default list counts too. A
    folder of a repository that is known at another place is left out, and the
    message names that place.
12. **Exit codes**: 0 when all items are in the config at the end, also when
    they were there before. 1 when a folder was left out, while the others are
    added. 2 when an address is refused or an argument is none of the three
    kinds, and then nothing is added at all.

## Approach

```mermaid
flowchart TD
    subgraph A["🔤 A · Read"]
        A1["📥 Address or folder"] --> A2{"❓ Which one?"}
        A2 -- "📁 folder" --> A3["🔎 Address of origin"]
        A2 -- "🔗 address" --> A4["✂️ Provider, account, name"]
        A3 --> A4
        A4 --> A5{"🛂 Allowed?"}
        A5 -- "🔴 no" --> A6["💬 Say why"]
    end
    A5 -- "⬇️ clone" --> B1
    A5 -- "📝 config add" --> C1
    subgraph B["⬇️ B · Fetch"]
        B1["🧬 Clone, as with a name"]
    end
    B1 --> C1
    subgraph C["🗂️ C · Keep"]
        C1{"📚 In the config?"}
        C1 -- "🆕 no" --> C2["🟢 Write the entry"]
        C1 -- "✅ yes" --> C3["🟡 Leave it as it is"]
    end
    C2 --> D1{"🧪 Tests green?"}
    C3 --> D1
    D1 -- "🔴 no" --> A1
    D1 -- "🟢 yes" --> E1["🏁 Pull request"]
```

```bash
pkgmgr clone https://github.com/octocat/Spoon-Knife
pkgmgr config add ~/old/*
```

The second command prints:

```text
[OK]    github.com/kim/old-one
        stays in ~/old/old-one
[KNOWN] github.com/kim/notes
[SKIP]  ~/old/pictures
        is no git repository
1 added, 1 known, 1 left out.

New entries belong to --all now:
`pkgmgr install --all` runs their code.
Keep one out with
`pkgmgr config ignore NAME --set true`.
```

## Acceptance Criteria

### Addresses

- [x] *config add* writes the same provider, account and name for the https
      form, the *git@* form, the form that starts with *ssh:* and
      *provider/account/name*, each with and without *.git*
      (*test_every_form_of_an_address_gives_one_entry*).
- [x] The port of an SSH address is in the key *port*, and *clone* uses it
      (*test_the_port_is_kept*).
- [x] A name with a capital letter and a dot is kept as it is
      (*test_capital_letters_and_dots_are_kept*).
- [x] *create* still reads the forms of its tests: *test_create_parsing.py* in
      *tests/unit/pkgmgr/actions/repository/create* passes unchanged.
- [x] Each address that decision 10 refuses exits 2, also beside a good one, and
      leaves the config byte for byte as it was
      (*test_a_refused_address_changes_nothing*).
- [x] A token or a control character from an address, a folder name or *origin*
      is not in the output (*test_the_output_repeats_no_foreign_text*).
- [x] The output names *install --all* and the command *config ignore*
      (*test_the_output_says_what_all_does_now*).
- [x] *--preview* prints the entries and writes nothing
      (*test_a_preview_adds_nothing*).

### Clone

- [x] *clone ADDRESS* leaves an entry and a clone. The same command again exits
      0 and changes nothing (*test_clone_by_address_twice*).
- [x] The entry is written after the clone. When the clone fails, there is no
      new entry and the exit code is 1 (*test_a_failed_clone_leaves_no_entry*).
- [x] *clone ADDRESS mistyped* and *clone github.com/alice/mytool* without such
      an entry exit 2 and change nothing (*test_a_wrong_name_stops_everything*).
- [x] *install ADDRESS* exits 2, runs nothing of the project and names the two
      commands to use (*test_install_takes_no_address*).
- [x] An https address is cloned over https without an option and without a
      question, also for a repository of the default list. *--clone-mode ssh*
      wins over it (*test_the_address_decides_how_to_clone*).
- [x] *install NAME* and *update NAME* of an entry with *clone_mode: https*
      clone over https. An entry without the key is cloned over SSH as today
      (*test_the_entry_remembers_https*).

### Folders

- [x] A clone outside of the usual place gets *directory*, and *pkgmgr path
      NAME* prints that folder. A clone at the usual place gets no *directory*
      (*test_a_folder_stays_where_it_is*).
- [x] In *~/Repositories*, *config add github.com/alice/\** reads the folders
      and not only their names (*test_an_existing_folder_is_read*).
- [x] A plain file, a folder without *origin*, one whose *origin* is refused, a
      folder inside a repository, a linked worktree and a folder that is no
      repository are named and left out. The others are added, and the exit code
      is 1 (*test_one_bad_folder_does_not_stop_the_others*).
- [x] A folder whose *origin* names a repository that is known at another place
      is left out, the message names that place, and *config show NAME* prints
      the same as before (*test_a_folder_takes_no_known_place*).
- [x] The same command a second time exits 0 when no folder was left out
      (*test_adding_twice_is_no_fault*).
- [x] Reading a folder starts no program that its git config names
      (*test_reading_a_folder_starts_no_program*).

### No pin

- [x] Neither *config add ADDRESS* nor *config init* writes *verified* or
      *alias*. After *config init* and a new commit on the server, *pull* exits
      0 (*test_new_entries_hold_no_pin_and_no_alias*).

### Texts

- [x] The README adds the first repository with an address and keeps at most 200
      lines.
- [x] *docs/commands/repositories/config.md* names *clone_mode*, *directory* and
      the refused forms, and says that *config init* writes no pin.
- [x] The output of *pkgmgr --version --json* lists the feature
      *add-by-address*.

### Tests

- Unit: reading and refusing addresses, and the choice between address and
  folder.
- Integration: all other criteria, with local repositories in a temporary folder
  and a git that sends the test address there.
- E2E: n/a: no step differs between the distributions.
