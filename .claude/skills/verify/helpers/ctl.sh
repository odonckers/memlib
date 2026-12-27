#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd "$SCRIPT_DIR/../../../.." && pwd -P)"
ARTIFACTS_ROOT="$REPO_ROOT/.verify-artifacts"

if [ -d /private/tmp ]; then
  TMP_BASE=/private/tmp
else
  TMP_BASE=/tmp
fi

_LAUNCH_SCRATCH=""
_LAUNCH_PID=""
_LAUNCH_MEMD_BIN=""
_LAUNCH_DONE=0

die() {
  echo "ctl.sh: $*" >&2
  exit 1
}

atomic_write() {
  local dest="$1"
  local content="$2"
  local tmp="${dest}.tmp.$$"
  printf '%s' "$content" > "$tmp"
  mv "$tmp" "$dest"
}

validate_run_id() {
  local id="$1"
  [[ "$id" =~ ^[A-Za-z0-9._-]+$ ]] || die "invalid VERIFY_RUN_ID (allowed: A-Za-z0-9._-): $id"
  [[ "$id" != "." && "$id" != ".." ]] || die "invalid VERIFY_RUN_ID: $id"
}

validate_scratch_dir() {
  local dir="$1"
  python3 -B - "$dir" <<'PY'
import os, re, stat, sys

path = sys.argv[1]
if not re.fullmatch(r"(/private)?/tmp/memlib-v\.[^/]+", path):
    sys.exit(1)
try:
    st = os.lstat(path)
except FileNotFoundError:
    sys.exit(2)
if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
    sys.exit(1)
if st.st_uid != os.geteuid():
    sys.exit(1)
sys.exit(0)
PY
}

safe_remove_scratch() {
  local dir="$1"
  local rc=0
  validate_scratch_dir "$dir" || rc=$?
  if [ "$rc" -eq 2 ]; then
    return 0
  elif [ "$rc" -ne 0 ]; then
    die "refusing to delete unsafe scratch directory: $dir"
  fi
  rm -rf "$dir"
}

pid_matches_memd() {
  local pid="$1"
  local memd_bin="$2"
  [ -n "$pid" ] && [[ "$pid" =~ ^[0-9]+$ ]] && [ -n "$memd_bin" ] || return 1
  kill -0 "$pid" 2>/dev/null || return 1
  local cmd_args
  cmd_args="$(ps -p "$pid" -o args= 2>/dev/null | sed 's/^[[:space:]]*//')" || return 1
  [ -n "$cmd_args" ] || return 1
  [[ "$cmd_args" == "$memd_bin" || "$cmd_args" == "$memd_bin "* ]]
}

stop_memd_pid() {
  local pid="$1"
  local memd_bin="$2"
  local wait_iters="${3:-50}"
  if ! pid_matches_memd "$pid" "$memd_bin"; then
    return 0
  fi
  kill -TERM "$pid" 2>/dev/null || true
  local i
  for i in $(seq 1 "$wait_iters"); do
    if ! pid_matches_memd "$pid" "$memd_bin"; then
      return 0
    fi
    sleep 0.1
  done
  if pid_matches_memd "$pid" "$memd_bin"; then
    kill -KILL "$pid" 2>/dev/null || true
    for i in $(seq 1 10); do
      if ! pid_matches_memd "$pid" "$memd_bin"; then
        return 0
      fi
      sleep 0.1
    done
  fi
  if pid_matches_memd "$pid" "$memd_bin"; then
    return 1
  fi
  return 0
}

launch_cleanup_on_fail() {
  local status=$?
  if [ "${_LAUNCH_DONE:-0}" -eq 1 ]; then
    return 0
  fi
  _LAUNCH_DONE=1
  if [ -n "${_LAUNCH_PID:-}" ] && [ -n "${_LAUNCH_MEMD_BIN:-}" ]; then
    stop_memd_pid "$_LAUNCH_PID" "$_LAUNCH_MEMD_BIN" 30 || true
  fi
  if [ -n "${_LAUNCH_SCRATCH:-}" ] && [ -d "$_LAUNCH_SCRATCH" ]; then
    safe_remove_scratch "$_LAUNCH_SCRATCH" || true
  fi
  return "$status"
}

