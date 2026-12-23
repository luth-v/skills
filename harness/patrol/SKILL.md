---
name: patrol
description: One defect patrol on detached worktrees, in one repo or a Joint patrol across several — a Night patrol opens a PR (a draft by default), an Inspection reports in chat.
disable-model-invocation: true
argument-hint: "[night|inspect] [area] [REPO=name:root[:area] …] [SEAM=name:area …] [GUARDS=n] [LEADS=n] [DRAFT=yes|no] [CAP=n] [GUARD=driverKind model [effort]] [HQ=driverKind model [effort]] [STAGE=driverKind model [effort] …]"
---

# Patrol

One run. Several **Guards** roam the repo on a detached worktree, each from its own random start file, and follow **Leads**. Each Guard compares Leads and brings back up to three distinct **Reports**. **HQ** groups related Reports and chooses at most one fix. A Night patrol cooks one complete, bounded fix or saves findings for review. An Inspection reports in chat. Scheduling stays with the caller.

A **Joint patrol** roams several repos in one run, one worktree each, so a Guard can follow a Lead across the contract between them. Its Report may need a change in more than one repo; a Night patrol then ships one PR per repo, in merge order, linked to each other.

The Patrol parent is a thin orchestrator: it runs the shell, spawns the Guards and HQ, and drives the pipeline. It reads code only through them.

## Invoke

`/patrol [night|inspect] [area] [KEY=value …]`

- **Mode.** `night` → Night patrol. Bare `/patrol` or `inspect` → Inspection.
- **Area.** The remaining bare tokens. An existing path means that path's tracked files, and a glob (with `*`) means the tracked files it matches. Anything else means the tracked paths that contain the name (case-insensitive). No area means the whole repo.
- **Repos.** Without `REPO=` keys, the patrol has one repo: `ROOT` is the repo root of the cwd, named after its basename, with the bare-token area. `REPO=<name>:<abs root>[:<area>]`, given two or more times, makes a **Joint patrol**: `<name>` is a short `[a-z0-9-]` label, and `<area>` follows the **Area** rule inside that repo. A Joint patrol takes no bare area tokens. One `REPO=`, a bare area beside `REPO=`, a repeated name, or a root that is not a git repo root → `idle: bad invoke: REPO`.
- **Keys.** `GUARD=` and `HQ=` override the **Models** rows, in both modes. `GUARDS=<n>` (default 3) is how many Guards run in parallel. `LEADS=<n>` (default 15) is how many Leads each Guard may follow. Both take a positive integer; anything else → `idle: bad invoke: <key>`. `SEAM=<name>:<area>` (Joint patrol only, repeatable) adds a **Seam Guard**, whose start file is drawn from that area of repo `<name>`. A Joint patrol needs `GUARDS` ≥ repos + seams → else `idle: bad invoke: GUARDS`.
- **Night patrol only.** Optional `CAP=<positive integer>` limits total open Patrol PRs across all participating repos. Omit for no limit. Invalid → `idle: bad invoke: CAP`. `DRAFT=yes|no` (default `yes`): whether each PR opens as a draft. Stage model overrides (`PRE_REVIEW=`, `IMPLEMENTATION=`, `POST_REVIEW=`, `FIX=`, `VISUALIZE=<model>`) go to cook unchanged, in cook's shape. Patrol sets cook's `GATE`, `DRAFT`, `HANDOFF`, `WORKSPACE`, and `RESUME` itself, so those keys, `VISUALIZE=off`, and any other DRAFT value → `idle: bad invoke: <key>`.
- An Inspection takes only `GUARD=`, `HQ=`, `GUARDS=`, `LEADS=`, `REPO=`, and `SEAM=`; any other key → `idle: bad invoke: <key>`.

Done when the mode, the repos with their areas, the seams, `GUARD`, `HQ`, `GUARDS`, `LEADS`, `DRAFT`, and the pass-through list are bound.

## Models

| Role    | Default (`driverKind model [effort]`) |
| ------- | ------------------------------------- |
| `GUARD` | `antigravity gemini-helium xhigh`     |
| `HQ`    | `codex gpt-6.3-astra medium`          |

For Night patrol only, pass these overrides to Cook. Explicit invoke overrides win. Use Cook's size decision and recompute at each stage if light becomes full. Leave other Cook users unchanged.

