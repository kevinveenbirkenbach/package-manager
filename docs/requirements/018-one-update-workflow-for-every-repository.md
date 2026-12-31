# 018 - One update workflow for every repository

## User Story

Requirement 015 lets green updates merge themselves in *package-manager* and
*base-images*. Every other repository would need a copy of that code, and a
merged update still waits until somebody makes a release.

As the owner of many repositories, I want one workflow that each of them can
call and that ends in a patch release, so that all of them deliver the newest
software without work of their own.

## Decisions

All of them are the owner's of 2026-12-29 (do not re-litigate): he ordered 1 to
5, and 6 to 10 count since he approved this document the same day.

1. **Every repository profits**, not only the first two.
2. **A patch release follows**, with its entry in the changelog.
3. **Two kinds of repositories.** Where only images or websites are built, the
   workflow releases by itself under an identity of its own. Where something is
   installed on computers or servers, it prepares everything and the owner signs
   with one click a day for all of them. Rejected: the workflow for all, since
   whoever takes over GitHub could then deliver a release; and a click for all.
4. **One workflow in one place**: it lies in *package-manager*, and every
   repository calls it at a full commit id.
5. **One release a day** for all updates of that day.
6. **Only updates are released.** When main holds any other change since the
   last version, the workflow releases nothing and names that change. Those
   updates go out with the next regular release. Rejected: releasing all of it,
   since a new feature would then go out as a patch and without its audit.
7. **The identity needs no stored key.** The run proves through GitHub which
   workflow at which commit made the release. Rejected: a signing key as a
   secret, since it can be stolen and then works anywhere. It never counts as
   the owner's signature: `pkgmgr` installs nothing on its word.
8. **The kind stands in one file**, `.quality/updates.yml`, which *quality*
   checks. Without it a repository counts as installed, the stricter kind.
9. **The workflow's own update waits for the owner**, since it runs with write
   rights in every repository that calls it.
10. **Nothing before core 18.0.0**, *base-images* first, core last.

## Who does what

| Part | Owner |
| --- | --- |
| Merge, take back, prepare, release | package-manager |
| The rule that a repository has all this, and the verdict on a tree | quality, its requirement 049 |
| The daily card and the owner's signature | skills |

## Approach

```mermaid
flowchart TD
    subgraph A["🔀 A · Merge, as in requirement 015"]
        A1["🤖 Update opens itself"] --> A2{"🧪 Verified and every check green?"}
        A2 -- "🔴 no" --> A3["🛠️ Stays open"]
        A2 -- "🟢 yes" --> A4["🔀 Merge at the tested commit"]
    end
    A4 --> B1
    subgraph B["📦 B · Once a day"]
        B1{"🧪 Main green, only updates since the last version?"}
        B1 -- "🔴 no" --> B2["📋 No release, the reason is named"]
        B1 -- "🟢 yes" --> B3["📝 Patch version and changelog entry"]
        B3 --> B4{"🗂️ Which kind?"}
    end
    B4 -- "🖼️ builds" --> C1["🚀 Released under the workflow's identity"]
    B4 -- "💻 installed" --> C2["📬 Prepared pull request"]
    C2 --> C3{"👤 Daily card: signed?"}
    C3 -- "🟢 yes" --> C4["✍️ Released with the owner's signature"]
    C3 -- "🔴 no" --> C5["⏳ Joins the next day"]
```

## Acceptance Criteria

### The shared workflow

- [ ] A repository gets all of it with one workflow file that calls the shared
      one, and holds no copy of its code.
- [ ] The code that runs is the one of the commit the caller pinned.
- [ ] No input switches one of the checks of requirement 015 off.
- [ ] A caller that names no list of required checks merges nothing.
- [ ] *base-images* calls it, and its own copy is gone.

### The patch release

- [ ] The day after at least one merged update there is one new patch version,
      and none after a day without an update.
- [ ] Its changelog entry names every version jump with the old and the new
      version, in the form of requirement 046 of *quality*.
- [ ] A red main, a running test on main and any other change since the last
      version each stop the release, and the run names the reason.
- [ ] The release itself starts no further release.
- [ ] A repository without any version tag gets no release, and the run says so.

### The two kinds

- [ ] A repository of the kind *builds* is released without a click, and its
      release proves the workflow and the commit that made it.
- [ ] A repository of the kind *installed*, or without the file, gets a prepared
      pull request and no tag.
- [ ] One command prepares such a release and one finishes it, so that the daily
      card can run them for several repositories.
- [ ] `pkgmgr` refuses to install a version that carries only the workflow's
      identity.

### Tests

- Unit: whether a day ends in a release, one case for each reason against it;
  the changelog entry from a list of version jumps.
- Integration: prepare and finish in a repository of each kind, against a local
  remote.
- E2E: the first update in *base-images* and in one installed repository.