resolve_ptr() {
  if [ -n "${VERIFY_RUN_ID:-}" ]; then
    validate_run_id "$VERIFY_RUN_ID"
    printf '%s' "$ARTIFACTS_ROOT/.run-${VERIFY_RUN_ID}.ptr"
  else
    printf '%s' "$ARTIFACTS_ROOT/.current"
  fi
}

load_state() {
  local ptr
  ptr="$(resolve_ptr)"
  [ -f "$ptr" ] || die "no active verification run (run 'ctl.sh launch' first)"
  local scratch
  scratch="$(cat "$ptr")"
  local rc=0
  validate_scratch_dir "$scratch" || rc=$?
  [ "$rc" -eq 0 ] || die "invalid scratch dir recorded in $ptr: $scratch"
  [ -f "$scratch/state.env" ] || die "missing state file at $scratch/state.env"
  # shellcheck disable=SC1091
  source "$scratch/state.env"
}

cmd_launch() {
  command -v blood >/dev/null 2>&1 || die "blood compiler not found on PATH"
  command -v python3 >/dev/null 2>&1 || die "python3 not found on PATH"

  local explicit_run_id=0
  local run_id=""
  if [ -n "${VERIFY_RUN_ID:-}" ]; then
    validate_run_id "$VERIFY_RUN_ID"
    explicit_run_id=1
    run_id="$VERIFY_RUN_ID"
  else
    run_id="$(date -u +%Y%m%dT%H%M%SZ)-$$"
  fi

  local existing_ptr="$ARTIFACTS_ROOT/.run-${run_id}.ptr"
  if [ -f "$existing_ptr" ]; then
    local existing_scratch
    existing_scratch="$(cat "$existing_ptr")"
    if validate_scratch_dir "$existing_scratch" && [ -f "$existing_scratch/state.env" ]; then
      local existing_pid=""
      local existing_memd_bin=""
      # shellcheck disable=SC1091
      existing_pid="$(source "$existing_scratch/state.env" && printf '%s' "${MEMD_PID:-}")"
      # shellcheck disable=SC1091
      existing_memd_bin="$(source "$existing_scratch/state.env" && printf '%s' "${MEMD_BIN:-}")"
      if pid_matches_memd "$existing_pid" "$existing_memd_bin"; then
        die "run '$run_id' is already active (PID $existing_pid); run cleanup before relaunching"
      fi
    fi
  fi

  _LAUNCH_DONE=0
  _LAUNCH_SCRATCH=""
  _LAUNCH_PID=""
  _LAUNCH_MEMD_BIN=""
  trap 'launch_cleanup_on_fail' EXIT
  trap 'launch_cleanup_on_fail; exit 130' INT
  trap 'launch_cleanup_on_fail; exit 143' TERM

  local scratch_raw
  scratch_raw="$(mktemp -d "$TMP_BASE/memlib-v.XXXXXX")"
  local scratch
  scratch="$(cd "$scratch_raw" && pwd -P)"
  chmod 0700 "$scratch"
  _LAUNCH_SCRATCH="$scratch"

  local client_bin="$scratch/client"
  (cd "$REPO_ROOT" && blood build example.main -o "$client_bin" >/dev/null)

  local memd_bin=""
  if [ -n "${MEMD_BIN:-}" ]; then
    [ -x "$MEMD_BIN" ] || die "MEMD_BIN is not executable: $MEMD_BIN"
    memd_bin="$(cd "$(dirname "$MEMD_BIN")" && pwd -P)/$(basename "$MEMD_BIN")"
  elif [ -f "$REPO_ROOT/../memd/workspace.blood" ]; then
    memd_bin="$scratch/memd"
    (cd "$REPO_ROOT/../memd" && blood build memd.main -o "$memd_bin" >/dev/null)
  else
    die "set MEMD_BIN to a compiled Blood memd binary or provide sibling ../memd/workspace.blood"
  fi
  _LAUNCH_MEMD_BIN="$memd_bin"

  local sock="$scratch/botd-mem/memory.sock"
  local policy_file="$scratch/access.json"
  local creds_file="$scratch/credentials.json"

  python3 -B - "$sock" "$policy_file" "$creds_file" <<'PY'
import hashlib, json, os, secrets, sys, time

sock, policy_file, creds_file = sys.argv[1:4]
full_calls = [
    "remember", "read", "edit", "list", "forget",
    "pin", "export", "import", "prime_with_person",
]
agents = {
    "scout": full_calls,
    "chief": full_calls,
    "readonly": ["read", "list"],
}
expires = int(time.time() * 1000) + 600_000
grants = []
tokens = []
for name, calls in agents.items():
    tok = secrets.token_hex(32)
    grants.append({
        "agent": name,
        "token_sha256": hashlib.sha256(tok.encode()).hexdigest(),
        "calls": calls,
        "expires": expires,
    })
    tokens.append({"agent": name, "token": tok})

def write_private(path, obj):
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(obj, fh)
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)

