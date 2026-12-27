# 015 - Green updates merge themselves

## User Story

New versions of actions, images and packages arrive every day as pull requests
in *package-manager* and *base-images*. Each one waits for a click, although the
tests already say whether it works.

As the owner of both repositories, I want an update to go into main by itself
once every test is green, so that both always run on the newest software.

## Decisions

Status: ordered by the owner on 2026-12-27. He decided the same day that updates
are taken at once, with a way to verify them. That way is the section below.

1. **Only updates.** A pull request merges itself when Dependabot or the
   repository's own update job opened it, its branch comes from the same
   repository, and nobody else added a commit.
2. **Every check of the tested commit is green.** A missing, skipped or
   cancelled test stops the merge. The merge names the tested commit, so a later
   push is never merged untested.
3. **A red update stays open** and is repaired by hand. Nothing gets weaker so
   that it passes.
4. **base-images needs no new access.** The token of the workflow run merges
   there. It starts no run on main, so the job starts the build of main itself.
5. **package-manager needs a GitHub App.** Its main branch takes changes only
   through a pull request with an approval, and only an actor on the bypass list
   passes that. The App gets that right for pull requests only. Its key lies in
   an environment that only main can use. Rejected: a personal token (it could do
   everything the owner can) and dropping the rule.
6. **A release stays the owner's signature.** pkgmgr installs only what the
   owner signed. An update that merged itself reaches a computer with the next
   signed version, never before.
7. **No waiting time.** A new version is taken as soon as every check is green.
   Rejected: three days of waiting. Green tests do not notice a hijacked release,
   so the checks below look for one.

## How an update is verified

Tests show that an update works. These checks show that it is what it claims to
be. Each of them can stop the merge, and none can be skipped.

| Step | Question | Check |
| --- | --- | --- |
| 1 | Who made it? | The author is the update bot and GitHub verified the signature of every commit |
| 2 | What does it change? | Only version pins, digests and lock files; any other line needs the owner |
| 3 | Is it the original? | The pinned commit of an action is the one its tag names in the original repository, not in a fork; packages carry their hash, images their digest |
| 4 | Is it known to be bad? | The OSV database has neither a weakness nor a malware report for the new version |
| 5 | What could it reach? | The tests of an update run without secrets and with a token that only reads |
| 6 | Does it work? | Every test of the repository, on every distribution |
| 7 | Does main work with it? | The run on main is green; if not, a pull request takes the update back and nothing merges itself until it is solved |

Two more borders stand behind that. package-manager reaches computers only in a
version that the owner signed, and the audit of that version reads its updates.
Who uses an image of base-images pins its digest, so a new image goes through the
tests of its user first.

What stays: malware that nobody has reported yet and that behaves well in the
tests. The borders limit what it reaches, they do not find it.

## Approach

```mermaid
flowchart TD
    subgraph A["🔎 A · Update"]
        A1["🆕 New version upstream"] --> A2["📬 Pull request opens itself"]
        A2 --> A3{"🧪 Every check green?"}
        A3 -- "🔴 no" --> A4["🛠️ Stays open for a repair"]
        A4 --> A3
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["🔀 B · Merge"]
        B1{"🤖 Verified as the original?"}
        B1 -- "🔴 no" --> B2["👤 The owner decides"]
        B1 -- "🟢 yes" --> B3["🔀 Merge at the tested commit"]
    end
    B3 --> B4{"🧪 Main green?"}
    B4 -- "🔴 no" --> B5["↩️ Taken back, nothing merges itself"]
    B4 -- "🟢 yes" --> C1["🖼️ base-images: main builds and publishes"]
    B4 -- "🟢 yes" --> C2["✍️ package-manager: next signed release"]
```

## What updates itself

| Repository | Software | Today | Then |
| --- | --- | --- | --- |
| base-images | packages of the distributions | daily build | unchanged |
| base-images | actions | pull request, by hand | merges itself |
| base-images | new major of a distribution | pull request without a test run | tested, merges itself |
| package-manager | digests of the base images | pull request, by hand | merges itself |
| package-manager | actions, test packages | pull request, by hand | merges itself |
| package-manager | *flake.lock* | weekly, without a test run | daily, tested, merges itself |

## Acceptance Criteria

### base-images

- [ ] A green update of an action is on main without a click, and the run that
      publishes main is green afterwards.
- [ ] A pull request for a new major starts its tests by itself.
- [ ] A run of the workflow on another branch than main publishes nothing.

### package-manager

- [ ] A green update is on main without a click.
- [ ] A pull request of a person, one from a fork, and an update with a foreign
      commit do not merge themselves.
- [ ] A red, a missing and a skipped check each stop the merge.
- [ ] Each of these stops it too: a commit without a verified signature, a changed
      line that is no pin, a pinned commit that only a fork has, and a version with
      a report in the OSV database.
- [ ] After a red run on main a pull request takes the update back, and no other
      update merges itself before main is green again.
- [ ] An installation does not take the merged update before the next signed
      version.

### Tests

- Unit: the decision whether a pull request merges itself, one case for each
  reason to refuse.
- Integration: n/a: the merge itself is one call to GitHub.
- E2E: the first green update in each repository.
