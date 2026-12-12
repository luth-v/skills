# Mac workers

The Linux parent uses this for IMPLEMENTATION and FIX only. The user enabled
isolated T3 worker threads for these stages. The existing thread stays on
Linux. Keep the user-facing conversation, pre-review, review, Git credentials,
commits, PRs and merges there. Do not use thread handoff. A linked
`delegate_task` cannot isolate a worktree.

## Eligibility

Read the config on Linux. It opts in one Git checkout and one linked T3
project. Do not add other repos on discovery. Only the owner can opt in.
Keep personal, Amy and Amanahfy work local on this managed machine.
Use the agreed stage driver, model and effort. Only Codex Astra 6.3 is
provisioned. For other providers, unsupported hosts or absent T3 tools,
run locally in auto and stop in explicit mac mode.

Inspect the plan, source and (for FIX) diff before setting `safe: true`.
This sends the whole non-ignored Git tree plus plan to the linked Mac. The
patch travels back in T3 command output and stays in the worker history.
No credentials, private evidence, production data, unrelated edits, locked
prototypes, external links, private dependencies unavailable on Mac, local
services, tasks requiring git history, or references the Mac can't resolve.
Never send secrets even with `mac`. Route uncertain cases locally in auto.
Only use a clean, dedicated Linux worktree under the configured repo's
`.worktrees/` for the first build. No extra commits between steps.

## Run a stage

Run the trusted local helper from Codex functions.exec. Pass actual values
from the run. Call the helper again for each operation. The helper opens a
temporary local T3 status page via mac-ab and uses only bridge file staging,
never attaches to a site. Read the mac-chrome skill before using that bridge.
No files are published.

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

- Use lowercase `implementation` or `fix`, absolute workspace and handoff
  paths, the full BASE SHA, `provider: 'codex'`, and `model: 'gpt-6.3-astra'`.
  For FIX follow the implementation's placement. If it ran locally stay
  local. If it ran remotely use mac again, falling back to local only for an
  auto run with a confirmed pre-launch block. A resumed FIX without recorded
  placement defaults to local unless explicitly requested.
- Auto samples Linux three times, three seconds apart. All samples must
  show CPU at least 75% or memory pressure. A forced Mac run skips only
  this trigger. Require an idle linked Mac with CPU below 60%, at least
  5 GB available memory and 10 GB free disk, and no reported pressure.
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
  package or reached a terminal state, including failure. Never close an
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

`~/.config/cook/mac.json` contains environmentId, projectId, root (absolute
Linux repo), macRoot (absolute Mac repo). Keep it private and outside Git.
Check both roots, linked environment and project ownership before enabling.
The Mac project needs a clean local main branch, Python 3, Git, shasum and
`~/.local/share/mkr-worker/activate.sh`. Linux needs Python 3, Git, and
the trusted Mekari mac-ab helper on PATH. Only use matching paired machines.
The worker sees the exact input in the index and worktree, including new files
from the build for FIX. Its HEAD stays on the Mac's local base.
The patch cap is 96,000 base64 characters and 4 MiB uncompressed.
Keep larger jobs local. A failed collection retains the work for recovery.

Linux keeps private job records in `~/.local/state/cook/mac/<id>.json`.
A surviving `active` file blocks new remote builds. For a confirmed launch
rejection with **no worker**, close the bridge via `python3 -B
~/.agents/skills/cook/scripts/transfer.py close ID` and release with the
same command using `release ID`. Never clear the lock on a timeout alone.
