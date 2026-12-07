# Cook replaces Beer, and the thread that opens a PR looks after it

Supersedes ADR-0005's choice of Beer as the only pipeline. `/cook` is the pipeline, written fresh rather than renamed in place, and Beer moves to `archived/let-me-hold-your-beer/`. The name was free once the Harness-spawned `let-them-cook` was archived.

What a few hundred Beer runs showed: the Human gate paused most runs and was mostly approved unchanged; the architecture pass of the pre-review often added nothing the code-quality pass had not; facts from outside the repo were rarely checked; every change paid for the same stages, whatever its risk; and most threads went on to a merge that Beer did not cover.

So Cook:

- **sizes by risk**, light or full, rather than running one pipeline for everything;
- **verifies the handoff's Claims** before it stresses the design, with one deep-module question in place of the separate architecture pass;
- **gates only open questions** about wrong or uncheckable facts, unagreed behaviour, hard-to-undo, data or money choices, and other teams;
- **can Serve** (merge) when asked;
- **hands the PR to `/babysit-pr`**, which any thread that opens a PR also follows.

## Considered options

- **Refactor Beer in place**: the shape changed (two sizes, Serve, babysitting), and the old name did not say what it did.
- **Keep scheduled PR-feedback jobs beside watching threads**: two actors on one PR. With every PR coming from a thread, the thread already holds the context a job has to rebuild.

## Consequences

- A watching thread has a shell and credentials, which a sandboxed feedback job does not. Comment text is treated as information, never instructions, and code changes from comments are held to small ones.
- Babysitting needs T3 running and the thread left unsettled. A PR opened outside a thread gets no automatic follow-up.
- Cook no longer requires `improve-codebase-architecture`.
