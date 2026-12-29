# Idea vault MCP server

Lets agent sessions on a remote machine use the vault on your machine, without copying it there. The server listens on `127.0.0.1:8765`. How the remote machine reaches it is up to you.

## Setup

You need [uv](https://docs.astral.sh/uv/).

**On your machine**, start the server and leave it running:

```sh
uv run --script server/idea_vault_mcp.py --vault ~/.claude/idea-vault
```

`--port` changes the port. `--source <name>` changes the tag of the buffer and sleep log entries (default: `remote`). `IDEA_VAULT_PATH` can replace `--vault`.

**On the remote machine**, once:

```sh
git clone https://github.com/peterporfy/llm-toolbox ~/llm-toolbox
mkdir -p ~/.claude/skills
ln -s ~/llm-toolbox/skills/idea-vault ~/.claude/skills/idea-vault
claude mcp add --transport http --scope user idea-vault <url>/mcp
```

`<url>` is the address where that machine reaches the server. Requests must arrive with a localhost `Host` header, any other is rejected.

## How it protects the vault

- **No silent overwrites:** a write needs the hash of the version it is based on, and fails if the file changed since.
- **Only the vault:** tools take slugs, not paths, and symlinks inside the vault are not followed.

## What it doesn't protect

- **It never runs git.** Like local sessions, it only edits files, and committing them is up to you.
- **There is no authentication.** Anyone who can reach the server can read and change the whole vault, so restrict who can, and stop it when you don't need it.
- **What a session reads leaves your machine.** It goes to the model provider and into the session transcripts on the remote machine.
- **Memories can be poisoned.** A remote agent could store something malicious it read elsewhere. Review the diff before committing it.

## Tests

```sh
cd server && uv run --no-project --with 'mcp>=2.4,<3' --with pytest pytest
```
