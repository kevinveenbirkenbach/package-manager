# start, stop, build, up, down, exec, ps, restart

pkgmgr runs a docker or docker compose command in the directory of every
selected repository.

```bash
pkgmgr up --all --preview
pkgmgr ps mytool
pkgmgr exec mytool -a web ls /app
```

| Command | Runs | Changes |
| --- | --- | --- |
| `start` | `docker start` | starts the containers named after `-a` |
| `stop` | `docker stop` | stops the containers named after `-a` |
| `build` | `docker build` | builds an image from the context given after `-a` |
| `up` | `docker compose up` | starts the containers of the compose file |
| `down` | `docker compose down` | removes the containers of the compose file |
| `exec` | `docker compose exec` | runs a command in a service |
| `ps` | `docker compose ps` | nothing |
| `restart` | `docker compose restart` | restarts the containers of the compose file |

`--preview` prints the command for each repository and runs nothing.

`up` stays attached to the containers of the first repository unless you
pass `-d` after `-a`. `down` with `-v` after `-a` also deletes the volumes
and their data.

Everything after `-a` goes to the tool. The words are joined with spaces
and run through the shell, so an argument that holds a space needs its
own quotes.

These commands take identifiers, `--all`, `--string` and `--category`.
They have no `--tag`. A repository whose directory is missing is skipped.
See [Selecting repositories](../concepts.md).