| Stage | Light | Full |
| --- | --- | --- |
| PRE_REVIEW | skipped | `claudeAgent claude-opus-5-6 high` on the project's Claude seat |
| IMPLEMENTATION | `antigravity gemini-helium xhigh` | `codex gpt-6.3-astra high` |
| POST_REVIEW | `codex gpt-6.3-astra high` | same |
| FIX | `codex gpt-6.3-astra medium` | same |
| VISUALIZE | `antigravity gemini-helium xhigh` | same |

Scheduled runs use the caller's quota preflight. On this machine `python3 ~/.agents/skills/patrol/quota.py` checks Neon and Astra. Immediately before Full pre-review only, check `python3 ~/.agents/skills/patrol/quota.py <CLAUDE_INSTANCE>` (and `~/.local/state/claude-quota-cooldown.json`). A nonzero exit means unavailable (at least 90% used, missing, in a recorded cooldown, or older than 30 minutes; while Anthropic rate-limits usage reads, a Claude reading up to 6 hours old still counts if it is below 50%). When the project seat is unavailable or hits a usage limit, check `python3 ~/.agents/skills/patrol/quota.py claudeAgent` and fall back to the default `claudeAgent` seat (recording any `resetsAt` in `~/.local/state/claude-quota-cooldown.json` per *Claude account for subagents*). Stop without skipping a required review only if `claudeAgent` is also unavailable or hits a usage limit: clean up and end on `idle: quota unavailable (<provider>)`. If a paired PR already opened, follow step 7's partial-failure rule.

## Runtime

Patrol runs only in T3 Code. Without the `t3-code` tools (`orchestrator_capabilities`, `delegate_task`) → `idle: needs t3`.

**Guard and HQ** each spawn the way cook spawns a stage (see **Spawning a stage** in `/cook`): a fresh `delegate_task`, `mode: async`, on the role's instance, model, and effort, then end the turn until T3 wakes the parent. The Guards spawn together, so the parent keeps ending its turn until every Guard has woken it. T3 has no read-only mode, so every Guard and HQ prompt ends with the **stage clause**, verbatim, plus the scope line:

> no nested agents and no T3 orchestration tools (delegate_task, task_*, t3_thread_*, create_threads, schedule_task). Read and search only inside `<WT>`; write nothing and run no git command that changes state.

In a Joint patrol, `<WT>` lists every repo's worktree, as `<name>: <path>`.

**Write check**, after all Guards finish and after HQ, for every repo: `git -C "$WT" status --porcelain` is empty, and `ROOT`'s HEAD and `git status --porcelain` match the step-1 snapshot. Any difference → `idle: <role> wrote files`, before anything else runs.

**Pipeline.** Only a confirmed Night patrol within its cap cooks: load `/cook` with your skill tool, and the Patrol parent acts as cook's parent, once per PR. A Night patrol never serves. T3's async wake means it spans several turns. Hold cook's hand-over step (`/babysit-pr`) until the PR loop ends, finished or failed, then run it for every PR that opened, followed by Patrol's Cleanup and closing line.

## Flow

Steps 1–3 and Cleanup run once per repo; each binds that repo's `ROOT`, `WT`, `SHA`, and platform under the repo's name. Leave every `WT` unset at the start. Every `idle: <code>` runs **Cleanup** first for each repo whose `WT` is set, then ends on the closing line.

1. **Platform and snapshot.** Read the platform from `git -C "$ROOT" remote get-url origin`.
   - `bitbucket.org` → Bitbucket. `bitbucket-api` refuses any cwd outside `~/Work/mkr/`, so the parent runs every Bitbucket call from `ROOT`: check with `(cd "$ROOT" && bitbucket-api GET /user)`. Bind `BB_REPO` (`workspace/repo`) from the `origin` URL path, stripping `.git`.
   - Anything else → GitHub. `command -v gh` and `gh auth status` succeed. Bind `GH_REPO` (`owner/repo`) from `ROOT`: `gh repo view --json nameWithOwner --jq .nameWithOwner`, else parse the `origin` URL (hosts `github.com` and `github.com-*` are GitHub; take `owner/repo` from the path, strip `.git`). Pass `-R "$GH_REPO"` to every `gh` call: auto-detect from `origin` is wrong on SSH host aliases.
   - Snapshot the user's checkout: `ROOT_HEAD=$(git -C "$ROOT" rev-parse HEAD)` and `ROOT_STATUS=$(git -C "$ROOT" status --porcelain)`.

   Done when the platform tool answered and both snapshot values are bound. Otherwise `idle: gh missing` (add: install `gh`, then `gh auth login`) or `idle: bitbucket unavailable`.

