# 016 - Two skills help people who do not read the code

## User Story

pkgmgr refuses an installation when it cannot tell whether the owner signed what
it is about to use. The message is right, but somebody who does not know git
cannot tell whether that is an attack, a mistake of the owner or a setting of
their own. The way around it, *--no-verification*, is the wrong answer to most of
these cases.

1. **Installation refused.** As a user of pkgmgr, or as somebody who supports one,
   I want to paste the message and learn what it means and what to do next, so
   that I neither give up nor switch the check off.
2. **Pin a key.** As a user who adds a repository of somebody else, I want to be
   led to an entry that names the owner's key, so that only what the owner signed
   gets installed.

## Decisions

Status: confirmed. The owner chose the field "package management" on 2026-12-27
and confirmed both skills, as the points below describe them, on 2026-12-28.

1. **Two skills**, one for each story: *kvb-pkgmgr-install-refused* and
   *kvb-pkgmgr-pin-key*. Rejected: one skill for both, because the first is needed
   in a hurry and the second in peace.
2. **They lie beside the five skills that pkgmgr has**, in *src/pkgmgr/skills/*,
   each in a folder with its name. Rejected: a second place for skills.
3. **They need no access to the code.** They work with the message, the commands
   of pkgmgr and its documents.
4. **The first one only reads.** It never runs a command with *--no-verification*
   and never proposes it as the way out. When somebody asks for it, the skill says
   what gets lost.
5. **The second one never decides whose key it is.** It shows the fingerprint, and
   a person compares it with one from a second source, such as the website of the
   owner. A key that only the repository itself names proves nothing.

| Step | The skill alone | Only after a person agreed |
| --- | --- | --- |
| Explain a message | yes | |
| Read the state with *--preview* and *config show* | yes | |
| Fetch a public key and show its fingerprint | yes | |
| Import the key, write the entry | | yes |
| Clone or install | | yes |
| Report a fault to the owner in public | | yes |

## Approach

```mermaid
flowchart TD
    subgraph A["🚫 A · Installation refused"]
        A1["📋 Message of pkgmgr"] --> A2{"🔎 Which case is it?"}
        A2 --> A3["✍️ No signed version yet"]
        A2 --> A4["↩️ Would be a step back"]
        A2 --> A5["🔑 Key missing or gpg missing"]
        A2 --> A6["⚠️ Signed by another key"]
        A3 --> A7["⏳ Ask the owner for a signed version"]
        A4 --> A7
        A5 --> A8["🛠️ Install gpg or import the key"]
        A6 --> A9["🛑 Stop and ask the owner"]
    end
    A8 --> B1
    subgraph B["🔐 B · Pin a key"]
        B1["🔎 Fingerprint of the owner"] --> B2{"👤 Same in a second source?"}
        B2 -- "🔴 no" --> B3["🛑 Nothing is written"]
        B2 -- "🟢 yes" --> B4["📝 Entry in the user's config"]
        B4 --> B5["🧪 Preview takes a signed version"]
    end
```

## Acceptance Criteria

### Installation refused

- [ ] Every message with which *clone*, *install*, *update* and *pull* refuse a
      repository leads to one of the cases, and each case ends in one next step.
- [ ] A reader who only has the message and the skill finds the right case in at
      least nine of ten messages.
- [x] No text of the skill proposes *--no-verification* as the way out.

### Pin a key

- [ ] An entry is written only after a person confirmed the fingerprint.
- [x] The finished entry passes *pkgmgr clone --preview*, and a repository signed
      by another key is refused.
- [ ] The entry goes into the user's own config, and nothing else in it changes.

### Tests

- Unit: n/a: the skills are texts and bring no code.
- Integration: each case of the first skill is produced with an invented
  repository, and the message has the words by which the skill finds it.
- E2E: somebody who does not know the code goes through both skills once.
