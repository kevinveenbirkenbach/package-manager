# 003 - Every command explains itself

## User Story

Someone hears that pkgmgr keeps many git repositories in order and opens it for
the first time. Today they meet a README of over 600 lines and help texts in
different styles, and find out only afterwards that a command pushed or deleted
something. From now on the front page shows the five everyday commands, each
command says in its first line what it changes, and an error says what to do
next, so that a newcomer gets by without asking anyone.

As a new user of pkgmgr, I want each command to say what it changes and how to
preview it, so that I can use it without reading the source.

## Decisions (2026-12-22, confirmed with the approval of this file)

1. **Help first**: the one-line help starts with a verb and says what changes.
   A command that deletes, overwrites, pushes or publishes says so there and
   names its preview. Rejected: a warning only in the README (nobody reads it
   before the first run).
2. **README is a front page** of at most 200 lines; the details move without
   loss to *docs/commands/*, one page per command group. Rejected: a generated
   reference (a new dependency, and it repeats the help texts).
3. **Every sentence is checked against the code** while it moves. A wrong one is
   corrected and named in the commit.
4. **Errors** go to stderr, exit non-zero and name the repository, the failure
   and the next step. No traceback for a situation a user can cause.
5. **No behaviour changes here**: no flag, default, exit code or JSON field is
   renamed. What is wrong in the behaviour becomes an issue or a requirement of
   its own.

## Approach

```mermaid
flowchart TD
    subgraph A["📖 A · Help and messages"]
        A1["🔎 Read every parser and message beside its code"]
        A1 --> A2["✏️ One style, one word per thing"]
        A2 --> A3{"🧪 Suite green, every --help read again?"}
        A3 -- "🔴 no: fix" --> A1
    end
    A3 -- "🟢 yes" --> B1
    subgraph B["📚 B · Pages"]
        B1["🧭 README becomes the front page"] --> B2["📄 One page per command group"]
        B2 --> B3{"🔗 Every link works, nothing lost?"}
        B3 -- "🔴 no: fix" --> B2
    end
    B3 -- "🟢 yes" --> BF{"💬 Operator feedback on the front page?"}
    BF -- "✏️ changes" --> B1
    BF -- "👍 fits" --> D1["🏁 Review by a second model, merge, release"]
```

## Acceptance Criteria

### Help

- [x] *pkgmgr --help* lists every command with a line that starts with a verb.
- [x] The line of every command that deletes, overwrites, pushes or publishes
      says so, and its help names the preview or says that there is none.
- [x] No help text contradicts the code that runs (read beside the code by two
      models).

### Messages

- [x] An unknown identifier, a missing repository, a missing tool and a failed
      login each end with a message on stderr that names the next step, exit
      non-zero and print no traceback
      (*test_an_error_goes_to_stderr_and_names_the_next_step*,
      *test_a_repository_that_is_not_cloned_is_named_on_stderr*,
      *test_an_expected_failure_is_a_message_and_no_traceback*).

### Pages

- [x] README.md has at most 200 lines and shows five everyday commands with an
      example each.
- [x] Every sentence taken out of README.md is on a page below *docs/* or is
      named as wrong in a commit.
- [x] *docs/README.md* lists every page, and no link in the repository is
      broken.

### Tests

- Unit: exit code and stream of the four errors above. No test pins the wording
  of a help text or a page.
- Integration: *--help* of every command exits 0
  (*test_every_command_and_subcommand_prints_its_help*).
- E2E: n/a: the existing container runs already start the installed command.
