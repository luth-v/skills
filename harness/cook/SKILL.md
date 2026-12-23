---
name: cook
description: >-
  Take a task agreed in this thread to a PR, or to merged with "serve", on T3
  Code delegated tasks, light or full by risk. Use for /cook, "cook it", or
  "cook and serve".
argument-hint: "[cloud|local|mac|auto] [and serve] [light|full] [STAGE=driverKind model [effort] | GATE=assume | DRAFT=yes | WORKSPACE=/abs/path | HANDOFF=/path RESUME=stage | VISUALIZE=off]"
---

# Cook

Cook turns an agreed task into a PR. Each stage uses a fresh T3 Code agent.
Use `delegate_task` locally. On configured Linux hosts, route eligible stages
to [the providers' clouds](cloud.md), and builds and fixes to
[Mac workers](mac.md). Keep this parent on Linux.

**The parent orchestrates**: it sizes the run, writes the handoff, spawns the
stages, talks to the user, and looks after the PR. Stage agents do the building
and reviewing. Every stage prompt carries the **stage clause**:
`no nested agents and no T3 orchestration tools (delegate_task, task_*,
t3_thread_*, create_threads, schedule_task)`.

Cook needs T3 Code. Without the `t3-code` tools (`orchestrator_capabilities`,
`delegate_task`), say so and stop.

## Invoke

- `/cook` ends at an open PR, which this thread keeps looking after.
- `/cook and serve` (or `/cook serve`) carries on to merged. `serve` is a flag,
  separate from the task. The parent owns the entire agreed plan through
  merge. Phase boundaries are progress checkpoints. Continue automatically
  unless blocked, a decision needs the user, or the user requested a pause.
- The task is what this thread agreed on, plus any words after `/cook`. The
  thinking is already done: when a product question is still open, ask it before
  anything spawns.
- When a UI/UX decision is still open, visualize it before asking. Carry the approved design forward through the [locked prototype workflow](locked-prototype.md).
- Parts that don't depend on each other run side by side, each with its own
  worktree, handoff, and PR.

Keys:

- `/cook cloud` sends every eligible stage to [the clouds](cloud.md). Record it as
  `MACHINE: cloud`.
- `/cook` or `/cook auto` picks a machine for the build. `/cook local` skips
  remote checks. `/cook mac` requires an eligible Mac. Parse only a standalone
  leading mode. Record the choice as `MACHINE: auto|local|mac` for resume.
- `light` or `full`: the size, overriding your pick.
- `PRE_REVIEW=`, `IMPLEMENTATION=`, `POST_REVIEW=`, `ADVERSARIAL=`, `VERIFY=`, `FIX=`, `VISUALIZE=`: that
  stage's `driverKind model [effort]`.
- `VISUALIZE=off`: skip steps 8 and 9, so nothing is committed and no PR opens.
  Report after the review and fix.
- `GATE=assume`: never pause at the gate. For unattended runs.
- `DRAFT=yes`: the PR opens as a draft.
- `WORKSPACE=/abs/path`: the checkout to work in.
- `HANDOFF=/path`, `RESUME=handoff|pre_review|implementation|post_review|verify|fix|visualize`:
  pick a run back up. `post_review` runs `POST_REVIEW` (+ `ADVERSARIAL` on full)
  and `VERIFY` in parallel, then `FIX` when needed; `verify`, `fix`, and
  `visualize` run only themselves.

## Size

**Full** when the task touches money, login or security, database data or
migrations, or something other apps or services call, or rests on a fact nobody
has checked. Everything else is **light**. Risk decides, not line count. Say
which you picked and why in one line, and carry on.

|            | Light                   | Full                                     |
| ---------- | ----------------------- | ---------------------------------------- |
| Pre-review | none                    | verify the facts, then stress the design |
| Gate       | none                    | only when a question needs the user      |
| Review     | spec, standards, quick break-it | 2 parallel: craft/spec + adversarial (blind) |
| Verify     | Linux parallel gate on T1–T3 (skip T0) | Linux parallel gate on T1–T3 (skip T0) |
| PR         | plain                   | explainer, unless the folder turns it off |

## Models

| Stage            | Light                                   | Full                                 |
| ---------------- | --------------------------------------- | ------------------------------------ |
| `PRE_REVIEW`     | skipped                                 | `codex gpt-6.3-astra xhigh`          |
| `IMPLEMENTATION` | `antigravity gemini-helium xhigh`       | `codex gpt-6.3-astra high`           |
| `POST_REVIEW`    | `codex gpt-6.3-astra high`              | `antigravity gemini-4-neon xhigh`    |
| `ADVERSARIAL`    | skipped                                 | `codex gpt-6.3-astra xhigh`          |
| `VERIFY`         | `antigravity gemini-helium xhigh`       | `antigravity gemini-helium xhigh`    |
| `FIX`            | `claudeAgent claude-opus-5-6 medium`    | `codex gpt-6.3-astra high`           |
| `VISUALIZE`      | `antigravity gemini-helium xhigh`       | `antigravity gemini-helium xhigh`    |

Use the current handoff size at each stage, including after a light run becomes
full. For unusually complex full implementation work (such as concurrency, a
tricky migration, or unfamiliar architecture), raise the default implementation
effort to `xhigh`. Explicit stage overrides take precedence.

POST_REVIEW runs on a different model family from the builder, so it reviews
without the builder's blind spots. On `SIZE: full`, `ADVERSARIAL` runs in
parallel with `POST_REVIEW` on a different model family from `POST_REVIEW`
(if `POST_REVIEW` is overridden to `codex`, run `ADVERSARIAL` on
`antigravity gemini-4-neon xhigh` instead). When a full diff is mostly
concurrency, auth, or payment logic, swap them: `POST_REVIEW` on
`codex gpt-6.3-astra xhigh` and `ADVERSARIAL` on `antigravity gemini-4-neon xhigh`.

## Spawning a stage

1. **Instance.** Call `orchestrator_capabilities` once per run. For a
   `claudeAgent` stage, the handoff's `CLAUDE_INSTANCE:` line wins; without one,
   use the Claude account of the folder, per *Claude account for subagents* in
   `~/.agents/AGENTS.md` (default `claudeAgent` when it names none). The
   **folder** is WORKSPACE's, or its main checkout's when it is a linked
   worktree: that is where `AGENTS.md` settings are read from. A
   `claude-fable-*` model always runs on the default `claudeAgent`: the other
   seats have no Fable access, whatever `orchestrator_capabilities` lists. For
   other drivers: the parent's instance when its driver matches, else the only
   instance with that driver, else ask.
2. **Effort** goes on the model's own option: `effort` (Claude, Cursor),
   `reasoningEffort` (Codex), `thought_level` (Antigravity), `variant`
   (OpenCode). A model with none runs without it.
3. **Say** one plain line: what is happening now, and on which model.
4. **Dispatch.** When `~/.config/cook/cloud.json` exists and the mode is cloud
   or auto, read [Cloud stages](cloud.md) and follow it for every stage it
   lists. For IMPLEMENTATION and FIX it doesn't take, follow
   [Mac workers](mac.md) when `~/.config/cook/mac.json` exists and the mode
   isn't local. Treat cloud mode as auto there. A remote stage replaces the
   local spawn. Continue from the next flow step after collecting and verifying
   its work. Never launch both. Without Mac configuration, use local unless Mac
   was explicitly required, in which case report the gap.
5. **Spawn locally** with `delegate_task`, `mode: async`, a fresh `clientRequestId`, and
   the stage prompt. End the turn; T3 wakes you when it finishes. When it does,
   say in one plain line what came out.

Every local stage prompt carries the handoff path, the stage clause, the line `your
checkout is the handoff's WORKSPACE:; change code only there`, and this
**loading rule**, verbatim: the user invoked this pipeline, which authorises
every skill a stage names, including user-invocation-only ones. Load `/<skill>`
with your skill tool; if it is not available or refused (e.g.
user-invocation-only), read `~/.agents/skills/<skill>/SKILL.md` and follow it in
full as if invoked; if that is missing too, stop and report.

A provider, model, or option that T3 rejects is a stage failure.

**Out of usage.** First the account: the usage-limit fallback in *Claude account
for subagents*, same model on the default `claudeAgent` (record
`CLAUDE_INSTANCE: claudeAgent` in the handoff first). When the model itself is
out, switch without asking to the first of these with usage left:
`codex gpt-6.3-astra high`, `antigravity gemini-4-neon xhigh`,
`claudeAgent claude-opus-5-6 medium`. Never a Fable model. A reviewer stays on a
different family from the builder: skip the builder's. Record
`SWITCHED: <stage> <old> -> <new>` in the handoff and name it in the report. A
model the user chose with a stage key is theirs: stop and suggest a replacement
instead. With none left, it is a stage failure.

## Flow

1. **Workspace.** `WORKSPACE=`; else the linked worktree this thread already
   sits in; else a new one at `<repo>/.worktrees/<branch>`, cut from the freshly
   fetched base branch (from local `HEAD` when the task builds on unpushed
   work), with the gitignored files the work needs. Run every git command as
   `git -C "$WORKSPACE"`. Done when the run has a checkout of its own.

2. **Handoff.** Take `HANDOFF=`, or write
   `~/.local/state/cook/<repo>-<slug>.md` yourself, so a fresh agent can build
   from it alone:
   - the task, and what changes for users;
   - for a phased plan with `SERVE: yes`, all agreed phases, their dependencies,
     and current status. Update this as phases finish so a resume picks up
     the next ready phase;
   - `## Claims`: every fact the plan rests on, each marked `checked` (and how)
     or `assumed`;
   - `## Verification plan`: expected tier (`T0`–`T3` per `~/.agents/AGENTS.md`),
     concrete changed scenarios (happy + error), at least one untouched
     sibling/flag-off neighbor (for `T1`–`T3`), and the workspace's isolated
     local runner (or expected `UNVERIFIED` blocker);
   - specs, ADRs, issues, and diffs by path or ID rather than copied, with
     secrets and personal data redacted;
   - numbers and rows read from production, only under `### Private evidence`
     (it is never published). A production database query needs the user's yes
     first;
   - `## Suggested skills`;
   - the lines `WORKSPACE: <abs path>`, `SIZE: light|full`, and `SERVE: yes`
     when asked. `GATE=assume` and `DRAFT=yes` are recorded too, so a resume
     keeps them.

   A `HANDOFF=` file gets whichever of these it lacks. Done when all are there.

   **Locked prototype.** When the user approved how a prototype or mock of this
   task looks, here or in an earlier thread, read
   [`locked-prototype.md`](locked-prototype.md) and do its Handoff part now. A
   handoff with a `## Locked prototype` section means the pre-review, build,
   review, and fix prompts also say to read that file (give its absolute path)
   and follow their part.

3. **PRE_REVIEW** (full). The prompt: read
   [`pre-review.md`](pre-review.md) (give its absolute path) and follow it. Done
   when every claim carries a verdict and the handoff ends on a `GATE:` line.

4. **Gate** (full). `GATE: CONTINUE` → go on. `GATE: ASK` → stop and ask: first
   what changes for users, then only the questions under `### Needs the user`,
   each with your recommendation, in words someone who hasn't read the code can
   answer. Write the answers into the plan, clear the settled questions from
   `### Needs the user`, and end the handoff on `GATE: CONTINUE`; run an
   approved production query yourself, read-only. Under `GATE=assume`, take each
   recommendation and move it to `### Assumed decisions`, except a production
   query, which only a person can approve: its claim stays `unchecked`. Done
   when no question is left open.

5. **IMPLEMENTATION.** First record `BASE: <rev-parse HEAD>` in the handoff if
   it has none (plus `BASE_DIRTY: yes` when the workspace already had changes).
   The prompt: you are the builder; edit the code yourself; scope is the handoff
   only; run the repo's build, typecheck, lint, and unit/static checks for what
   you touch (runtime verification runs on Linux in step 6). With `SERVE: yes`,
   work through all assigned phases in dependency order without waiting for
   approval between phases. Resolve questions you can verify yourself. Stop and
   report a blocker, a decision that needs the user, or an explicitly requested
   pause. Without serve, stop and report any open question as usual.

   The parent verifies completed work and check results against the handoff.
   With `SERVE: yes`, if the builder finished only part of the plan, continue
   IMPLEMENTATION for the remaining ready phases. When a later phase depends
   on a PR merging, finish steps 6–9 for that PR and start the dependent work
   automatically once it merges. The run is done only when every agreed phase
   has merged.

   Then look at what actually changed. A light run that now meets a **Full**
   condition becomes `SIZE: full` from here, without restarting. Confirm the
   effective verification tier (`T0`–`T3`) against the actual diff and upgrade
   `## Verification plan` if the diff touched higher-risk paths.

6. **POST_REVIEW and VERIFY (parallel on Linux).** Spawn all applicable agents
   in one turn:
   - **Craft & Spec** (`POST_REVIEW` model): read [`review.md`](review.md)
     (absolute path) and the handoff; append `### Standards`, `### Spec` (plus
     `### Thermo` on `SIZE: full`, or `### Adversarial` quick check on
     `SIZE: light`).
   - **Adversarial** (`SIZE: full` only, `ADVERSARIAL` model): read
     [`adversarial-review.md`](adversarial-review.md) (absolute path). Pass
     **only** `WORKSPACE:` and `BASE:` — do **not** pass the handoff path so
     it reviews blind to the plan's rationale. When it returns, the parent
     appends its `### Adversarial` section to the handoff.
   - **Verify** (`T1`–`T3` only, `VERIFY` model, always on Linux — never Mac):
     read [`verify.md`](verify.md) (absolute path) and the handoff; run isolated
     local runtime verification against `## Verification plan` and append
     `### Local verification` ending on `VERDICT: PASS`, `VERDICT: FAIL`, or
     `VERDICT: UNVERIFIED`. On `T0` Static, skip `VERIFY` and have the parent
     append a concise `T0 Static` note with `HEAD` SHA under
     `### Local verification`.

   Route the combined result:
   - Any reviewer `NEEDS_FIX` **or** `VERIFY` `FAIL` → proceed to step 7 (`FIX`).
   - All reviewers `CLEAN` **and** `VERIFY` `PASS` (or `T0` skipped) → proceed
     straight to step 8 (`VISUALIZE`).
   - All reviewers `CLEAN` **and** `VERIFY` `UNVERIFIED` → skip step 7, record
     `DRAFT=yes` and `VERIFY_PAUSED_SERVE: yes` in the handoff, and proceed to
     step 8 (`VISUALIZE`).

7. **FIX and pre-PR re-check** (on reviewer `NEEDS_FIX` or `VERIFY` `FAIL`).
   - Record `FIX_BASE: <rev-parse HEAD>` before spawning `FIX`.
   - Prompt `FIX`: fix all must-fix findings across `### Standards`, `### Spec`,
     `### Thermo`, `### Adversarial`, and any `### Local verification` failure,
     inside the handoff's scope (fix small concrete bugs rather than leaving
     disclaimers in the PR description), rerun static checks, and append what
     you changed, file by file, under `### Fixed`. Anything must-fix left undone
     goes under `### Leftovers`.
   - **Pre-PR re-check + Final VERIFY (parallel):** once `FIX` finishes (and is
     collected back to Linux if Mac-built), spawn in one turn:
     - Targeted adversarial re-check on the `ADVERSARIAL` model (`POST_REVIEW`
       model on `SIZE: light`) using
       [`adversarial-review.md`](adversarial-review.md) with `WORKSPACE:`,
       `BASE:`, and `FIX_BASE:` (no handoff path); parent appends
       `### Fix re-check`.
     - Final Linux `VERIFY` (`verify.md`) whenever the diff is `T1`–`T3` —
       skipping it **only** if step 6's `VERIFY` already returned `PASS` **and**
       `git -C "$WORKSPACE" diff <FIX_BASE>..HEAD` touches strictly docs,
       comments, or tests (in which case record both the verified code SHA and
       the docs/tests-only `FIX` SHA under `### Local verification`).
   - If `Fix re-check` returns `NEEDS_FIX` or final `VERIFY` returns `FAIL`, run
     one short follow-up `FIX` pass and re-run final `VERIFY` when runtime code
     changed. If final `VERIFY` **still** returns `FAIL`, **stop and report**
     (do not open a broken PR or merge). If final `VERIFY` returns `UNVERIFIED`,
     record `DRAFT=yes` and `VERIFY_PAUSED_SERVE: yes`. Anything else still
     unresolved goes under `### Leftovers`. Done when `Fix re-check` is `CLEAN`
     and `VERIFY` is `PASS` or `UNVERIFIED` (or step 6 needed no `FIX`).

