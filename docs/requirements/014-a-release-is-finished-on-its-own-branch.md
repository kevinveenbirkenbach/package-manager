# 014 - A release is finished on a branch of its own

## User Story

A release takes days of tests and repairs. Today the main branch stands still
for that time, because whatever is merged meanwhile would become part of the
release without a test.

As the owner of a repository, I want to finish a release on a branch of its own
while main stays open, so that everybody goes on working and only tested files
are released.

## Decisions

Status: confirmed. The owner confirmed the plan and its order on 2026-12-27,
13:27 UTC, in message 1964b1e421cfb11f. Do not re-litigate the decisions.

1. **The tested commit gets the tag, not the merge.** Main has other work by
   then, so the merge holds files that nobody tested together.
2. **The branch comes back with a merge commit.** Rejected: a squash or a rebase,
   because both lose the tested commit.
3. **The tested tree is named.** Without *--expect-tree* everything stays as it
   was: the tag marks the first commit of main with the entry.
4. **An installation takes the highest signed version that main contains.** This
   extends decision 4 of requirement 013: a signed version tag counts on a merged
   branch too. A signed commit there still does not.
5. **Never back.** The version has to contain the newest signed state of main,
   and every signed version that main had before the merge. When it lacks one, for
   example an urgent repair that was released meanwhile, pkgmgr takes nothing and
   names it. *--finish* gives such a commit no tag in the first place.

## Approach

```mermaid
flowchart TD
    subgraph A["🌿 A · Branch"]
        A1["✂️ Cut the branch from main"] --> A2["🛠️ Only repairs go in"]
        A2 --> A3{"🧪 Full run green?"}
        A3 -- "🔴 no" --> A2
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🏷️ B · Release"]
        B1["🔀 Merge commit into main"] --> B2["🎯 --finish --expect-tree"]
        B2 --> B3["🏷️ Tag on the tested commit"]
    end
    B3 --> C1
    subgraph C["📦 C · Installation"]
        C1{"🔐 Version contains the signed state?"}
        C1 -- "🟢 yes" --> C2["⬇️ The version is taken"]
        C1 -- "🔴 no" --> C3["✋ Nothing is taken, both are named"]
    end
```

## Acceptance Criteria

### The tag

- [x] The tag marks the tip of the merged branch when main got other work before
      the merge, and a second run changes nothing
      (*test_the_tested_tip_of_a_release_branch_gets_the_tag*).
- [x] A tip that lacks a signed state of main gets no tag when the config pins
      the key that signed it
      (*test_a_tested_tip_that_lacks_a_signed_state_of_main_gets_no_tag*).
- [x] A commit in the middle of the branch gets no tag
      (*test_a_commit_inside_a_release_branch_gets_no_tag*).

### The installation

- [x] A signed version from a branch of its own is taken, and the output counts
      the commits of main that it lacks
      (*test_a_version_from_a_branch_of_its_own_is_taken*).
- [x] The first signed version of a repository may come from such a branch
      (*test_the_first_signed_version_may_come_from_a_merge*).
- [x] A version that lacks a signed state of main stops
      (*test_a_version_that_lacks_a_signed_state_of_main_stops*).
- [x] A version that lacks one which main had before the merge stops, and
      *--finish* gives it no tag
      (*test_a_version_that_lacks_one_that_was_merged_before_stops*,
      *test_a_tested_tip_that_lacks_a_version_of_main_gets_no_tag*).
- [x] A merge cannot lead back to an older version
      (*test_a_merge_cannot_lead_back_to_an_older_version*).
- [ ] One release of another repository was made this way and installed.

### Tests

- Unit: which signed version counts.
- Integration: the finished release, with local servers.
- E2E: n/a: the four commands take the state from the same rule as before.
