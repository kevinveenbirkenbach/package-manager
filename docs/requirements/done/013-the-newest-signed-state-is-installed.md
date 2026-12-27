# 013 - The newest state signed by the owner is installed

## User Story

Whoever installs a repository from the list that comes with pkgmgr wants the
state that its owner has looked at and signed. The owner signs versions, and a
merge on the server becomes part of the next version. From now on pkgmgr finds
the newest signed state by itself and says which newer commits it left out.

As somebody who installs and updates with pkgmgr, I want the newest state that
the owner has signed, so that I run what the owner has released and nothing
before that.

## Decisions

Status: confirmed. The owner confirmed 1 on 2026-12-24, 2 on 2026-12-25 and this
whole document on 2026-12-26, 20:56 UTC, in message 86519a990036d8fa. Do not
re-litigate the decisions.

1. **The signature of the owner decides** for each repository of the shipped
   list. *install* and *update* take the newest commit with that signature, for
   example a release. A fresh merge arrives with the next release.
2. **A repository without a signed version is not installed, and pkgmgr names
   the reason.** The owner gets the list of these repositories first and can
   sign a version there. Rejected: taking them out of the shipped list (then
   everybody has to add them by hand).
3. **What counts as signed**: the owner's key signed the commit itself, or an
   annotated tag that points at it. The name inside the tag has to be the name
   of the tag, and exactly a version.
4. **Where pkgmgr looks**: at the commits that were the state of the branch, one
   after the other, and not at commits in the middle of a merged branch.
5. **Never back**: when the checkout already has a newer signed state, *pull*
   and *update* say so and change nothing.
6. **Other pins keep their meaning.** A pinned commit is exactly that one. An
   entry without a pin and the keys that a user pinned stay as they are.
7. **Nothing of a commit is checked out before it is judged**, so no filter,
   hook or attribute of it runs.
8. **A copy of the old list is named.** *pkgmgr config update* writes the
   shipped files into the folder of the user. The release text says to run it
   again.

## Approach

```mermaid
flowchart TD
    subgraph A["📋 A · List first"]
        A1["🔎 Newest signed state of each shipped entry"] --> A2{"✍️ Is there one?"}
        A2 -- "🔴 no" --> A3["📨 Owner signs a version there"]
        A3 --> A1
    end
    A2 -- "🟢 yes" --> B1
    subgraph B["🧩 B · One rule"]
        B1["🔐 Rule beside the check of signatures"]
        B2["⬇️ clone, install, update, pull use it"]
        B1 --> B2 --> B3{"🧪 Tests green?"}
        B3 -- "🔴 no" --> B1
    end
    B3 -- "🟢 yes" --> C1
    subgraph C["📦 C · Shipped list"]
        C1["📝 Entries name the key of the owner"]
        C1 --> C2{"💬 Owner agrees with the list?"}
        C2 -- "✏️ not yet" --> A1
    end
    C2 -- "👍 yes" --> D1["🏁 Pull request"]
```

## Acceptance Criteria

### The list

- [x] A table names for each shipped entry the state that the rule takes, its
      age and how many commits it lies behind the branch. It is part of the pull
      request.
- [x] Every entry of the shipped list has a signed state, or the owner has said
      that it may stay without one. Such an entry is not installed (decision 2).

### The rule

- [x] A newer commit without the signature is left out, and the output names how
      many were left out (*test_the_newest_signed_state_is_taken*).
- [x] A signed version tag on a merge counts
      (*test_a_signed_tag_on_a_merge_counts*).
- [x] A signed tag under another name does not count
      (*test_a_renamed_tag_does_not_count*).
- [x] A signed commit in the middle of a merged branch does not count
      (*test_a_commit_inside_a_branch_does_not_count*).
- [x] Without any signed state nothing is checked out, the exit code is 1, and
      the message says that a signed version is missing
      (*test_without_a_signed_state_nothing_is_installed*).
- [x] A checkout that is newer than the found state stays as it is
      (*test_a_newer_checkout_stays*).
- [x] *clone*, *install*, *update* and *pull* take the same state
      (*test_all_four_commands_agree*).
- [x] A pinned commit and an entry without a pin behave as before
      (*test_other_pins_keep_their_meaning*).

### Texts

- [x] *config.md*, *git.md* and *install.md* below *docs/commands* say in short
      sentences what is taken, and why a fresh merge arrives with the next
      release.

### Tests

- Unit: which commits and tags count.
- Integration: the four commands, with local repositories and test keys.
- E2E: *update --all* on all distributions, as before.
