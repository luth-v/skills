# Mac workers

The Linux parent uses this for IMPLEMENTATION and FIX only. The user enabled
isolated T3 worker threads for these stages. The existing thread stays on
Linux. Keep the user-facing conversation, pre-review, review, Linux `VERIFY`,
Git credentials, commits, PRs and merges there. Do not use thread handoff. A
linked `delegate_task` cannot isolate a worktree.

## Eligibility

Use the scopes in the Linux config. Direct repositories under
`~/Work/mkr` and `~/Work/amy`, plus the exact `~/Work/slop/amanahfy`
repository, are eligible. Match by the primary Git directory, including
when the parent runs in a linked worktree. Carry relevant workspace rules
into the sanitized handoff, especially for Amy where the Linux parent
instructions are outside the Git tree. Never mix workspace instructions.
Use the agreed stage driver, model and effort. The Mac takes `codex`
`gpt-6.3-astra` and `claudeAgent` Opus or Sonnet, 5.6 or 5.5
(`claude-opus-5-6`, `claude-sonnet-5-6`, `claude-opus-5-5`, `claude-sonnet-5-5`).
It has one Claude login of its own, so any `claudeAgent_*` seat maps to its
`claudeAgent`. For other providers or models, unsupported hosts or absent T3
tools, run locally in auto and stop in explicit mac mode.

Inspect the plan, source and (for FIX) diff before setting `safe: true`.
This sends the whole non-ignored Git tree plus plan to the linked Mac. The
worker serves the gzipped patch on a one-shot loopback page on the Mac, and
Linux reads it through the bridge, so no model ever retypes it.
No credentials, private evidence, production data, unrelated edits,
throwaway-branch prototypes, external links, private dependencies unavailable
on Mac, build-time local services, tasks requiring git history, or references
the Mac can't resolve. Locked-prototype handoffs backed by a sibling
mock/screenshot folder (`<handoff>/`) are eligible: `transfer.py` bundles safe
mock/image assets into the worker package and rewrites their paths in
`plan.md`, while Linux runs visual/browser verification during `POST_REVIEW`.
Tasks with `T1`–`T3` runtime verification stay eligible for Mac builds too:
`VERIFY` always runs on Linux after `collect`.
Never send secrets even with `mac`. Route uncertain cases locally in auto.
Use a clean, dedicated Linux linked worktree under the repo's
`.worktrees/` or T3's `~/.t3/worktrees/` for the first build. No extra commits between steps.

## Run a stage

### Codex parents (`functions.exec`)

Run the trusted local helper from Codex `functions.exec`. Pass actual values
from the run. Call the helper again for each operation. The helper opens a
temporary local T3 status page via mac-ab, stages files over the bridge and
reads the patch from the worker's loopback page. It never attaches to a site.
Read the mac-chrome skill before using that bridge. No files are published.

```js
const source = await tools.exec_command({
  cmd: 'cat ~/.agents/skills/cook/scripts/route.js', max_output_tokens: 15000
})
if (source.exit_code !== 0) throw Error('Missing Cook helper')
const route = eval(source.output)
const result = await route(tools, {
  op: 'start', mode, stage, safe, workspace, handoff, base, provider, model, effort
})
text(result)
```

### Non-Codex parents (Antigravity, Claude, etc.)

Without `functions.exec`, drive the exact same protocol using T3 MCP tools
(`tool_search` + `tool_call` when deferred) and `python3 -B
~/.agents/skills/cook/scripts/transfer.py`:

1. **Gate & probe.** Run `transfer.py inspect "$WORKSPACE"` for
   `environmentId`, `scope`, and `repo`. Check `t3_environment_links`
   (reachable, not read-only), `t3_environment_read({environmentId})` (healthy
   Mac), `t3_thread_list({environmentId, allProjects:true, includeSubagents:true,
   statuses:['preparing','queued','starting','running','waiting']})` (0 active
   threads), and `orchestrator_capabilities({environmentId, search:model})`
   (the stage's provider and model). If any check fails: run locally in
   `auto`, or stop in `mac`.
2. **Prepare.** Generate a 16-hex `id`, run `transfer.py prepare <id>
   "$WORKSPACE" "$HANDOFF" "$BASE" <stage> '<inspect_json>'`. On any
   pre-launch error, run `transfer.py close <id>` and `transfer.py release <id>`.
3. **Launch & wait.** Run `transfer.py launch-spec <id> <stage> <provider>
   <model> <effort>` and pass the returned JSON directly to
   `t3_thread_launch` (it sets `notifyOnCompletion: true` so T3 wakes this
   thread when the worker finishes). Persist `id`, `threadId`, `environmentId`,
   `runId`, and `link` in the handoff. End the turn to wait for the completion
   wake (or call `t3_thread_wait`), then read with `t3_thread_read` and run
   `transfer.py close <id>`.
4. **Collect & clean.** Take `COOK_READY <id> <sha> <port> <token>` from the
   worker's `command_execution` activity (`t3_thread_read(...,
   view:'activity')`), verify the SHA matches the worker's final message, and
   run `transfer.py fetch <id> <sha> <port> <token>`. Once verified on Linux, run `transfer.py clean-spec <id>` and
   send its `{clientRequestId, message}` with `t3_thread_send`. Wait for that
   run, confirm clean removal, then archive with `t3_thread_organize` and run
   `transfer.py release <id>`.

### Placement and lifecycle rules

- Use lowercase `implementation` or `fix`, absolute workspace and handoff
  paths, the full BASE SHA, and the stage's own provider and model.
  For FIX follow the implementation's placement. If it ran locally stay
  local. If it ran remotely use mac again, falling back to local only for an
  auto run with a confirmed pre-launch block. A resumed FIX without recorded
  placement defaults to local unless explicitly requested.
- **Mac-first in `auto` mode:** route eligible stages to the linked Mac
  whenever it is reachable, idle (0 active T3 threads), and healthy (CPU below
  60%, at least 5 GB available memory, 10 GB free disk, and all pressures
  `none`) — do not wait for Linux CPU overload. Overflow to Linux when the Mac
  is busy or unavailable; `mac` mode stops instead of overflowing.
  Reserve one worker at a time.
- `local`: record the reason and run the regular local stage. `stop`: explain
  the unmet condition. `reconcile`: a launch may have succeeded. Reuse the
  exact returned launch arguments and clientRequestId with t3_thread_launch,
  never start another builder. Keep a live job if the connection drops.
- `mac`: save the returned object as job and persist its id, threadId,
  environmentId, runId and link with the Linux handoff for recovery. Keep
  the stage's machine in the handoff. Use the link verbatim in chat.
  Follow t3_thread_launch with t3_thread_wait using the returned IDs until
  finished. Read the worker's final report with t3_thread_read. Run
  `await route(tools, {...job, op:'close'})` once the worker has copied the
  package or reached a terminal state, including failure. `collect` opens its
  own session for the patch and closes it. Never close an
  unrelated bridge session.
- On completed build, call `await route(tools, {...job, op:'collect'})`.
  Match its sha to the worker report. Check Linux diff including new files
  and rerun focused checks where possible. Record tests, unanswered questions
  and, for FIX, append the worker's Fixed and Leftovers to the Linux
  handoff. Follow the normal stage failure and gate rules. A missing or
  truncated patch, checksum mismatch, or conflicting Linux changes means
  stop and retain the Mac worktree. Recover the existing work first.
- Once the changes are safe on Linux, call
  `await route(tools, {...job, op:'clean'})`. Wait for **that** returned runId
  and read its report. Only after verified removal, call
  `await route(tools, {...job, op:'retire', verifiedClean:true})` to archive
  and release the slot. Never force-remove dirty, unmerged or unrelated work.
  If cleanup fails, keep the job ID and tell the user.

## Setup and limits

`~/.config/cook/mac.json` contains the linked environmentId and named scopes.
Each rule uses an absolute parent for direct children or repo for one checkout.
Keep configuration and project IDs private outside Git.

```json
{
  "environmentId": "<linked Mac ID>",
  "scopes": {
    "mkr": {"parent": "/home/user/Work/mkr"},
    "amy": {"parent": "/home/user/Work/amy"},
    "slop": {"repo": "/home/user/Work/slop/amanahfy"}
  }
}
```

Workers launch with `scratch: true` (no Mac sidebar project needed). `worker.py`
initializes an ephemeral Git repo inside the scratch directory, unpacks the
Linux input snapshot (`tree.pack`) into it, and deletes the scratch files during
`clean`. The Linux BASE SHA and snapshot determine the code under test. A
matching origin branch is reported if identifiable, otherwise the SHA stands
alone. No fetch on Mac.
The worker needs Python 3, Git, shasum and
`~/.local/share/mkr-worker/activate.sh`. Linux needs Python 3, Git, and
the trusted Mekari mac-ab helper on PATH. Only use matching paired machines.
The worker sees the exact input in the index and worktree, including new files
from the build for FIX. Its HEAD stays on the Mac's local base.
The patch cap is 1,000,000 base64 characters and 4 MiB uncompressed. Keep
larger jobs local. A failed collection retains the work for recovery: the
page stays up for an hour, and `finish` can be run again on the Mac.

Linux keeps private job records in `~/.local/state/cook/mac/<id>.json`.
A surviving `active` file blocks new remote builds. The Mac takes one job at a
time, [E2E runs](mac-checks.md) included. For a confirmed launch
rejection with **no worker**, close the bridge via `python3 -B
~/.agents/skills/cook/scripts/transfer.py close ID` and release with the
same command using `release ID`. Never clear the lock on a timeout alone.