write_private(policy_file, {"version": 1, "grants": grants})
write_private(creds_file, {"version": 1, "socket": sock, "tokens": tokens})
PY

  local log_file="$scratch/memd.log"
  (
    umask 077
    exec env -i \
      HOME="$scratch" \
      XDG_RUNTIME_DIR="$scratch" \
      MEMD_TEST_HOME="$scratch" \
      BOTD_MEM_ACCESS_FILE="$policy_file" \
      PATH="$PATH" \
      "$memd_bin" serve >"$log_file" 2>&1
  ) &
  local pid=$!
  _LAUNCH_PID="$pid"

  local ready=0
  local i
  for i in $(seq 1 250); do
    if ! kill -0 "$pid" 2>/dev/null; then
      cat "$log_file" >&2 || true
      die "memd exited prematurely during launch"
    fi
    if [ -S "$sock" ]; then
      if caps_out=$(env -i BOTD_MEM_SOCKET_CREDENTIALS="$creds_file" "$client_bin" "$sock" scout capabilities 2>/dev/null); then
        if python3 -B - "$caps_out" <<'PY'
import json, sys
c = json.loads(sys.argv[1])
assert c["protocol"] == "0.1" and c["priming"] == "0.6-draft"
PY
        then
          ready=1
          break
        fi
      fi
    fi
    sleep 0.02
  done

  if [ "$ready" -ne 1 ]; then
    cat "$log_file" >&2 || true
    die "timed out waiting for memd socket readiness at $sock"
  fi

  local artifacts_dir="$ARTIFACTS_ROOT/$run_id"
  mkdir -p "$artifacts_dir"

  local state_body
  state_body=$(cat <<EOF
RUN_ID=$(printf '%q' "$run_id")
MEMD_PID=$(printf '%q' "$pid")
SCRATCH_DIR=$(printf '%q' "$scratch")
SOCKET_PATH=$(printf '%q' "$sock")
CLIENT_BIN=$(printf '%q' "$client_bin")
MEMD_BIN=$(printf '%q' "$memd_bin")
CREDS_FILE=$(printf '%q' "$creds_file")
POLICY_FILE=$(printf '%q' "$policy_file")
ARTIFACTS_DIR=$(printf '%q' "$artifacts_dir")
LOG_FILE=$(printf '%q' "$log_file")
EOF
)
  atomic_write "$scratch/state.env" "$state_body"
  atomic_write "$ARTIFACTS_ROOT/.run-${run_id}.ptr" "$scratch"
  if [ "$explicit_run_id" -eq 0 ]; then
    atomic_write "$ARTIFACTS_ROOT/.current" "$scratch"
  fi

  _LAUNCH_DONE=1
  trap - EXIT INT TERM

  python3 -B - "$run_id" "$pid" "$sock" "$scratch" "$artifacts_dir" "$client_bin" "$memd_bin" <<'PY'
