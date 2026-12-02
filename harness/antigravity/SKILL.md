---
name: antigravity
description: >-
  Spawn Antigravity CLI (`agy -p`) as blocking subagent. Use when the user wants
  a harness to delegate to Antigravity CLI, or says /antigravity. Chain another
  skill by putting `/skill-name` first in the stdin prompt.
argument-hint: "[model]"
---

# Antigravity

## Default Model and Effort

**SoT = this table.** Change here when models ship. Agent passes `--model` / `--effort` from this table (or user override) into `scripts/run.sh`. If flags/env omitted, `run.sh` parses this file.

| Key    | Value           |
| ------ | --------------- |
| model  | `gemini-4-neon` |
| effort | `high`          |

## Req

- `agy` on PATH
- Auth ok (signed in via interactive `agy` in desktop keyring)
- `--cd` required for every run

## Invoke deltas

Skill arg = **model override only** (optional). No task arg. Agent composes the prompt
from chat.

```bash
RUN="$HOME/.agents/skills/antigravity/scripts/run.sh"
printf '%s' "SELF-CONTAINED PROMPT HERE" | "$RUN" --cd /path/to/workspace
```

Shared flags (`--model`, `--effort`, `--resume`, `--timeout` / `--no-timeout`,
`--read-only`, `--edit-only`) work as described in the parent–harness contract. Env
equivalents: `ANTIGRAVITY_SUBAGENT_MODEL`, `ANTIGRAVITY_SUBAGENT_EFFORT`,
`ANTIGRAVITY_SUBAGENT_TIMEOUT`, `ANTIGRAVITY_SUBAGENT_READ_ONLY=1`,
`ANTIGRAVITY_SUBAGENT_EDIT_ONLY=1`.

`--cd` is required for every run and sets the `agy` working directory (and the
workspace boundary for `--read-only` / `--edit-only`).

## Agent steps

Before spawning or chaining, read `_shared/parent-harness-contract.md` beside this
`SKILL.md` (repo source: `harness/_shared/parent-harness-contract.md`). Follow it for run.sh
invocation, live-log nudge, and `/skill-name` chaining. Do not restate those rules
inline.

1. Build stdin per the contract — `/skill-name` + blank line + task when a skill is
   chained, otherwise a self-contained prompt (goal, constraints, output shape).
   Done when stdin carries every path and context the subagent needs.
2. Pipe it to `run.sh` with `--cd` set to the workspace root (or the tighter scope the
   user named) and note the `LOG=` line from stderr. Done when the run is launched and
   the log path is recorded.
3. Wait for exit. Done when stdout holds the final result text; non-zero exit means
   failure — read `LOG=` for the reason.
4. Summarize for the user. Done when the outcome is stated in prose, no raw JSON dump
   unless asked.

## Script behavior (fixed)

- model/effort from SKILL.md table (or flags / `ANTIGRAVITY_SUBAGENT_*`)
- unsets inherited T3 ACP and `SSH_*` env vars so `agy` authenticates cleanly from the
  desktop keyring even when invoked from inside a T3 Antigravity session
- prompts are delivered via `--input-format stream-json --output-format stream-json -p=""`
  (filtered via `_shared/live-log.py`), avoiding command-line length limits on large diffs
- full mode: `--dangerously-skip-permissions`
- `--read-only`: isolates `HOME` to `~/.cache/antigravity-subagent-isolated` with an empty
  `mcp_config.json` (no user MCP servers or hooks; sessions stay resumable) and passes
  `--settings` with `toolPermission: "request-review"`, `allow: ["read_file(<cd>)"]`, and
  `deny: ["write_file(*)", "command(*)", "read_url(*)", "execute_url(*)", "mcp(*)"]`
- `--edit-only`: same isolated `HOME` plus `--settings` with `agentMode: "accept-edits"`,
  `toolPermission: "request-review"`, `allow: ["read_file(<cd>)", "write_file(<cd>)"]`,
  and `deny: ["write_file(<cd>/.git)", "command(*)", "read_url(*)", "execute_url(*)", "mcp(*)"]`.
  `--read-only` with `--edit-only` exits 2.
- optional `--resume <conversation_id>` → `agy --resume <id>` (exact id; sessions persist)
- stdin required (no bare `agy -p`)
- timeout off by default (`0`); optional via `--timeout` / `ANTIGRAVITY_SUBAGENT_TIMEOUT`

## Limits

- Parent MCP servers are not shared in `--read-only` / `--edit-only`
- Long interactive work → interactive `agy`, not `-p`
