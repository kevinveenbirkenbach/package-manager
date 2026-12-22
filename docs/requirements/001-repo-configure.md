# 001 - Declarative GitHub repository configuration

## User Story

As the operator of many GitHub repositories, I want pkgmgr to check and
apply each repository's GitHub settings from a file in that repository, so
that no agent sends me a raw settings link and every setting is
reproducible and checked for drift.

## Decisions (operator-confirmed 2026-12-09; do not re-litigate)

1. **Home**: deterministic code in pkgmgr as *pkgmgr repo configure*. A thin
   skill *kvb-github-configure* in the skills repository only queues an
   operator row that runs it and never prints a settings link. Rejected: a
   skill-only script (untested, unusable outside agents); the Probot
   Settings app (a third-party app with write access to every repository).
2. **Modes**: *--check* reads the live state, prints the drift and exits 1
   on drift, without writes; agents may run it. *--dry-run* prints every
   API call *--apply* would make. *--apply* runs as an operator row with
   the operator's token: API steps first, then the printed guided steps.
3. **Declaration**: one file per repository, *.github/repository.yml*. Its
   schema is a subset of Probot's settings.yml (*repository*,
   *branches[].protection*, *environments*, *labels*) plus the keys
   *actions*, *security*, *secrets*, *variables*, *apps* and *extends*.
   Rejected: *.github/settings.yml*, which a Probot Settings app, if ever
   installed, would apply as well.
4. **Profiles**: reusable profiles ship with pkgmgr and are referenced by
   *extends:*; the repository file overrides them. The first two are
   *automerge-ci* (Cosmos) and *scorecard* (Quality).