import json, sys
run_id, pid, sock, scratch, artifacts, client_bin, memd_bin = sys.argv[1:8]
print(json.dumps({
    "status": "launched",
    "run_id": run_id,
    "pid": int(pid),
    "socket": sock,
    "scratch_dir": scratch,
    "artifacts_dir": artifacts,
    "client_bin": client_bin,
    "memd_bin": memd_bin,
    "agents": ["scout", "chief", "readonly"],
}, indent=2))
PY
}

cmd_artifacts_dir() {
  load_state
  printf '%s\n' "$ARTIFACTS_DIR"
}

cmd_doctor() {
  load_state

  [ -d "$SCRATCH_DIR" ] || die "scratch dir missing: $SCRATCH_DIR"
  pid_matches_memd "$MEMD_PID" "$MEMD_BIN" || die "recorded memd PID $MEMD_PID is not running"
  [ -x "$CLIENT_BIN" ] || die "client binary missing or not executable: $CLIENT_BIN"
  [ -S "$SOCKET_PATH" ] || die "socket missing: $SOCKET_PATH"

  local mode
  mode="$(python3 -B - "$SOCKET_PATH" <<'PY'
import os, stat, sys
st = os.lstat(sys.argv[1])
if st.st_uid != os.geteuid():
    sys.stderr.write("socket uid mismatch\n")
    sys.exit(1)
print(oct(stat.S_IMODE(st.st_mode)))
PY
)"
  [ "$mode" = "0o600" ] || die "unexpected socket permissions: $mode (expected 0o600)"

  local anon_caps
  anon_caps="$(env -i "$CLIENT_BIN" "$SOCKET_PATH" scout capabilities)"

  local auth_probe
  auth_probe="$(env -i BOTD_MEM_SOCKET_CREDENTIALS="$CREDS_FILE" "$CLIENT_BIN" "$SOCKET_PATH" scout recall "doctor-probe")"

  python3 -B - "$RUN_ID" "$MEMD_PID" "$SOCKET_PATH" "$mode" "$ARTIFACTS_DIR" "$anon_caps" "$auth_probe" <<'PY'
import json, sys
run_id, pid, sock, mode, artifacts, raw_caps, raw_probe = sys.argv[1:8]
caps = json.loads(raw_caps)
assert caps["protocol"] == "0.1", caps
assert caps["priming"] == "0.6-draft", caps
probe = json.loads(raw_probe)
assert isinstance(probe.get("memories"), list), probe
print(json.dumps({
    "healthy": True,
    "run_id": run_id,
    "pid": int(pid),
    "socket": sock,
    "socket_mode": mode,
    "artifacts_dir": artifacts,
    "auth_probe": "ok",
    "capabilities": caps,
}, indent=2))
PY
}

run_client_invocation() {
  local auth_mode="$1"
  shift
  local agent="$1"
  shift

  case "$auth_mode" in
    creds)
      env -i BOTD_MEM_SOCKET_CREDENTIALS="$CREDS_FILE" "$CLIENT_BIN" "$SOCKET_PATH" "$agent" "$@"
      ;;
    none)
      env -i "$CLIENT_BIN" "$SOCKET_PATH" "$agent" "$@"
      ;;
    bad-creds)
      local bad_file="$SCRATCH_DIR/bad-creds.json"
      cp "$CREDS_FILE" "$bad_file"
      chmod 0644 "$bad_file"
      env -i BOTD_MEM_SOCKET_CREDENTIALS="$bad_file" "$CLIENT_BIN" "$SOCKET_PATH" "$agent" "$@"
      ;;
    both-auth)
      env -i BOTD_MEM_SOCKET_CREDENTIALS="$CREDS_FILE" MEMLIB_TEST_TOKEN="0000000000000000000000000000000000000000000000000000000000000000" \
        "$CLIENT_BIN" "$SOCKET_PATH" "$agent" "$@"
      ;;
    token)
      local tok
      tok="$(python3 -B - "$CREDS_FILE" "$agent" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    creds = json.load(fh)
