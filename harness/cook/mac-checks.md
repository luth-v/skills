# E2E on the Mac

For a repo listed under `checks.repos` in `~/.config/cook/mac.json`, run
`make e2e` on the linked Mac first. This needs `delegate_task`; an agent told to
use no T3 tools runs it on Linux.

1. `python3 -B ~/.agents/skills/cook/scripts/mac_e2e.py prepare <checkout root>`
   snapshots the checkout, uncommitted changes included, and uploads it. Exit 3:
   the Mac is busy or away, so run `make e2e` on Linux.
2. Pass the returned `delegate` object to `delegate_task` unchanged, and end the
   turn to wait. Add no `role`: it puts text ahead of the prompt's first token.
3. The result is the `E2E_RESULT <id> exit=<code> tree=<tree>` line in the
   child's command output (`t3_thread_read`, `view:'activity'`), not its prose.
   The id and tree must be yours. For a merge gate, `committed` must be true.
4. `python3 -B ~/.agents/skills/cook/scripts/mac_e2e.py release <id>`, after a
   result or a failure. A forgotten E2E lock expires after an hour.

A red Mac run whose failures are not plainly from your change: confirm with
`make e2e` on Linux before calling the check red.

The first run on a Mac installs packages and the browser and takes longer. The
runner keeps its checkout under `~/.local/state/cook/checks/` there, and stops
the repo's Compose services after each run.

Config, next to `scopes`:

```json
"checks": {"projectId": "<a Mac project ID>", "repos": ["/home/user/Work/slop/amanahfy"]}
```

The Mac needs what Cook's workers need, plus Homebrew `flock` and a running or
startable OrbStack.