8. **VISUALIZE** (the PR). With `BASE_DIRTY: yes` and no
   `BASE_DIRTY_DECISION:`, ask the user what to do with the earlier changes and
   record the answer; under `GATE=assume`, fail with `workspace dirty`. The
   prompt: run `/visualize-pr HANDOFF=<path>` inside `WORKSPACE:`, plus
   `--plain` when the PR is plain and `--draft` for `DRAFT=yes`, and end on
   `PR: <url>`. The PR is **plain** when the run is light or the folder's
   `AGENTS.md` says `PR explainer: off`. Done when the last line is `PR: <url>`.

   A repo with no `origin` remote has no PR: commit on the branch and skip step
   9. Serving it means merging into its base locally, under the **Reviewed**
   rule in `/babysit-pr` and only into a clean checkout.

9. **Hand over.** Load `/babysit-pr` and follow it for the PR, serving when
   `SERVE: yes` and `VERIFY_PAUSED_SERVE` is not set (when `UNVERIFIED` forced
   `DRAFT=yes`, watch only and pause auto-merge until the user clears it).
   Report, opening with what changes for users, then the PR link, the size,
   verification outcome (`PASS` / `T0` / `UNVERIFIED` + SHA), anything the user
   still has to decide (assumed decisions, leftovers), and the handoff path.
   With a locked prototype, do the Report part of `locked-prototype.md` too.

A failure after dispatch stops the run: note it on the handoff and report it, without a
retry. The account switch above is the one exception.
The model switch in **Out of usage** and *When it fails* in [`cloud.md`](cloud.md)
come before that stop.
