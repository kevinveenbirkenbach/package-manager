---
name: kvb-pkgmgr-pin-key
description: >
  Pin the signing key of an owner in the pkgmgr config, so that only what they
  signed gets installed. Trigger on "pin a key", "add this repository safely",
  "Schlüssel eintragen".
---

An entry with a pinned key lets pkgmgr take only what the owner of a repository
signed. That is worth as much as the certainty that it is their key. This skill
fetches a key and shows its fingerprint; a person decides whose it is. Nothing is
written before that.

## Step 1: fetch the key and show its fingerprint

Ask for the address of the repository, and where the owner publishes their public
key. For a user of GitHub that is `https://github.com/USER.gpg`, KEY_ADDRESS
below. The key goes into a folder of its own, not into the keyring:

```bash
fetched="$(mktemp -d)"
curl --fail --silent --show-error --location --output "$fetched/key.asc" 'KEY_ADDRESS'
gpg --homedir "$fetched" --show-keys --with-fingerprint --keyid-format long "$fetched/key.asc"
echo "$fetched"
```

For each key show the person the fingerprint, the 40 characters below `pub`, with
its names and dates. A key marked `expired` or `revoked` is out.

## Step 2: a person compares it

Ask the person to look the fingerprint up in a **second source** and to say which
one it was. Look nothing up in their place, and do not say that it is right.

| Counts as a second source | Does not count |
| --- | --- |
| the website of the owner under their own domain | the repository, its README or its releases |
| the owner in person, on the phone or in a video call | the account that hosts the repository, with its `USER.gpg` |
| a printed card, a talk or a book by them | the names in the key, which everybody can write |
| somebody the person trusts who pinned the same key | the same address opened again |

Go on only when the person says yes to the whole fingerprint and names such a
source. A bare "go on" is no yes. Without a second source, with another
fingerprint, or in doubt: stop. Nothing is written, `rm -r` the folder of step 1,
and offer a text that asks the owner to publish the fingerprint on their website.

## Step 3: import the key

FINGERPRINT is the confirmed one without spaces, FETCHED the folder of step 1.
Other keys in the same file stay out of the keyring:

```bash
gpg --homedir 'FETCHED' --quiet --import 'FETCHED/key.asc'
gpg --homedir 'FETCHED' --export 'FINGERPRINT' | gpg --import
```

## Step 4: write the entry

`pkgmgr config show NAME` prints an entry that the config has already. For a new
one this prints it and writes nothing:

```bash
pkgmgr config add 'ADDRESS' --preview
```

Never run `config add` without `--preview` here: the entry would be there without
its pin. Show the person what will be written. After their yes keep a copy, where
the user config exists already:

```bash
cp ~/.config/pkgmgr/config.yaml 'FETCHED/config.yaml'
```

Then put entry and pin into the list `repositories` of
`~/.config/pkgmgr/config.yaml` in one edit, indented like the entries that are
there. KEY is the last 16 characters of the fingerprint, always in quotes:

```yaml
- provider: github.com
  account: OWNER
  repository: NAME
  verified:
    gpg_keys: ["KEY"]
```

Keep every other key that `config add` printed, such as `clone_mode`. When the
user config has the entry already, only `verified` comes into it, in place of an
old one. When it stands only in a default file, the user config gets `provider`,
`account`, `repository` and `verified`. Nothing else in the file changes, no
comment and no order. Show the person what is different now:

```bash
diff 'FETCHED/config.yaml' ~/.config/pkgmgr/config.yaml || true
```

## Step 5: check the entry

```bash
pkgmgr config show NAME
pkgmgr clone NAME --preview
```

The first has to print `verified` with the key, the second a `git clone` of the
right address. Whether the owner signed a version shows only the clone itself.
After a yes:

```bash
pkgmgr clone NAME
```

It names the signed version it took, and when there is none it keeps nothing. The
`kvb-pkgmgr-install-refused` skill explains a refusal. At the end remove the
folder of step 1 and report the fingerprint, the second source, the entry and the
version that was taken.

## Rules

- Never say whose key it is; name who confirmed it and by what.
- Never import a key or write the config before step 2 ended with a yes.
- Never pin a key because the message of a refusal names it: that is the key of
  whoever signed, not of the owner.
- Never use `--no-verification`, also not to get the first clone.
