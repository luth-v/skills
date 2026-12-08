# Harness skills (luth-v)

Agent install kit: cross-harness runners (`claude` / `codex` / `cursor` /
`opencode`), shared live-log helpers, Cook (`/cook`), and Patrol (`/patrol`).
Earlier pipelines are under `archived/`.

## Install the skills

Use the standard skills CLI to install this repository's skills:

```bash
npx skills add luth-v/skills --all -g
```

Install one harness skill:

```bash
npx skills add luth-v/skills --skill claude -g -y
```

`/cook` runs its stages as fresh T3 Code delegated tasks and does not need the CLI
harness skills. Risk picks the size: a light run builds, reviews once, and opens a
plain PR; a full run verifies the plan's facts first and adds the code-quality
review. It ends on `/visualize-pr` and `/babysit-pr` (both in `engineering/`);
`VISUALIZE=off` stops before the PR. `GATE=assume` never pauses at the Human gate
and leaves each call in the handoff as an Assumed decision for the PR's reviewer.
`/patrol` runs one defect patrol per invoke, in T3 Code only: its Guards
(`GUARDS=`, default 5; `LEADS=` per Guard, default 15) and HQ spawn as T3 delegated tasks, and a Night patrol then cooks with
`GATE=assume`, opening a draft PR unless `DRAFT=no`. Two or more `REPO=` keys make a
Joint patrol across those repos, with one linked PR per repo the fix needs.

### skills.sh install

Install one harness globally:

```bash
npx skills add luth-v/skills --skill claude -g -y
```

Install all skills:

```bash
npx skills add luth-v/skills --all -g
```

### Prerequisites (not installed here)

- **`/thermo-nuclear-code-quality-review`**, **`/code-review-matt`** — required by Cook
- **`/visualize-pr`**, **`/babysit-pr`** — Cook's last two steps (this repo, `engineering/`)
- **T3 Code** — Cook, Patrol, and babysitting run only as T3 Code threads (need the `t3-code` MCP tools)
- **CLI auth** — `claude`, `codex`, `agent`/`cursor-agent`, and/or `opencode2` on PATH as needed

### Update

Update installed skills with the standard CLI:

```bash
npx skills update -g
```

For a local checkout, pull the repository and reinstall the selected skill:

```bash
git -C /path/to/skills pull
npx skills add /path/to/skills --skill claude -g -y
```

## Layout

```
harness/
  README.md          ← this file
  sync-shared.sh     regenerate each skill's self-contained `_shared/` runtime
  _shared/           live-log filter for CLI runners
    parent-harness-contract.md   run.sh paths/flags, SESSION=, LOG=, /skill-name chaining
  claude/            /claude skill + scripts/run.sh
  codex/             /codex skill + scripts/run.sh
  cursor/            /cursor skill + scripts/run.sh
  opencode/          /opencode skill + scripts/run.sh
  cook/              /cook T3 Code pipeline; no _shared/ runtime
    SKILL.md          the parent's flow
    pre-review.md     brief for the pre-review stage
    review.md         brief for the review stage
    locked-prototype.md  extra rules when the user approved a prototype's look
  patrol/            /patrol defect patrol (T3 Code; Guard and HQ as delegated tasks)
archived/
  let-me-hold-your-beer/   Beer, archived (ADR-0006)
  let-them-cook/           the Harness-spawned pipeline, archived (ADR-0005)
engineering/
  visualize-pr/      /visualize-pr commit + visual PR body + explainer
  babysit-pr/        /babysit-pr watch a PR until merged or closed
```

Every harness `SKILL.md` points at `_shared/parent-harness-contract.md` for the rules
shared by all parents; each keeps only its own flags, script behavior, and limits.

After changing `harness/_shared/`, run:

```bash
./harness/sync-shared.sh
```

Commit the generated per-skill `_shared/` copies with the source change.

Defaults live **only** in each skill’s `SKILL.md` table.

| CLI | `--model` | `--effort` | Default file |
|-----|-----------|------------|--------------|
| claude | yes | yes | `claude/SKILL.md` |
| codex | yes | yes | `codex/SKILL.md` |
| cursor | yes | no (effort in model slug) | `cursor/SKILL.md` |
| opencode | yes | yes | `opencode/SKILL.md` |

Agent should pass `--model` / `--effort` from that table or from user override. If omitted, `scripts/run.sh` parses the sibling `SKILL.md`. Do **not** hardcode defaults in `run.sh`.