2. **Worktree.**

   ```bash
   git -C "$ROOT" fetch origin
   BASE=$(git -C "$ROOT" symbolic-ref --quiet --short refs/remotes/origin/HEAD) # else origin/main if it exists, else origin/master
   WT="${TMPDIR:-/tmp}/patrol-$(basename "$ROOT")-$$"
   git -C "$ROOT" worktree add --detach "$WT" "$BASE"
   SHA=$(git -C "$WT" rev-parse HEAD)
   ```

   Done when `$WT` exists and `SHA` is set. Otherwise `idle: fetch failed`.

3. **Open patrol PRs.** List open PRs whose source branch starts with `patrol/`: repo name, title, branch, URL, and the first lines of the body.
   - GitHub: `gh pr list -R "$GH_REPO" --state open --limit 1000 --json url,title,body,headRefName` (the default page is 30), keeping `headRefName` that starts with `patrol/`.
   - Bitbucket, from `ROOT`: `bitbucket-api GET "/repositories/$BB_REPO/pullrequests?pagelen=50&q=state%3D%22OPEN%22%20AND%20source.branch.name~%22patrol%2F%22&fields=next,values.title,values.source.branch.name,values.links.html.href,values.description"`, following `next` until it is absent. Keep the state inside `q`: Bitbucket ignores a separate `state=OPEN` when `q` is present and returns merged and declined PRs too. `~` means *contains*, so keep only branch names that start with `patrol/`.

   This list, every repo's PRs in one, goes to every Guard and HQ, so a **covered** Lead costs one Lead instead of the whole run. Done when the list (possibly empty) is in hand. A failed call → `idle: <platform> failed`. With CAP, stop before spawning Guards if the combined count reaches CAP → `idle: pr cap reached (<count> open)`.