for entry in creds["tokens"]:
    if entry["agent"] == sys.argv[2]:
        print(entry["token"], end="")
        sys.exit(0)
sys.exit(1)
PY
)" || die "no token found for agent '$agent' in credentials file"
      env -i MEMLIB_TEST_TOKEN="$tok" "$CLIENT_BIN" "$SOCKET_PATH" "$agent" "$@"
      ;;
    token:*)
      local tok="${auth_mode#token:}"
      env -i MEMLIB_TEST_TOKEN="$tok" "$CLIENT_BIN" "$SOCKET_PATH" "$agent" "$@"
      ;;
    *)
      die "unknown --auth mode: $auth_mode"
      ;;
  esac
}

redact_auth_mode() {
  case "$1" in
    creds) printf 'credentials' ;;
    none) printf 'none' ;;
    token|token:*) printf 'token' ;;
    bad-creds) printf 'bad-creds' ;;
    both-auth) printf 'both-auth' ;;
    *) die "unknown --auth mode: $1" ;;
  esac
}

cmd_drive() {
  load_state
  local auth_mode="creds"
  if [ "${1:-}" = "--auth" ]; then
    [ $# -ge 2 ] || die "--auth requires a value"
    auth_mode="$2"
    shift 2
  fi
  [ $# -ge 2 ] || die "usage: ctl.sh drive [--auth creds|none|bad-creds|both-auth|token|token:<hex>] <agent> <subcommand> [args...]"
  run_client_invocation "$auth_mode" "$@"
}

cmd_evidence() {
  load_state
  [ $# -ge 4 ] || die "usage: ctl.sh evidence <feature-id> <label> [--auth <mode>] [--expect-exit <N>] <agent> <subcommand> [args...]"
  local feature_id="$1"
  local label="$2"
  shift 2

  local auth_mode="creds"
  local expect_exit=""
  while [ $# -gt 0 ]; do
    case "$1" in
      --auth)
        auth_mode="$2"
        shift 2
        ;;
      --expect-exit)
        expect_exit="$2"
        shift 2
        ;;
      *)
        break
        ;;
    esac
  done
  [ $# -ge 2 ] || die "missing <agent> <subcommand>"

  local recorded_auth_mode
  recorded_auth_mode="$(redact_auth_mode "$auth_mode")"

  local dest_dir="$ARTIFACTS_DIR/$feature_id"
  mkdir -p "$dest_dir"
  local out_file="$dest_dir/${label}.out"
  local err_file="$dest_dir/${label}.err"
  local meta_file="$dest_dir/${label}.json"

  local rc=0
  set +e
  run_client_invocation "$auth_mode" "$@" >"$out_file" 2>"$err_file"
  rc=$?
  set -e

  python3 -B - "$meta_file" "$RUN_ID" "$feature_id" "$label" "$recorded_auth_mode" "$rc" "$out_file" "$err_file" "$@" <<'PY'
import datetime, json, sys
meta_file, run_id, feature_id, label, auth_mode, rc, out_file, err_file = sys.argv[1:9]
argv = sys.argv[9:]
with open(out_file, "r", encoding="utf-8", errors="replace") as f:
    stdout = f.read()
with open(err_file, "r", encoding="utf-8", errors="replace") as f:
    stderr = f.read()
record = {
    "timestamp_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
    "run_id": run_id,
    "feature_id": feature_id,
    "label": label,
    "auth": auth_mode,
    "agent": argv[0],
    "subcommand": argv[1],
    "args": argv[2:],
    "exit_code": int(rc),
    "stdout": stdout,
    "stderr": stderr,
}
with open(meta_file, "w", encoding="utf-8") as f:
    json.dump(record, f, indent=2)
print(json.dumps({"evidence": meta_file, "exit_code": int(rc)}, indent=2))
PY

  if [ -n "$expect_exit" ]; then
    if [ "$rc" -ne "$expect_exit" ]; then
      echo "expected exit $expect_exit, got $rc (see $meta_file)" >&2
      return 1
    fi
    return 0
  fi
  return "$rc"
}

cmd_cleanup() {
  local ptr
  ptr="$(resolve_ptr)"
  if [ ! -f "$ptr" ]; then
    echo '{"status": "clean", "note": "no active run"}'
    return 0
  fi

  local scratch
  scratch="$(cat "$ptr")"
  local rc=0
  validate_scratch_dir "$scratch" || rc=$?
  if [ "$rc" -eq 2 ]; then
    rm -f "$ptr"
    if [ -f "$ARTIFACTS_ROOT/.current" ] && [ "$(cat "$ARTIFACTS_ROOT/.current")" = "$scratch" ]; then
      rm -f "$ARTIFACTS_ROOT/.current"
    fi
    echo '{"status": "clean", "note": "stale pointer removed; scratch already absent"}'
    return 0
  elif [ "$rc" -ne 0 ]; then
    die "refusing cleanup for unsafe scratch path in $ptr: $scratch"
  fi

  [ -f "$scratch/state.env" ] || die "missing state.env at $scratch/state.env; refusing to delete scratch dir"

  # shellcheck disable=SC1091
  source "$scratch/state.env"

  [ -n "${SCRATCH_DIR:-}" ] && [ "$SCRATCH_DIR" = "$scratch" ] || die "state.env SCRATCH_DIR mismatch; refusing cleanup"
  [ -n "${RUN_ID:-}" ] || die "state.env missing RUN_ID; refusing cleanup"
  [ -n "${MEMD_BIN:-}" ] || die "state.env missing MEMD_BIN; refusing cleanup"

  local pid_alive_after=false
  if [ -n "${MEMD_PID:-}" ]; then
    if ! stop_memd_pid "$MEMD_PID" "$MEMD_BIN" 50; then
      pid_alive_after=true
    fi
  fi

  if [ -f "${LOG_FILE:-}" ] && [ -d "${ARTIFACTS_DIR:-}" ]; then
    cp "$LOG_FILE" "$ARTIFACTS_DIR/memd.log"
  fi

  safe_remove_scratch "$SCRATCH_DIR"

  rm -f "$ARTIFACTS_ROOT/.run-${RUN_ID}.ptr"
  if [ -f "$ARTIFACTS_ROOT/.current" ] && [ "$(cat "$ARTIFACTS_ROOT/.current")" = "$SCRATCH_DIR" ]; then
    rm -f "$ARTIFACTS_ROOT/.current"
  fi

  if [ "$pid_alive_after" = "true" ]; then
    die "failed to terminate recorded memd PID $MEMD_PID"
  fi

  python3 -B - "$RUN_ID" "${MEMD_PID:-0}" "$SCRATCH_DIR" "$ARTIFACTS_DIR" <<'PY'
import json, os, sys
run_id, pid, scratch, artifacts = sys.argv[1:5]
print(json.dumps({
    "status": "cleaned",
    "run_id": run_id,
    "stopped_pid": int(pid) if pid.isdigit() else None,
    "scratch_removed": not os.path.exists(scratch),
    "artifacts_preserved": os.path.isdir(artifacts),
    "artifacts_dir": artifacts,
}, indent=2))
PY
}

case "${1:-}" in
  launch) shift; cmd_launch "$@" ;;
  artifacts-dir) shift; cmd_artifacts_dir "$@" ;;
  doctor) shift; cmd_doctor "$@" ;;
  drive) shift; cmd_drive "$@" ;;
  evidence) shift; cmd_evidence "$@" ;;
  cleanup) shift; cmd_cleanup "$@" ;;
  *)
    die "usage: ctl.sh <launch|artifacts-dir|doctor|drive|evidence|cleanup> [args...]"
    ;;
esac
