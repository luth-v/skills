# Skills

Reusable skills for Claude Code, Codex, Cursor, and OpenCode, including
cross-harness CLI runners, the `/cook` pipeline, `/patrol`, `/visualize-pr`, and
`/babysit-pr`.

## Install with the skills CLI

Install a single skill globally:

```bash
npx skills add luth-v/skills --skill claude -g -y
```

Install all skills globally:

```bash
npx skills add luth-v/skills --all -g
```

Available skills:

- `claude`
- `codex`
- `cursor`
- `opencode`
- `cook`
- `patrol`
- `visualize-pr`
- `babysit-pr`

Each CLI harness skill is self-contained and requires its corresponding CLI to be
installed and authenticated. `/cook` takes an agreed task to a PR inside T3 Code,
light or full by risk, and `/cook and serve` carries on to merged. It expects
`thermo-nuclear-code-quality-review` and `code-review-matt` and does not need the
CLI harness skills. It ends on `/visualize-pr`, then `/babysit-pr` looks after the
PR. `GATE=assume` never pauses at the Human gate, recording each call as an Assumed
decision for the PR's reviewer.
`/patrol` runs one defect patrol in T3 Code on a detached worktree: three Guards
(by default) compare Leads in parallel. HQ groups related defects and checks the final outcome. A Night patrol
(`/patrol night`) saves risky changes for review, batches minor items and cooks at most one bounded fix (draft by default, optional `CAP=n` across repos). An Inspection
(the default) reports in chat. A Joint patrol (`REPO=` twice or more) roams several
repos at once and ships one linked PR per repo the fix needs.
`/visualize-pr` commits the reviewed work, writes a visual PR body, publishes an
explainer (via `artifacts` on GitHub, a canvas-style publisher on Bitbucket), and
opens or updates the PR. A folder opts out of the explainer with
`PR explainer: off` in its `AGENTS.md`.
`/babysit-pr` watches a PR from the T3 thread that opened it until it merges or
closes: it answers review comments, fixes small things, and merges only when asked.
`archived/` holds the two earlier pipelines, Beer (`let-me-hold-your-beer`) and
`let-them-cook`, which are not maintained; see ADR-0006.

## Install from a local checkout

Install `/claude` from this checkout:

```bash
npx skills add . --skill claude -g -y
```

Install all skills from this checkout:

```bash
npx skills add . --all -g
```
