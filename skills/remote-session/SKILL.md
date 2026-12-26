---
name: remote-session
description: Start a new remote-controlled Claude Code session for a named project - find the project folder, open a new herdr workspace there and launch `claude --remote-control` in it, so the session can be driven from the Claude mobile or web app. Use when the user asks for a "new remote session for <project>", a "remote-controlled session", or wants to start a session on this machine to continue from their phone. Requires the herdr skill and `HERDR_ENV=1`. Keywords - remote session, remote control, rc, herdr workspace, phone.
---

# Remote Session

Opens a new herdr workspace in a project folder and starts Claude Code there with Remote Control enabled. The user can then pick the session up in the Claude app (Code tab) or at the printed `claude.ai/code/...` URL.

Written against herdr's socket CLI and Claude Code's `--remote-control [name]` flag. The installed binaries are the authority: check `herdr workspace`, `herdr agent` and `claude --help` before relying on a flag not shown here.

## Rules

- Requires `HERDR_ENV=1` (this agent runs inside a herdr pane). If it is not set, say so and stop.
- Never guess the folder. Exactly one match: use it. Several or none: ask the user.
- Always pass `--no-focus`; the user's current view stays where it is.
- Never answer a trust, login or permission dialog in the new session. Report it to the user.
- Do not close workspaces you did not create in this session unless asked.

## 1. Find the project folder

The user names a project, e.g. "a new remote session for myproject". Look for a directory of that name (case-insensitive, exact name) next to where you are, then in common code roots:

```bash
find . .. ~/src ~/code ~/projects ~/dev -maxdepth 1 -type d -iname '<project>' 2>/dev/null
```

- Resolve results to absolute paths and drop duplicates (`.` and `..` can overlap the code roots).
- No exact match: retry with `-iname '*<project>*'` and show the candidates to the user instead of picking one.
- If the user gave a path, use it as is after checking it exists.

## 2. Create the workspace and start Claude

`<name>` is the folder name. The herdr agent name must match `[a-z][a-z0-9_-]{0,31}` and be unique among live agents, so lowercase it and replace other characters with `-`. If `herdr agent list` already shows that name, a session for this project is probably running: tell the user and ask before starting a second one (e.g. as `<name>-2`).

```bash
out=$(herdr workspace create --cwd "<dir>" --label "<name>" --no-focus)
ws=$(echo "$out" | jq -r '.result.workspace.workspace_id')
pane=$(echo "$out" | jq -r '.result.root_pane.pane_id')
herdr agent start "<name>" --kind claude --pane "$pane" -- --remote-control "<name>"
```

`agent start` returns once Claude is ready for input (30 s default timeout). Everything after `--` goes to `claude`; add further flags there if the user asked for them (e.g. `--model`).

## 3. Verify

```bash
herdr pane wait-output "$pane" --regex 'https://claude\.ai/code/\S+' --source visible --timeout 30000 | jq -r '.result.matched_line'
```

A healthy start prints a line like `/remote-control is active · Continue here, on your phone, or at https://claude.ai/code/session_...`.

If `agent start` fails with `agent_not_ready`, or the URL never appears, run `herdr pane read "$pane" --source visible --lines 60` and report what it shows. Usual causes:

- **Folder trust dialog** - shown the first time Claude runs interactively in a folder. Do not accept it on the user's behalf; tell them the workspace is waiting on it. Accepting is their decision (`herdr agent send-keys <name> enter` only if they say so).
- **Not logged in / login expired** - the user has to run `/login` in that pane.
- **Remote Control unavailable** for the account or disabled by policy - report the message verbatim.

Leave the workspace in place in all of these cases so the user can look at it.

## 4. Initial prompt (optional)

Only if the user gave a task for the new session, and only after step 3 succeeded:

```bash
herdr agent prompt "<name>" "<task>"
```

Add `--wait --timeout <ms>` only if the user wants the result reported back here.

## 5. Report

Tell the user, briefly:

- the folder used,
- the herdr workspace label and id (`$ws`) and the agent name,
- the session URL from the pane,
- where to find it: Claude app > Code tab, session named `<name>`, listed under this machine.

## Stop a session

Only when asked: `herdr agent prompt "<name>" "/exit"`, then `herdr workspace close "$ws"`.
