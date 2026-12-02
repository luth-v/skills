#!/usr/bin/env bash
set -euo pipefail

# Defaults SoT = ../SKILL.md table (model / effort). Agent passes overrides from
# that table or user input; if omitted, run.sh parses SKILL.md.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_MD="$(cd "$SCRIPT_DIR/.." && pwd)/SKILL.md"
SHARED_DIR="$(cd "$SCRIPT_DIR/../_shared" && pwd)"
# shellcheck source=/dev/null
source "$SHARED_DIR/read-skill-defaults.sh"

DEFAULT_TIMEOUT_SEC=0 # 0 = wait indefinitely; set ANTIGRAVITY_SUBAGENT_TIMEOUT or use --timeout

MODEL="${ANTIGRAVITY_SUBAGENT_MODEL:-}"
EFFORT="${ANTIGRAVITY_SUBAGENT_EFFORT:-}"
TIMEOUT_SEC="${ANTIGRAVITY_SUBAGENT_TIMEOUT:-$DEFAULT_TIMEOUT_SEC}"
CD_DIR=""
RESUME_ID=""
READ_ONLY="${ANTIGRAVITY_SUBAGENT_READ_ONLY:-0}"
EDIT_ONLY="${ANTIGRAVITY_SUBAGENT_EDIT_ONLY:-0}"

usage() {
  cat <<'EOF'
Usage: run.sh --cd <dir> [--model <id>] [--effort <level>]
              [--resume <conversation_id>] [--timeout <seconds>] [--no-timeout]
              [--read-only | --edit-only]

Prompt on stdin only.
  --cd <dir>              Workspace directory (required)
  --model <id>            Override model (else SKILL.md / ANTIGRAVITY_SUBAGENT_MODEL)
  --effort <level>        Override effort: low|medium|high|xhigh|max
                          (else SKILL.md / ANTIGRAVITY_SUBAGENT_EFFORT)
  --resume <id>           Cold-resume that exact agy conversation (--resume <id>)
  --timeout <seconds>     Kill agy after N seconds (exit 124)
  --no-timeout            Wait until agy finishes (same as --timeout 0)
  --read-only             Read/search only inside --cd; no writes, no shell, no web,
                          no MCP servers (ANTIGRAVITY_SUBAGENT_READ_ONLY=1)
  --edit-only             Read/search and edit only inside --cd (except .git);
                          no shell, no web, no MCP (ANTIGRAVITY_SUBAGENT_EDIT_ONLY=1)

Live progress: stderr + $TMPDIR/agent-subagent/latest-antigravity.log (LOG= path printed early).
Session id: `SESSION=<conversation_id>` on stderr + log as soon as init arrives.
Stdout: final result text only.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --cd)
      CD_DIR="$2"
      shift 2
      ;;
    --model)
      MODEL="$2"
      shift 2
      ;;
    --effort)
      EFFORT="$2"
      shift 2
      ;;
    --resume)
      RESUME_ID="$2"
      shift 2
      ;;
    --timeout)
      TIMEOUT_SEC="$2"
      shift 2
      ;;
    --no-timeout)
      TIMEOUT_SEC=0
      shift
      ;;
    --read-only)
      READ_ONLY=1
      shift
      ;;
    --edit-only)
      EDIT_ONLY=1
      shift
      ;;
    -h | --help)
      usage
      exit 0
      ;;
    *)
      echo "run.sh: unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
  esac
done

if [[ -z "$CD_DIR" ]]; then
  echo "run.sh: --cd <dir> is required" >&2
  usage >&2
  exit 2
fi
if [[ ! -d "$CD_DIR" ]]; then
  echo "run.sh: --cd directory does not exist: $CD_DIR" >&2
  exit 2
fi
CD_DIR="$(cd "$CD_DIR" && pwd)"

if [[ "$READ_ONLY" != 0 && "$READ_ONLY" != 1 ]]; then
  echo "run.sh: invalid read-only value: '$READ_ONLY' (expected 0 or 1)" >&2
  exit 2
fi
if [[ "$EDIT_ONLY" != 0 && "$EDIT_ONLY" != 1 ]]; then
  echo "run.sh: invalid edit-only value: '$EDIT_ONLY' (expected 0 or 1)" >&2
  exit 2
fi
if [[ "$READ_ONLY" -eq 1 && "$EDIT_ONLY" -eq 1 ]]; then
  echo "run.sh: --read-only and --edit-only are exclusive" >&2
  exit 2
fi

if [[ -z "$MODEL" ]]; then
  MODEL="$(skill_default "$SKILL_MD" model)"
fi
if [[ -z "$EFFORT" ]]; then
  EFFORT="$(skill_default "$SKILL_MD" effort)"
fi
if [[ -z "$MODEL" || -z "$EFFORT" ]]; then
  echo "run.sh: missing model/effort — pass --model/--effort or set defaults in $SKILL_MD" >&2
  exit 2
fi

PROMPT="$(cat)"
if [[ -z "$PROMPT" ]]; then
  echo "run.sh: prompt required on stdin" >&2
  exit 2
fi

if ! command -v agy >/dev/null 2>&1; then
  echo "run.sh: agy not found on PATH" >&2
  exit 127
fi

# shellcheck source=/dev/null
source "$SHARED_DIR/setup-live-log.sh" antigravity

REAL_HOME="$HOME"
RESULT_FILE="$(mktemp)"
SETTINGS_FILE=""
INPUT_FILE="$(mktemp)"
cleanup() {
  rm -f "$RESULT_FILE" "$INPUT_FILE"
  if [[ -n "$SETTINGS_FILE" ]]; then
    rm -f "$SETTINGS_FILE"
  fi
}
trap cleanup EXIT

