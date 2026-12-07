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

## Verdict

`NEEDS_FIX` for a code-quality must-fix or structural blocker, a hard
documented-standard violation, or a Spec finding (missing, partial, or wrong).
Nits, baseline smells, and scope-creep notes alone are `CLEAN`, listed as
optional.

End your reply and the handoff with exactly `VERDICT: CLEAN` or
`VERDICT: NEEDS_FIX`.