5. **Secrets**: the file names each secret and its source (*stdin*,
   *prompt*, *file* such as an App's .pem key with its path asked at apply
   time, or a *pass* entry, whose first line is sent unless the secret
   declares *multiline: true*), never a value. *--apply* reads values hidden
   and hands them to GitHub through stdin, never through argv, an
   environment dump or a log line. GitHub returns secret names, never
   values: *--check* compares names only and its report says secret values
   are not compared; *--apply* writes missing secrets only; *--apply
   --rotate NAME* (repeatable) or *--rotate-all* re-reads the source and
   re-sends that secret. A name declared in several scopes is rotated in
   each of them; *ENV:NAME* selects only environment ENV and *:NAME* only
   the repository scope (GitHub forbids *:* in secret names, so the
   selector cannot clash with a name). Rejected: re-sending every secret
   on every *--apply* (prompts for each secret and breaks idempotence); a
   digest of each value in a repository variable (leaks guessable
   information about weak secrets and adds a second artefact to keep in
   sync). A declared *pass* entry or file path is read only when the
   user's own config allows it under *repo_configure.secret_sources*
   (*pass:* entries below a prefix, *files:* directories, symlinks
   resolved; an *owner/name* key holds lists for that repository alone,
   added to the global ones, and must pin the repository's numeric *id*,
   which planning compares with GitHub's before any read and *--apply*
   checks again right before the first secret write, so a repository
   recreated under the same name inherits no grant (operator decisions
   2026-12-22); any other declared source stops *--dry-run* and *--apply*
   with exit 2 before any read or API call, even for a secret GitHub
   already has, and the repository file can never widen that list (operator
   decision 2026-12-20). Rejected: trusting every cloned repository file
   (a hostile pull request could upload any local file or pass entry).
6. **Guided steps**: a setting no API can set (an App without access to
   the repository, the actions policies) is a numbered step when it is
   not in place. *--apply* never prompts, never waits for Enter and never
   opens a browser, because it runs in non-interactive operator rows: it
   applies every API write and secret, then prints each pending step with
   what to set, the declared value and its settings URL, and exits 1
   while a verifiable step is pending. An App step is verifiable: the
   operator sets it by hand and a later *--check* confirms it. The
   actions policies are not: no API reads them back, so every *--apply*
   prints them under "check by hand" with URL and value and still exits
   0 when only such steps remain. *--check* and *--dry-run* name the
   steps (hand-check ones marked) and never print a URL. A settings URL
   never appears in chat or in a radio message. Rejected: an opener plus
   an Enter prompt (blocks a row whose stdin is /dev/null).
7. **Drift loop**: the PKGMGR loop runs *--check* on every configured
   repository and reports drift; it never applies.

## Approach

```mermaid
flowchart TD
    subgraph P["🧭 0 · Preparation"]
        P1["📋 Write requirement"] --> P2{"✅ Operator approves?"}
        P2 -- "✏️ corrections" --> P1
    end
    P2 -- "🤖 yes" --> S1
    subgraph S["📐 A · Schema and profiles"]
        S1["🧩 Loader, extends merge, validation"] --> S2{"🧪 Tests green?"}
        S2 -- "🔴 no: fix" --> S1
    end
    S2 -- "🟢 yes" --> C1
    subgraph C["🔍 B · Check"]
        C1["🧩 Read live state, diff it"] --> C2{"🧪 Fake-gh tests green?"}
        C2 -- "🔴 no: fix" --> C1
        C2 -- "🟢 yes" --> C3["🔍 --check on cosmos and quality, read-only"]
        C3 --> CF{"💬 Operator feedback on the drift report?"}
        CF -- "✏️ changes" --> C1
    end
    CF -- "👍 fits" --> A1
    subgraph A["🛠️ C · Dry run and apply"]
        A1["🧩 Idempotent API steps"] --> A2["🧩 Guided steps"]
        A2 --> A3{"🧪 Tests green, dry run matches the drift?"}
        A3 -- "🔴 no: fix" --> A1
        A3 -- "🟢 yes" --> A4["🚦 Operator row: --apply on cosmos (automerge-ci)"]
        A4 --> A5["🔍 --check exits 0"]
        A5 --> AF{"💬 Operator feedback on the guided run?"}
        AF -- "✏️ changes" --> A1
    end
    AF -- "👍 fits" --> K1
    subgraph K["🎓 D · Skill and rollout"]
        K1["🧩 Skill queues the row"] --> K2["🚦 Row: --apply on quality"]
        K2 --> K3["🔁 Drift check in the PKGMGR loop"]
    end
    K3 --> D1["🏁 Review, commit with operator OK, release, hand-over"]
```

## Acceptance Criteria

### CLI

- [ ] *pkgmgr repo configure --help* lists *--check*, *--dry-run* and
      *--apply* as mutually exclusive modes and a repository argument.
- [ ] Without a mode the command exits 2 with a usage error and makes no
      API call.
- [ ] *--check* exits 0 when the live state matches, 1 on drift, 2 on an
      invalid declaration, and makes no write call (fake gh records only
      GET requests).

### Declaration

- [ ] A repository without *.github/repository.yml* is reported as
      "not configured", exit 0, no API call.
- [ ] An unknown top-level key, a wrong type or an unknown profile in
      *extends* exits 2 naming the key path, before any API call.
- [ ] *extends: [automerge-ci]* plus a repository override yields the
      merged declaration that *pkgmgr repo configure --dry-run* prints;
      the override wins key by key.
- [ ] A secret entry with a *value* key exits 2: values are never declared.

### Check and apply

- [ ] Every section (repository, branch protection, environments with
      reviewers and branch policies, labels, actions permissions, security
      features, secrets and variables by name) has a reader and a writer;
      *--dry-run* prints one line per write call with method and path.
      The actions policies and App repository access have no writer and
      are guided steps.
- [ ] The actions policy of *automerge-ci* is a guided step whose detail
      names every event the targeted workflow uses in its allowlist; it
      is a "check by hand" step while declared, because no API reads it
      back, and never makes *--apply* exit 1.
- [ ] A second *--apply* on an unchanged repository makes no write call.
- [ ] A secret value reaches gh only through stdin: the fake gh's recorded
      argv and the run's output contain no secret value.
- [ ] *--check* on a repository whose declared secrets all exist by name
      reports no secret drift and prints the line "secret values: not
      compared".
- [ ] *--apply* sends a declared secret that exists by name no second time;
      *--apply --rotate NAME* sends exactly that secret once, read anew
      from its source; *--rotate-all* sends every declared secret once.
- [ ] *--rotate NAME* for a name the file does not declare exits 2 before
      any API call.
- [ ] With *TOKEN* declared at repository level and in environment
      *updater*, *--rotate TOKEN* sends both once, *--rotate updater:TOKEN*
      only the environment secret and *--rotate :TOKEN* only the repository
      secret; *--rotate other:TOKEN* for an undeclared scope exits 2 before
      any API call.
- [ ] A declared file outside *repo_configure.secret_sources.files* or a
      pass entry outside its *pass* prefixes exits 2 with no write and no
      *pass* call (*test_source_outside_the_user_allow_list_is_never_read*).

### Guided steps

- [ ] A browser-only setting (an App without access to the repository,
      the actions policies) that is not in place is a numbered step of
      *--apply*: it prints what to set, the exact declared value and the
      settings URL of that step. No step is listed when the live state
      already matches. *--apply* never prompts and never opens a
      browser.
- [ ] *--apply* exits 1 while a verifiable guided step (an App) is
      pending and exits 0 otherwise, also when only the actions policies
      remain; those print under "check by hand" on every run. The
      already applied API writes stay in place and the summary lists
      what is done, which steps are not and what to check by hand.
- [ ] No settings URL is printed in *--check* or *--dry-run* output; only
      the step names. A later *--check* no longer lists an App step once
      the App reaches the repository.

### Profiles

- [ ] *automerge-ci* declares: pull_request_target allowed only for
      *.github/workflows/automerge.yml*, environment *updater* with
      secrets *BOT_APP_CLIENT_ID* and *BOT_APP_PRIVATE_KEY*, branch
      protection on the default branch, auto-merge enabled, the merge App
      as a guided step.
- [ ] *scorecard* declares branch protection on the default branch with
      required status checks, one approving review and no force pushes.
- [ ] *--check* on kevinveenbirkenbach/cosmos with *automerge-ci* exits 0
      after its *--apply* row.

### Skill

- [ ] *kvb-github-configure* (skills repository) only adds an operator row
      running *pkgmgr repo configure --apply*; a test proves it prints no
      URL.

### Tests

- Unit: loader, extends merge, validation errors, diff per section, the
  dry-run call list, stdin-only secret hand-over, idempotence; all against
  a fake gh that records argv, stdin and requests.
- Integration: the CLI end to end against the fake gh: exit codes 0, 1
  and 2, no write call in *--check*, exit 1 for a pending App step and
  exit 0 for policies only.
- E2E: *--check* against a real test repository with a read-only token in
  CI; *--apply* stays an operator row and is not run in CI.
