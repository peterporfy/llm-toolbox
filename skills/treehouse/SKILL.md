---
name: treehouse
description: Acquire, inspect and release git worktrees from a treehouse pool (the `treehouse` CLI), especially for giving another agent an isolated checkout. Use when the user mentions treehouse, asks for a new worktree of a repo, or wants an agent started in its own worktree. Pairs with the herdr skill to open that worktree in a new tab or pane with an agent running in it. Keywords - treehouse, worktree, lease, pool, slot.
---

# Treehouse

Treehouse keeps a pool of reusable, pre-warmed git worktrees per repository so several agents can work on the same repo in parallel. Slots live at `~/.treehouse/<repo>-<hash>/<slot>/<repo>`.

Written against treehouse v3.1.8. The installed binary is the authority: check `treehouse <command> --help` before relying on a flag not shown here.

## Rules

- Run `treehouse` from the repository's **main checkout** (e.g. `~/src/khepri`). The pool is found from the repo you are standing in. `return <path>` is the exception: it works from anywhere.
- As an agent, always acquire with `--lease`. Plain `treehouse get` opens an interactive subshell, which hangs a non-interactive caller and makes `herdr agent start` reject the pane as busy.
- Never run `return --force`, `return --all`, `destroy` or `prune`, and never return a slot you did not acquire in this session, unless the user explicitly asks. `return` resets the worktree, so uncommitted changes in it are discarded.
- If a command fails, report the exact error and stop. Do not retry blindly: a failed acquire can leave the slot quarantined, and a retry may quarantine another.

## Inspect the pool

```bash
cd ~/src/<repo> && treehouse status          # add --json for scripts
```

The first column is the slot name. States:

- `available` - free; a later `get` may hand it out.
- `in-use` - a process is running inside it (plain `get` subshell).
- `leased` - durably reserved; never handed out or pruned until returned, even with nothing running in it.
- `dirty` - has uncommitted changes and nobody holding it.
- `leased ... (held by quarantined: ...)` - a previous acquire failed part-way (e.g. "worktree seeding failed"). Leave it alone and tell the user.

## Acquire a worktree

```bash
cd ~/src/<repo>
treehouse get --lease --json -b <branch>     # new branch, e.g. porfy/<topic>
treehouse get --lease --json                 # no branch: detached HEAD
```

`--json` prints `{"path": ..., "lease_id": ..., "base_branch": ...}` on stdout; banners go to stderr. Read `path` from it.

- Prefer `-b <branch>` whenever the work will be committed or pushed. Without it the worktree is on a detached HEAD, where Graphite (`gt`) and `gh stack` refuse to create or track branches. `-b` fails if the branch already exists.
- The worktree is cut from the **remote** default branch after a fetch, not from the local one. A new branch can therefore be ahead of local `main`; that is expected. Use `--base <branch>` to cut from something else, `--no-fetch` to skip the fetch.
- To protect a slot that is already in use (acquired with plain `get`), run `treehouse lease <slot-name>`. It only records the lease and never touches the files.

## Open it in herdr with an agent

Requires the herdr skill and `HERDR_ENV=1`. Read IDs from each JSON response; do not guess them.

```bash
out=$(herdr tab create --workspace "$HERDR_WORKSPACE_ID" --cwd "<path>" --label <name> --no-focus)
pane=$(echo "$out" | jq -r '.result.root_pane.pane_id')
herdr agent start <name> --kind claude --pane "$pane"            # add: -- --model opus
herdr agent prompt <name> "<task>" --wait --timeout 570000
herdr agent read <name> --source recent-unwrapped --lines 400
```

Use `herdr pane split --current --direction <right|down> --cwd "<path>" --no-focus` instead of `tab create` for a pane in the current tab. `agent read` returns plain text, not JSON.

## Release

A lease never expires. Release it when the work is finished, or tell the user it is still held:

```bash
git -C "<path>" status --short               # check for uncommitted work first
treehouse return "<path>"
```

- If the worktree has uncommitted changes, do not return it; ask the user. `return` asks before discarding them, and a non-interactive caller cannot answer.
- Returning keeps any branch created with `-b`: the slot goes back to detached, the branch stays in the repo. Deleting it is a separate decision for the user. `git branch -d` may call it "not fully merged" simply because local `main` is behind the remote.
- When an agent was running in the worktree, stop it and close its tab or pane before returning (`herdr agent prompt <name> "/exit"`, then `herdr tab close <tab-id>`).