4. **Area and start files.** The parent's shell picks the start files, so runs differ. Resolve each area to paths, then draw distinct tracked text files at random, minus vendored, lock, and minified paths. The candidates of one area, in its repo:

   ```bash
   git -C "$WT" ls-files --eol -- <area paths> \
     | awk '$1 != "i/-text" && $1 != "i/" {sub(/^[^\t]*\t/, ""); print}' \
     | grep -viE '(^|/)(vendor|node_modules|third_party|dist|build)/|\.lock$|-lock\.(json|ya?ml)$|\.min\.(js|css)$'
   ```

   For a name area, `<area paths>` is the output of `git -C "$WT" ls-files | grep -iF -- "<name>"`. Resolve every area set before the draw: an empty set → `idle: area not found` right there, since git reads an empty pathspec as the whole repo.
   - **One repo:** pipe the candidates to `shuf -n "$GUARDS"`.
   - **Joint patrol:** prefix each candidate with `<name>:`. Draw one file from each repo's candidates, then one from each seam's area (marked as that seam's Guard), then fill the rest of `GUARDS` from the union of every repo's candidates, skipping files already drawn.

   Without `shuf` (macOS), use `awk -v n="$N" 'BEGIN{srand()} {l[NR]=$0} END{for (i=NR; i>1; i--) {j=int(rand()*i)+1; t=l[i]; l[i]=l[j]; l[j]=t} for (i=1; i<=NR && i<=n; i++) print l[i]}'` in its place. Fewer candidates than `GUARDS` runs one Guard per file. Done when at least one path is bound; the number of paths is the number of Guards. An empty draw → `idle: area not found`.

5. **Guards.** For Night patrol, assign the first Seam Guard (otherwise the first Guard) the **Control coverage** brief below in addition to its normal scope. Use one existing slot. Spawn one Guard per start file, all at once, each with `GUARD`. Prompt, in order:
   1. the **Guard job**, with `LEADS` filled in, plus **Control coverage** for the assigned Guard,
   2. **Report bar** and **Report shape**, pasted verbatim (a Guard sees no parent chat and never reads this file),
   3. the mode, every repo's name, area, `$WT`, and `SHA`, that Guard's start file (and, for a Seam Guard, that it is one), and the open-PR list,
   4. the stage clause and scope line.

   Wait until every Guard has finished, then run the **Write check** once (`idle: guard wrote files`). A Guard counts only when its final message ends on `GUARD: REPORT` with one to three Reports above it (split on a standalone `---`, number each separately for HQ), or on `GUARD: IDLE`; a malformed line or failed spawn drops that Guard. Done when every Guard is counted or dropped. At least one Report → step 6 with all of them. No Report and at least one `GUARD: IDLE` → `idle: nothing met the bar`. Every Guard dropped → `idle: guard failed`.

6. **HQ.** Spawn with `HQ`. Prompt: the **HQ job**, the same pasted bar and shape, every Guard Report (numbered), the mode, every repo's name, area, `$WT`, and `SHA`, the open-PR list, and the stage clause and scope line. Then run the **Write check**. Accept one Report ending in `HQ: CONFIRMED`, a Night-only `HQ: DEFERRED` with **Review** or **Batch** entries, or `HQ: DISMISSED` without a Report. After validating the response, save any deferred entries per **Deferred findings** before continuing. `DEFERRED` → `idle: deferred`. `DISMISSED` → `idle: hq dismissed`. A malformed line, failed spawn, or empty Report → `idle: hq failed`. In a Joint patrol, a confirmed Report without a **Repos** section → `idle: hq failed`.

7. **Night patrol, confirmed.** `slug` = the Report title in kebab-case, ≤ 40 chars. The **PR repos** are the Report's **Repos**, in merge order; with one repo, that repo. When CAP is set, refresh step 3’s list before branching (same error handling, no early exit). If the finding is now covered, end on `idle: hq dismissed`. If open count + number of PR repos exceeds CAP, save the whole Report per **Deferred findings** and end on `idle: pr cap reached (<count> open)`. Never split a pair to fit. Work through them in order, one cook each:
   - Run `git -C "$WT" switch -c "patrol/<slug>"` in that repo's worktree.
   - Write the handoff to `~/.local/state/cook/patrol-<repo>-<slug>.md` (`<repo>` = basename of `ROOT`): HQ's final Report, its notes under `### Seen, not acted on`, this `## Scope` paragraph verbatim, and a closing `## Suggested skills` section.

     > Night patrol: restore the intended behaviour across the verified paths and pin the final outcome with a regression test (or correct the cited docs for a docs-only defect). Exclude every deferred item. If the fix turns out to require a change to money calculations, settlement, permissions policy, migrations or backfills, stop and report the decision needed before publishing. Every architecture or product/UX change any stage notices goes under `### Seen, not acted on`, never into the plan.

     With two or more PR repos, add a `## Paired change` section before `## Suggested skills`: this repo's part of the fix (from **Repos**), the full merge order, and every earlier repo's `patrol/<slug>` branch and PR URL. Then: "This PR merges after those. Build against their unmerged `patrol/<slug>` branches the way this repo's docs say to build against an unmerged change in another repo."
   - Run the pipeline (see **Runtime**) with `HANDOFF=<path> WORKSPACE=$WT GATE=assume`, plus `DRAFT=yes` when `DRAFT` is `yes`, plus the Patrol **Models** table and pass-through overrides.
   - Done with that repo when the pipeline reported a PR URL. A stage failure stops the loop: the `workspace dirty` stage failure is `workspace dirty`, any other is `<stage> failed`. A failure in the first PR repo → `idle: <that failure>`. A later one leaves the earlier PRs open: append to each earlier PR's description "Paired follow-up in `<name>` failed at `<failure>`; that part needs a manual change."

   With two or more PRs open, append a `Paired PRs` section to every one of them: the merge order, each PR as a link, and "merge in this order". To append, read the live description and write it back with the section added: GitHub, `gh pr view <url> -R "$GH_REPO" --json body` then `gh pr edit <url> -R "$GH_REPO" --body-file <file>`; Bitbucket, from `ROOT`, `bitbucket-api GET /repositories/$BB_REPO/pullrequests/<id>?fields=description` then `bitbucket-api PUT /repositories/$BB_REPO/pullrequests/<id> @<file>` with `{"description": …}`.

   Done when every PR repo has its PR and each multi-PR description carries `Paired PRs`, or the loop stopped and the earlier PRs carry the failure note.

8. **Inspection, confirmed.** Write HQ's final Report to `~/.local/state/cook/patrol-report-<repo>-<slug>.md` (a Joint patrol joins the repo names with `+`). Its paths are repo-relative and its **HEAD** is each repo's `SHA`, because Cleanup deletes the worktrees. Give a short chat summary with the absolute path, then suggest `/grill-with-docs <path>`, followed by `/cook HANDOFF=<path>`. Done when the run ends in chat with the Report path and summary.

9. **Cleanup** runs always, for every repo whose `WT` is set: after success, idle, or failure.

   ```bash
   git -C "$ROOT" worktree remove --force "$WT" || { rm -rf "$WT"; git -C "$ROOT" worktree prune; }
   git -C "$ROOT" branch -D "patrol/<slug>"   # only if step 7 created it; after the worktree, or git refuses
   ```

   The remote branch stays when a PR exists. Done when every `$WT` is gone from disk and from `git worktree list`, no local `patrol/<slug>` remains, and each `ROOT`'s HEAD and `git status --porcelain` match its step-1 snapshot. Report a mismatch on the line above the closing line.

**Closing line.** A Night patrol's last output line is exactly `pr: <url>` (one URL per PR, space-separated, in merge order), `pr: <url> … (<name> failed: <failure>)` when a later PR repo failed, or `idle: <reason>`. An Inspection reports in chat; an idle Inspection also ends on `idle: <reason>`. Idle reasons: `quota unavailable (<provider>)`, `defer failed`, `deferred`, `pr cap reached (<count> open)`, `needs t3`, `bad invoke: <key>`, `gh missing`, `bitbucket unavailable`, `<platform> failed`, `fetch failed`, `area not found`, `nothing met the bar`, `guard failed`, `hq dismissed`, `hq failed`, `<role> wrote files`, `workspace dirty`, `<stage> failed`.

## Deferred findings

Only the parent writes these, outside all repos. Security and control-coverage entries are private. Save them under `review/` with a neutral filename and owner-only permissions (`umask 077`, files 0600). Omit sensitive data. Strip these entries entirely before any Cook handoff, PR, publication or maintenance sweep. In chat report only a private review is needed and the note path. If saving fails give only a generic error. These exceptions override the general instructions below. For each **Review** or **Batch** entry (include SHA, scenario, rule, paths, impact, proposed verification and reason even alongside a confirmation) under **Seen, not acted on** (or a cap-blocked Report), save a Markdown note in `~/.local/state/cook/patrol/<repo names joined with +>/<ISO year-week>/<review|batch>/`. Use a stable kebab-case filename from the affected boundary and broken rule. Reuse the note for the same cause, preserving distinct examples and existing reviewer notes. Include SHA, scenario, rule, paths, impact, proposed verification and reason for deferral. If saving fails, surface the unsaved entries in chat and stop before cooking with `idle: defer failed`. Print saved paths above the closing line. Never launch a follow-up automatically.

For a caller-requested weekly sweep, recheck notes against current code and open PRs. Group still-valid Batch items by owner and area for a maintenance PR. Bring Review items to a human with the decision needed. For deeper cross-module investigation use `/patrol inspect` with the relevant areas or seams. No scheduled job, approval or PR is implied by a note.

## Control coverage

Prioritize defensive assurance within the assigned area and Lead budget. Start with documented security requirements and their existing regression tests. For a seam, compare the same documented guarantee on both sides. Prefer evidence of recently changed or removed coverage for access decisions, tenant isolation, sensitive-data redaction or dependency policy. Cite the requirement and existing test evidence, identify the missing assertion and recommend the expected safe outcome. Missing coverage alone does not establish a vulnerability. If there is no relevant evidence, return idle. No probing, exploit development, secret collection or live requests.

## Guard job

Roam `$WT` from the start file to its callers, the owning module, and the related ADRs and `CONTEXT.md`, staying inside the area. In a Joint patrol the area is every repo's area: follow a Lead across the contract into another repo whenever the flow goes there. A **Seam Guard** starts on that contract and checks both sides of it first: what one repo serves against what the other expects. Follow up to **`LEADS` Leads**. A Lead that matches an open patrol PR is **covered**: drop it, and it still counts toward the limit. Unsure overlap counts as covered. Compare plausible Leads within the existing budget. Check each candidate against the **Report bar**. After a qualifying hit, check sibling paths and look for higher-impact defects while budget and plausible Leads remain. Keep up to three distinct causes, ranked by concrete harm, realistic reach and evidence. Do not fill a quota. Include smaller or high-risk findings for triage when warranted. Read and search only; write nothing.

The final message is one to three Reports in **Report shape**, separated by a standalone `---`, then exactly `GUARD: REPORT`; or a short reason, then exactly `GUARD: IDLE`.

## HQ job

For Night patrol, place every credible security or control-coverage finding in **Review**, including when a separate ordinary fix is confirmed. Never include sensitive details in the ordinary Report. Group Reports by broken rule and owning boundary, including across Guards. Rank by severity, realistic exposure and evidence. Prefer a one-line fix with meaningful impact over a larger low-impact change. Verify the strongest on `$WT` against callers, cited rules, tests, existing protections and covered work. Try backups when a candidate fails or needs deferral. Read and search only. Write nothing.

- Trace the scenario through the final observable outcome. Check sibling entry points, shared validation and both sides of a Joint contract within scope. For example, after refreshing deleted roles, verify the selected ID, preview and submit action. A request filter may cover searches but leave uploaded files and upstream records untouched.
- Choose the smallest complete fix at the owning boundary. Group proven instances of one cause, keeping unrelated issues separate. Record evidence, alternatives rejected, remaining gaps and the regression check in **HQ notes**. For Joint work name the minimum **Repos** in merge order.
- **Night patrol** may confirm only a bounded fix with concrete user, operational or data impact, or a test protecting a specific high-risk behaviour. Docs alone qualify only when following them would cause material harm or block work. Under **Seen, not acted on**, mark minor docs, cosmetic drift and low-risk coverage gaps **Batch**. Mark changes to money calculations, settlement, permissions policy, schema migrations, backfills, architecture, product decisions or fixes requiring out-of-scope work **Review**. State what a human must decide. Never cook these unattended, even as drafts. Keep other credible backups under **Seen, not acted on**.
- **Inspection** may confirm any in-scope finding meeting its bar. No automatic fix. In either mode, drop speculative, disproved or covered findings.

Return one verified Report in **Report shape** followed by `HQ: CONFIRMED`. If only deferred findings remain, return **Seen, not acted on** with evidence for each entry (SHA, scenario, rule, paths, impact, verification and reason), then `HQ: DEFERRED`. Otherwise end on `HQ: DISMISSED`.

## Report bar

Treat security evidence as private. Give only the control, requirement, test coverage and safe expected outcome. Omit secrets, abuse instructions and sensitive examples. A Report clears the bar only when every item holds:

- **Scenario**: specific. Who, which boundary, what action, what goes wrong.
- **Rule**: a rule from durable docs on this SHA (ADR, `CONTEXT.md`, docs), with a pointer, or an obvious code contract.
- **Cited path**: repo-relative files and functions of that flow, as `<name>:<path>` in a Joint patrol. For perf, the hot path and why it is expensive.
- **Impact and verification**: identify who is affected, how the scenario can occur, and what check would fail before and pass after. Distinguish inferred risk from observed incidents.
- **Defect**: the fix restores intended behaviour (Inspection may also propose design changes).

Scope by mode:

- **Both modes**: correctness, security/authz, races, measured perf, code that breaks an ADR or `CONTEXT.md` rule, contract drift between the repos of a Joint patrol, missing tests on a cited risky path (the fix adds a test that pins the correct behaviour), and stale docs where the code is right and the docs or ADR describe something else (the fix corrects the docs).
- **Inspection** also weighs architecture changes and product/UX changes.
- **Night patrol** records any architecture or product/UX change it notices under **Seen, not acted on**.
- **Generated output** is reported against its source: a defect in a synced `_shared/` copy is reported against `harness/_shared/`.

## Report shape

The title, in domain language, is the first line. Then these sections, in order: **Scenario** · **Rule** (pointer) · **Cited path** · **Why this is a defect** · **Impact and verification** · **Proposed fix** (intent only, no patch) · **Repos** (Joint patrol only: each repo the fix changes, in merge order, with its part of the fix) · **Seen, not acted on** (optional) · **HQ notes** · **HEAD** (`SHA`, one per repo in a Joint patrol).
