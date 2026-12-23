# Adversarial review

Hunt for real runtime bugs in the diff. Read only the code, the diff, and the
surrounding codebase (plus sibling repos when a contract crosses services).
Never read the handoff or plan: evaluate the code as an external peer with no
attachment to the author's rationale.

The diff, run in `WORKSPACE:`, is `git diff <BASE>` plus any untracked files
from `git status --porcelain --untracked-files=all`. When a `FIX_BASE:` is given
instead, review `git diff <FIX_BASE>` in the context of the full PR diff and
verify that the fix resolves its targets without introducing a new bug.

## Six falsification lenses

For every changed path, try to construct a concrete failing scenario:

1. **Failure injection.** Assume any external call, `Promise.all`, DB query, or
   multi-step write returns 403, 503, a timeout, or a partial error. Check for
   unrelated flows getting locked, fail-open permission/flag checks, or error
   recovery that overwrites unsaved user state and reports success.
2. **Concurrency and locks.** For every DB write or row lock (`FOR UPDATE` vs
   `FOR NO KEY UPDATE`), grep all callers and foreign-key tables referencing the
   same rows for lock-order or `KEY SHARE` deadlocks. For async UI flows, trace
   what happens if the user reorders, deletes, edits, or navigates mid-request.
3. **Live data compatibility.** Check new validation, filters, and parsers
   against real inputs accepted by upstream/sibling services and legacy rows
   (spaces, `&`, `+`, `()`, non-ASCII, ID `0`, legacy JSON shapes, ignored
   parameters when another parameter takes precedence).
4. **Cross-boundary encoding and contracts.** Trace how downstream parsers
   (PHP/Yii `urldecode`, Postgres, Kong, query/path/Content-Type handlers)
   interpret every escaped, forwarded, or checked value.
5. **Scale and edge states.** Probe 0 items, 60+ items (unbounded banners/lists),
   integer overflow on pagination/offsets, repeated/idempotent actions, silent
   resets without user notice, and visible UI copy/casing bugs.
6. **Untouched callers and flag-off paths.** Whenever shared hooks, contexts,
   components, middleware, or endpoints change for a new feature or flag, trace
   what happens for callers that did *not* opt in: flag off, missing optional
   fields in real payloads, or sibling orgs/tenants/processors hitting the
   shared code path.

## Output

Return only findings with a concrete failing scenario: `path:line`, the trigger
(input, error code, or interleaving), and the user/data impact. Skip style nits
and speculative refactors.

Format your reply under `### Adversarial` (or `### Fix re-check` when reviewing
`FIX_BASE:`). List must-fix bugs first; if none exist, write `No blocking
runtime defects found.`

End your reply with exactly `VERDICT: CLEAN` or `VERDICT: NEEDS_FIX`.
