#!/usr/bin/env bash
# Run from the memlib root. All services use temporary private homes.
set -euo pipefail

if [ -d /private/tmp ]; then
  tmp_base=/private/tmp
else
  tmp_base=/tmp
fi

work=$(mktemp -d "$tmp_base/memlib-verify.XXXXXX")
trap 'rm -rf "$work"' EXIT

blood check
blood test --engine native
blood build example.main -o "$work/client"
python3 -B example/negotiation_test.py "$work/client"

fetch() {
  git init -q --bare "$work/$1.git"
  git --git-dir="$work/$1.git" fetch --quiet --depth 1 "https://github.com/odonckers/$1.git" "$2"
  test "$(git --git-dir="$work/$1.git" rev-parse FETCH_HEAD)" = "$2"
}

BOTD_REV="f0bc20bdfbe795d1fd988acab8b53ae98baa9f4c"
MEMD_REV="${MEMD_REV:-dda2427616c0c77a4c84e109dec90e7e1865215a}"

fetch botd "$BOTD_REV"
git --git-dir="$work/botd.git" show FETCH_HEAD:docs/specs/fixtures/memory/v1/exchanges.json > "$work/exchanges.json"

run_replay() {
  local replay_script="$1"
  local server_bin="$2"
  if grep -q -- "--preview" "$replay_script"; then
    TMPDIR="$tmp_base" python3 -B "$replay_script" "$work/exchanges.json" "$server_bin" --preview --client "$work/client"
  else
    TMPDIR="$tmp_base" python3 -B "$replay_script" "$work/exchanges.json" "$server_bin" --client "$work/client"
  fi
}

if [ -n "${MEMD_BIN:-}" ]; then
  echo "Testing against MEMD_BIN=$MEMD_BIN"
  python3 -B example/socket_test.py "$work/client" "$MEMD_BIN"
  if [ -f ../memd/tests/replay.py ]; then
    run_replay ../memd/tests/replay.py "$MEMD_BIN"
  else
    fetch memd "$MEMD_REV"
    if git --git-dir="$work/memd.git" cat-file -e FETCH_HEAD:tests/replay.py 2>/dev/null; then
      git --git-dir="$work/memd.git" show FETCH_HEAD:tests/replay.py > "$work/replay.py"
    else
      git --git-dir="$work/memd.git" show FETCH_HEAD:blood/replay.py > "$work/replay.py"
    fi
    run_replay "$work/replay.py" "$MEMD_BIN"
  fi
elif [ -f ../memd/workspace.blood ]; then
  echo "Building local sibling ../memd with Blood"
  (cd ../memd && blood build memd.main -o "$work/memd")
  python3 -B example/socket_test.py "$work/client" "$work/memd"
  run_replay ../memd/tests/replay.py "$work/memd"
else
  echo "Building pinned memd $MEMD_REV with Blood"
  fetch memd "$MEMD_REV"
  mkdir "$work/memd-src"
  git --git-dir="$work/memd.git" archive "$MEMD_REV" | tar -x -C "$work/memd-src"
  if [ -f "$work/memd-src/workspace.blood" ]; then
    (cd "$work/memd-src" && blood build memd.main -o "$work/memd")
    replay_script="$work/memd-src/tests/replay.py"
  else
    (cd "$work/memd-src/blood" && blood build -o "$work/memd")
    replay_script="$work/memd-src/blood/replay.py"
  fi
  python3 -B example/socket_test.py "$work/client" "$work/memd"
  run_replay "$replay_script" "$work/memd"
fi
