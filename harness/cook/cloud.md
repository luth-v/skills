# Cloud stages

Runs a Cook stage on the provider's own cloud machine, so this PC only
coordinates. The parent, `PRE_REVIEW`, `VERIFY`, `VISUALIZE`, end-to-end runs,
commits, PRs and merges stay on the user's machines.

`~/.config/cook/cloud.json` says which folders may go. A folder it doesn't name
stays local, and so does a public repo, where the plan would be published.

| Scope transport | Stages in the cloud | How work travels |
| --- | --- | --- |
| `github` (own private repos) | `implementation`, `fix`, `post_review`, `adversarial`, `checks` | temporary `cook/<id>-in` and `cook/<id>-out` branches |
| `bundle` (Mekari) | `implementation`, `fix` | clean upload without history or a remote; a checksummed patch comes back |

On a `bundle` scope the builder and fixer are `claudeAgent claude-opus-5-6`
(`medium` light, `high` full) on the scope's own account, unless the user named
a model. Reviews stay local, on Codex or Antigravity.

On a `github` scope each stage keeps its Cook model. `claudeAgent` stages use
the default Claude account, whatever account the folder names: a folder's team
account must not receive the user's own repos.

## When

- `MACHINE: cloud` (`/cook cloud`): every stage above.
- `MACHINE: auto`: the same when `cloud.py mode` says `"auto": "cloud"`, which
  it does after five successful cloud runs. Before that, follow [mac.md](mac.md).
- `MACHINE: local` and `mac`: never.

Set `safe: true` only after reading the plan, and for a fix or review the diff:
no credentials, no production data, nothing the stage can only do with private
access. Private evidence is removed from the plan automatically. A plan that
needs it stays local.

Private packages and VPN services are unreachable there. The builder still
writes the code. Run the checks it reports as blocked on this PC after collecting.

## Run a stage

```sh
c() { python3 -B ~/.agents/skills/cook/scripts/cloud.py "$@"; }
c start '{"workspace":"/abs","handoff":"/abs/plan.md","base":"<BASE>","stage":"implementation","provider":"codex","model":"gpt-6.3-astra","effort":"high","safe":true}'
```

1. `start` waits for a free slot (two per provider, six in total), then answers:
   - `route: cloud`: save the `id` and `link` in the handoff as
     `CLOUD_<STAGE>: <id>` and give the user the link when there is one;
   - `route: local`: not eligible. Give the reason and run the stage as usual;
   - `route: busy` or `failed`: see **When it fails**.
2. Run `c wait <id>` as a background command, call `t3_background_wait`, and end
   the turn. After a restart, run `c wait <id>` again: it picks the job back up.
3. `c collect <id>` checks the result against what was sent and applies a build
   or fix to `WORKSPACE:`, uncommitted, like a local stage. It prints the
   `report` path. Append that report to the handoff: the builder's results, or
   the review sections with their `VERDICT:`. Then look at the diff yourself.
4. `c clean <id>` removes the job's own branches. With `deleteSession: true`,
   give the user the session link to delete, since it holds company code.
   Other sessions can stay in the provider's history.

Keep `WORKSPACE:` unchanged between `start` and `collect` of a build or fix.
Reviewers can share it with a local `VERIFY`, which doesn't edit code.

For the pre-PR re-check, start `adversarial` with `"fixJob":"<id of the cloud FIX>"`.
It gives the reviewer the right `FIX_BASE:`. After a local fix, re-check locally.

After the last code change on a `github` scope, start `checks`
(`antigravity gemini-helium xhigh`) alongside the re-check. Its result counts for
the `tree` that `collect` prints. It is proof for a commit only while
`git rev-parse <commit>^{tree}` is that same tree, and only where the repo's
merge gate accepts cloud checks. The run covers what the diff touches and what
depends on it. Read `### Out of scope` against the diff, and run here anything it
left out wrongly. `PASS` leaves out what the report lists under
`### Blocked`: run those on this PC. End-to-end runs follow
[mac-checks.md](mac-checks.md).

## When it fails

Don't ask the user. Say in one line what happened, and name it in the report.

1. `failed` without `quota`: `clean` it, then start the stage once more.
2. Second failure, or `busy` after its wait: run the stage with the same model on
   the Mac or this PC.
3. `quota: true`: the same plan pays for local runs, so skip the retry and use
   the **Out of usage** order in `SKILL.md`.
4. A `collect` that reports changed files or a moved branch: leave everything in
   place and look. Never start a second builder over uncollected work.

## After the run

When the PR is open and no cloud stage fell back, run `c record <handoff>`.

## Configuration

```json
{
  "scopes": {
    "own": {"parent": "~/Work/own", "transport": "github", "owner": "<github user>"},
    "work": {"parent": "~/Work/company", "transport": "bundle", "claudeConfig": "~/.claude-company"}
  },
  "antigravityProjects": ["<owner>/<repo>"],
  "limits": {"perProvider": 2, "total": 6},
  "defaultAfterRuns": 5
}
```

Each provider needs its own GitHub access. Antigravity also needs a project
named `<owner>/<repo>`, listed above. Without one, its stages run locally.
Job records live in `~/.local/state/cook/cloud/`.
