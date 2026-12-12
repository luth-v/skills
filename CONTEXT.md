# Harness Skills (luth-v)

Agent install kit: CLI runners, the Cook pipeline, and Patrol.

## Language

**Harness**:
One of the four CLI runner skills — `claude`, `codex`, `cursor`, `opencode` — that spawn that product's CLI as a blocking subagent via `run.sh`. Used by scripted callers and by hand; no pipeline in this repo spawns through one.
_Avoid_: runner, wrapper, delegate skill, subagent skill

**Cook**:
The pipeline from an agreed task to a PR (handoff → pre-review → gate → build → review → optional fix → Visualize), T3 Code only. The parent spawns each stage as a fresh T3 delegated task on that stage's provider and model. Slash name `/cook`.
_Avoid_: Beer, Hold, let-them-cook

**Light run** / **Full run**:
The two sizes of a Cook, picked by risk rather than line count. Full is for money, login or security, database data or migrations, anything other apps or services call, or a plan resting on an unchecked fact; it adds the pre-review, the gate, and the code-quality review. Everything else is light and ends on a plain PR.
_Avoid_: small run, quick mode, tier

**Claim**:
A fact a Cook handoff rests on, marked checked or assumed. The pre-review ends each one confirmed, wrong, or unchecked.
_Avoid_: assumption (that is an Assumed decision), hypothesis

**Locked prototype**:
A prototype or mock whose look the user approved. It is the spec for what people see in a Cook: the look is kept and the wiring is rewritten, and the review compares screenshots against it.
_Avoid_: reference mock, visual reference, inspiration

**Serve**:
Merging a PR, asked for by the user at invocation (`/cook and serve`) or later ("serve it"). Without it, no agent merges.
_Avoid_: ship, auto-merge, land

**Babysit**:
The thread that opened a PR watching it until it merges or closes: answering feedback, fixing small things, and Serving when asked. Slash name `/babysit-pr`.
_Avoid_: PR feedback job, follow-up loop

**Plain PR**:
A PR that is its body and Evidence only, with no explainer or motion graphic: a light Cook, or a folder whose `AGENTS.md` says `PR explainer: off`.
_Avoid_: light PR, simple PR

**Beer**:
The archived `let-me-hold-your-beer` pipeline, one size for every change. Cook replaces it.
_Avoid_: using it as a live pipeline name

**Patrol**:
A single run that roams a repo looking for defects, follows Leads, and escalates to HQ. Runs as a Night patrol or an Inspection, T3 Code only. Scheduling is the caller's job, not the Patrol's. Slash name `/patrol`. Replaces Hunter.
_Avoid_: hunter, scan, audit, sweep, loop

**Night patrol**:
The unattended Patrol mode, run on a schedule. Defects only; a confirmed Report cooks to a PR (a draft by default), never a merge. Must be asked for by name.
_Avoid_: light patrol, scheduled mode, auto mode

**Joint patrol**:
A Patrol across two or more repos in one run, one worktree each, so a Lead can cross the contract between them. A confirmed Report names the repos its fix changes, in merge order; a Night patrol ships one PR per repo, linked to each other.
_Avoid_: multi-repo patrol, cross-repo patrol

**Seam Guard**:
A Guard of a Joint patrol whose start file sits on the contract between the repos, so every run checks both sides of it.
_Avoid_: contract guard, bridge guard

**Inspection**:
The attended Patrol mode, run by a human and the default. Also weighs architecture and product changes; a confirmed Report goes back to the human for grilling and never starts a pipeline on its own.
_Avoid_: dedicated patrol, manual mode, deep patrol

**Guard**:
One of the agents in a Patrol (three by default, in parallel) that roams the code from its own random start file, follows Leads, and returns up to three Reports on distinct causes, ranked by impact.
_Avoid_: hunter, scout, scanner

**Lead**:
Something suspicious the Guard is still checking. Most Leads are dropped; none leave the Patrol.
_Avoid_: candidate, finding, take

**Report**:
A Lead a Guard has checked enough to escalate to HQ. HQ gets all Guard Reports and investigates the strongest. It carries a scenario, the rule it breaks, and the cited code.
_Avoid_: take, ticket, finding

**HQ**:
The stronger agent that investigates a Report in depth and confirms or dismisses it. Only a confirmed Report can cook. Night patrol saves high-risk findings for human review and minor findings for a maintenance sweep.
_Avoid_: warden, consultant, confirmer, reviewer

**Visualize**:
The last stage of a Cook: opens or updates the PR through `/visualize-pr`, with its visual explainer unless it is a Plain PR.
_Avoid_: create-pr stage, PR stage, publish stage

**Parent–harness contract**:
Shared rules for how any parent talks to a Harness: `run.sh` paths and flags, live-log lookup, and skill-chaining stdin shape. Lives at `_shared/parent-harness-contract.md`.
_Avoid_: shared helpers, common docs, runner API

**Human gate**:
Pause after PRE_REVIEW before IMPLEMENTATION, in a Full run. It pauses only on `GATE: ASK`, for an open question where a key fact is wrong or can't be checked, users would see something not agreed, the choice is hard to undo or changes data or money, or another team is affected. `GATE=assume` never pauses: it takes each recommendation and records it as an **Assumed decision** for the PR's reviewer. Not a `RESUME=` value: after a stop, the human continues the same Cook in chat.
_Avoid_: mandatory approval, RESUME=gate
