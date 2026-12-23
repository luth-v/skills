# Cook verify

Verify the built code's runtime behavior locally on Linux against the handoff's `## Verification plan` and the workspace's local verification adapter (`local-verify.md` or folder `AGENTS.md`). Run on `T1`–`T3` diffs; `T0` Static skips this stage.

## Contract

- **Read-only on repo code:** never edit tracked repository files. Failures belong to `FIX`.
- **Strict environment isolation:** talk only to isolated local infra (Docker DB/Redis/queues + local stand-ins) and, on `T3`, isolated personal vendor sandboxes (`~/.config/<tool>/secrets.env`) against designated test fixtures. Never point local code at remote `dev`, `staging`, or `prod` DBs, queues, or APIs unless the handoff records Luthfi's explicit request for this run.
- **No hacky setups:** use the workspace's clean local runner (e.g. `talenta-dev`, `make dev`/`make e2e`, or documented `local-verify.md`). When no clean isolated local runner exists or required local infra/creds are unavailable, stop trying to work around it and return `VERDICT: UNVERIFIED` with the exact blocker.
- **Port & teardown hygiene:** use isolated/offset ports (`--port-offset` on `talenta-dev`, ephemeral ports for Node/Next/Go) so you never collide with running servers. Put temporary scripts and screenshots under `/tmp/cook-verify-<slug>/`, never inside `WORKSPACE:`. Always tear down every process and container you started before exiting (even on failure) and confirm `git -C "$WORKSPACE" status --porcelain` is unchanged.

## Execution

1. Record `HEAD` (`git -C "$WORKSPACE" rev-parse --short HEAD`) and confirm the effective tier (`T1`, `T2`, or `T3`) from `git -C "$WORKSPACE" diff <BASE> --stat` plus untracked files and `## Verification plan`.
2. Boot the local stack using the workspace adapter (or repo's standard isolated dev command when no adapter exists). If boot is blocked by missing local infra/runner, skip to **Output** with `VERDICT: UNVERIFIED`.
3. Exercise **interactive runtime proof** — mocked unit tests and page-load-only smoke never satisfy `T1`–`T3`:
   - **T1 Runtime:** hit the real handler/endpoint/CLI with a real payload shape (happy + error path) plus at least one **untouched sibling caller**.
   - **T2 Interactive UI:** drive a real local browser (Playwright/Chromium) — click/type/submit changed happy + error paths plus at least one **untouched / flag-off neighbor**; confirm zero uncaught console errors and zero unexpected `4xx`/`5xx` responses.
   - **T3 Full-Stack / Sandbox:** wire local FE + local BE against isolated local infra (and isolated personal vendor sandbox when needed) + assert end-to-end state/DB/webhook outcome and untouched neighbor.
4. Tear down all started servers/containers and verify `WORKSPACE:` has no leftover temporary files.

## Output

Append `### Local verification` to the handoff (replacing any earlier unfinalized `### Local verification` block only by appending a new dated/SHA entry, keeping history clear) with:

- **Commit:** `<short HEAD SHA>`
- **Tier:** `T1` / `T2` / `T3` and why
- **Runner / Command:** exact local command, port/URL, and infra mode
- **Matrix:**

  | Flow | Type | Result | Observed evidence |
  | --- | --- | --- | --- |
  | `<scenario>` | Changed (happy/error) / Untouched neighbor | PASS / FAIL / UNVERIFIED | `<HTTP status, UI state change, DB/log check, console/network count>` |

- **Env-only / Unverified gaps:** exact list of what local cannot verify (or `none`), plus the exact blocker when `UNVERIFIED`.
- **Failure trace** (when `FAIL`): concrete command, input, error/stack, and `path:line` if obvious, ready for `FIX`.

End your reply and the handoff section with exactly one of:
- `VERDICT: PASS`
- `VERDICT: FAIL`
- `VERDICT: UNVERIFIED`