# Encode prompt as NDJSON user event for --input-format stream-json so large
# prompts (e.g. PR diffs) never hit Linux ARG_MAX.
printf '%s' "$PROMPT" | python3 -c '
import json, sys
content = sys.stdin.read()
with open(sys.argv[1], "w", encoding="utf-8") as fh:
    fh.write(json.dumps({"event": "user", "message": {"content": content}}) + "\n")
' "$INPUT_FILE"

AGY_ARGS=(
  --model "$MODEL"
  --effort "$EFFORT"
  --input-format stream-json
  --output-format stream-json
  -p=""
)

RUN_HOME="$REAL_HOME"

if [[ "$READ_ONLY" -eq 1 || "$EDIT_ONLY" -eq 1 ]]; then
  ISO_HOME="$REAL_HOME/.cache/antigravity-subagent-isolated"
  mkdir -p "$ISO_HOME/.gemini/config"
  printf '{"mcpServers":{}}\n' >"$ISO_HOME/.gemini/config/mcp_config.json"
  RUN_HOME="$ISO_HOME"

  SETTINGS_FILE="$(mktemp --suffix=.json)"
  MODE_FLAG="read-only"
  if [[ "$EDIT_ONLY" -eq 1 ]]; then
    MODE_FLAG="edit-only"
  fi
  python3 - "$MODE_FLAG" "$CD_DIR" "$SETTINGS_FILE" <<'PY'
import json, os, sys
mode, cd_dir, out_path = sys.argv[1], sys.argv[2], sys.argv[3]
if mode == "read-only":
    cfg = {
        "agentMode": "",
        "toolPermission": "request-review",
        "permissions": {
            "allow": [f"read_file({cd_dir})"],
            "deny": [
                "write_file(*)",
                "command(*)",
                "read_url(*)",
                "execute_url(*)",
                "mcp(*)",
            ],
        },
    }
else:
    cfg = {
        "agentMode": "accept-edits",
        "toolPermission": "request-review",
        "permissions": {
            "allow": [f"read_file({cd_dir})", f"write_file({cd_dir})"],
            "deny": [
                f"write_file({os.path.join(cd_dir, '.git')})",
                "command(*)",
                "read_url(*)",
                "execute_url(*)",
                "mcp(*)",
            ],
        },
    }
with open(out_path, "w", encoding="utf-8") as fh:
    json.dump(cfg, fh)
PY
  AGY_ARGS+=(--settings "$SETTINGS_FILE")
else
  AGY_ARGS+=(--dangerously-skip-permissions)
fi

if [[ -n "$RESUME_ID" ]]; then
  AGY_ARGS+=(--resume "$RESUME_ID")
fi

# Strip inherited T3 ACP and SSH env vars so agy uses desktop keyring auth
# cleanly even when invoked from inside a T3 Antigravity session.
UNSET_VARS=(
  -u GEMINI_HOME
  -u ANTIGRAVITY_APP_DATA_DIR
  -u AGY_ACP_FORCE_FILE_STORAGE
  -u ANTIGRAVITY_LS_ADDRESS
  -u ANTIGRAVITY_CSRF_TOKEN
  -u ANTIGRAVITY_CONVERSATION_ID
  -u ANTIGRAVITY_TRAJECTORY_ID
  -u ANTIGRAVITY_AGENT
  -u ANTIGRAVITY_AGENTAPI_EXE
  -u ANTIGRAVITY_SOURCE_METADATA
  -u ANTIGRAVITY_LS_VERSION
  -u SSH_CONNECTION
  -u SSH_CLIENT
  -u SSH_TTY
)

run_pipeline() {
  (
    cd "$CD_DIR"
    env "${UNSET_VARS[@]}" HOME="$RUN_HOME" agy "${AGY_ARGS[@]}" <"$INPUT_FILE"
  ) | python3 "$LIVE_LOG_PY" --harness antigravity --log "$LOG_FILE"
}

set +e
if [[ "$TIMEOUT_SEC" -eq 0 ]]; then
  run_pipeline >"$RESULT_FILE"
  EXIT=$?
else
  set -m
  run_pipeline >"$RESULT_FILE" &
  CHILD_PID=$!
  ELAPSED=0
  while kill -0 "$CHILD_PID" 2>/dev/null; do
    if [[ "$ELAPSED" -ge "$TIMEOUT_SEC" ]]; then
      kill -TERM -"$CHILD_PID" 2>/dev/null || kill -TERM "$CHILD_PID" 2>/dev/null || true
      wait "$CHILD_PID" 2>/dev/null || true
      echo "run.sh: timed out after ${TIMEOUT_SEC}s (LOG=$LOG_FILE)" >&2
      exit 124
    fi
    sleep 1
    ELAPSED=$((ELAPSED + 1))
  done
  wait "$CHILD_PID"
  EXIT=$?
  set +m
fi
set -e

if [[ "$EXIT" -ne 0 ]]; then
  echo "run.sh: antigravity pipeline failed (exit $EXIT). LOG=$LOG_FILE" >&2
  if [[ -s "$RESULT_FILE" ]]; then
    cat "$RESULT_FILE" >&2
  fi
  exit "$EXIT"
fi

cat "$RESULT_FILE"
if [[ -n "$(tail -c 1 "$RESULT_FILE" 2>/dev/null || true)" ]]; then
  printf '\n'
fi
