# Cook review

Review the build against the handoff. Append findings to the handoff; the code
stays as it is.

The diff, run in the handoff's `WORKSPACE:`, is `git diff <BASE>` plus the
untracked files from `git status --porcelain --untracked-files=all`. No `BASE:`
line → stop and report.

## Spec and standards

Load `/code-review-matt` in pipeline mode: the fixed point is `BASE:`, the diff
is the one above, and the spec is the handoff itself (no issue-tracker lookup,
no questions to the user). Run both axes inline, one after the other, appended
as `### Standards` and `### Spec`, unmerged.

## Code quality (`SIZE: full`)

Load `/thermo-nuclear-code-quality-review` on the same diff; append `### Thermo`.

## Quick break-it check (`SIZE: light`)

On `SIZE: light` (where no separate adversarial reviewer runs), do a brief
falsification pass over the diff using the six lenses in
[`adversarial-review.md`](adversarial-review.md) and append concrete runtime
defects under `### Adversarial` (skip if none).

## Verification plan & mock hygiene

Runtime verification runs in parallel in the Linux `VERIFY` stage (`verify.md`),
so do not fail the review solely because `### Local verification` has not been
appended yet. Instead, check whether the diff touched a shared hook, middleware,
route, or contract that `## Verification plan` missed (list any missing sibling
scenario under `### Spec`), and flag mocked tests that silently stub out the
changed runtime contract instead of exercising real payload shapes.

## Verdict

`NEEDS_FIX` for a code-quality must-fix or structural blocker, a hard
documented-standard violation, a Spec finding (missing, partial, or wrong), or
a concrete runtime/UI defect (fix small visible bugs rather than documenting
them as disclaimers). Nits, baseline smells, and scope-creep notes alone are
`CLEAN`, listed as optional.

End your reply and the handoff with exactly `VERDICT: CLEAN` or
`VERDICT: NEEDS_FIX`.
