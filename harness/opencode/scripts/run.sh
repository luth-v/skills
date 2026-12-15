#!/usr/bin/env bash
set -euo pipefail

# Defaults SoT = ../SKILL.md table (model / effort). Agent passes --model/--effort
# from that table or user override; if omitted, run.sh parses SKILL.md.
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SKILL_MD="$(cd "$SCRIPT_DIR/.." && pwd)/SKILL.md"
SHARED_DIR="$(cd "$SCRIPT_DIR/../_shared" && pwd)"
# shellcheck source=/dev/null
source "$SHARED_DIR/read-skill-defaults.sh"

DEFAULT_TIMEOUT_SEC=0 # 0 = wait indefinitely; set OPENCODE_SUBAGENT_TIMEOUT or use --timeout

MODEL="${OPENCODE_SUBAGENT_MODEL:-}"
EFFORT="${OPENCODE_SUBAGENT_EFFORT:-}"
TIMEOUT_SEC="${OPENCODE_SUBAGENT_TIMEOUT:-$DEFAULT_TIMEOUT_SEC}"
WORKDIR=""
RESUME_ID=""
READ_ONLY="${OPENCODE_SUBAGENT_READ_ONLY:-0}"

usage() {
  cat <<'EOF'
Usage: run.sh [--model <provider/model>] [--effort <level>] --cd <dir>
              [--resume <session_id>] [--timeout <seconds>] [--no-timeout]
              [--read-only]

Prompt on stdin only.
  --model <provider/model> Override model (else SKILL.md / OPENCODE_SUBAGENT_MODEL).
                           Must not include #variant; pass the variant via --effort.
  --effort <level>        Override effort (else SKILL.md / OPENCODE_SUBAGENT_EFFORT);
                           maps to the #variant suffix in the model reference.
  --cd <dir>              Working root for OpenCode v2 run (process cwd); required
  --resume <session_id>   Cold-resume that exact session (`run -s <id>`, ses_… form).
                          Exact id required — never --continue.
  --timeout <seconds>     Kill OpenCode after N seconds (exit 124)
  --no-timeout            Wait until OpenCode finishes (same as --timeout 0)
  --read-only             Read/search only inside --cd; denies writes, shell, web,
                          MCP, and external directories via OPENCODE_CONFIG_CONTENT
                          (OPENCODE_SUBAGENT_READ_ONLY=1). `read` refuses .env*,
                          but grep can still print their lines.

Live progress: stderr + $TMPDIR/agent-subagent/latest-opencode.log (LOG= path printed early).
Session id: `SESSION=<sessionID>` on stderr + log from the first event.
Stdout: final result text only.
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --model)
      MODEL="$2"
      shift 2
      ;;
    --effort)
      EFFORT="$2"
      shift 2
      ;;
    --cd)
      WORKDIR="$2"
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

if [[ "$READ_ONLY" != 0 && "$READ_ONLY" != 1 ]]; then
  echo "run.sh: invalid read-only value: '$READ_ONLY' (expected 0 or 1)" >&2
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
if [[ "$MODEL" == *'#'* ]]; then
  echo "run.sh: --model must not include #variant — pass the variant via --effort" >&2
  exit 2
fi
if [[ -z "$WORKDIR" ]]; then
  echo "run.sh: --cd <dir> is required" >&2
  exit 2
fi
if [[ ! -d "$WORKDIR" ]]; then
  echo "run.sh: --cd directory does not exist: $WORKDIR" >&2
  exit 2
fi
OPENCODE_BIN=""
if command -v opencode2 >/dev/null 2>&1; then
  OPENCODE_BIN="opencode2"
elif command -v opencode >/dev/null 2>&1 && [[ "$(opencode --version 2>/dev/null || true)" == *"v2."* ]]; then
  OPENCODE_BIN="opencode"
else
  echo "run.sh: OpenCode v2 CLI (opencode2 or opencode v2.x) not found on PATH; v1 opencode is not a fallback" >&2
  exit 127
fi

PROMPT="$(cat)"
if [[ -z "$PROMPT" ]]; then
  echo "run.sh: prompt required on stdin" >&2
  exit 2
fi

# shellcheck source=/dev/null
source "$SHARED_DIR/setup-live-log.sh" opencode

RESULT_FILE="$(mktemp)"
trap 'rm -f "$RESULT_FILE"' EXIT

OPENCODE_ARGS=(run -m "${MODEL}#${EFFORT}" --auto --format json --standalone)

if [[ -n "$RESUME_ID" ]]; then
  OPENCODE_ARGS+=(-s "$RESUME_ID")
fi

# In --read-only mode, deny everything by default (writes, shell, web, subagent,
# external_directory, MCP) and allow only read (except .env*), grep, and glob.
# grep is not filtered by path, so it can still print lines from .env*.
ENV_ARGS=()
if [[ "$READ_ONLY" -eq 1 ]]; then
  RO_CONFIG='{"permission":{"*":"deny","read":{"*":"allow","*.env":"deny","*.env.*":"deny","*.env.example":"allow"},"grep":"allow","glob":"allow"}}'
  ENV_ARGS=(OPENCODE_CONFIG_CONTENT="$RO_CONFIG")
fi

run_pipeline() {
  (
    cd "$WORKDIR" &&
      printf '%s' "$PROMPT" | env "${ENV_ARGS[@]}" "$OPENCODE_BIN" "${OPENCODE_ARGS[@]}" | python3 "$LIVE_LOG_PY" --harness opencode --log "$LOG_FILE"
  )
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
  echo "run.sh: opencode2 pipeline failed (exit $EXIT). LOG=$LOG_FILE" >&2
  if [[ -s "$RESULT_FILE" ]]; then
    cat "$RESULT_FILE" >&2
  fi
  exit "$EXIT"
fi

cat "$RESULT_FILE"
if [[ -n "$(tail -c 1 "$RESULT_FILE" 2>/dev/null || true)" ]]; then
  printf '\n'
fi
