#!/usr/bin/env bash
# Run from the memlib root. All services use temporary private homes.
set -euo pipefail
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
blood check
blood test --engine vm
blood build example.main -o "$work/client"
python3 example/negotiation_test.py "$work/client"
fetch() {
  git init -q --bare "$work/$1.git"
  git --git-dir="$work/$1.git" fetch --quiet --depth 1 "https://github.com/odonckers/$1.git" "$2"
  test "$(git --git-dir="$work/$1.git" rev-parse FETCH_HEAD)" = "$2"
}
fetch botd f0bc20bdfbe795d1fd988acab8b53ae98baa9f4c
git --git-dir="$work/botd.git" show FETCH_HEAD:docs/specs/fixtures/memory/v1/exchanges.json > "$work/exchanges.json"
for rev in \
  5cc8a6a5e36c5c61c9f4ef09e01b665bea3cdd54 \
  e02705f9d5b540d08211c2c514a10c96b16127e8 \
  75c4183f42349a3e309db34a480642e9441071a7; do
  echo "Testing memd $rev"
  fetch memd "$rev"
  mkdir "$work/$rev"
  git --git-dir="$work/memd.git" archive "$rev" blood | tar -x -C "$work/$rev"
  (cd "$work/$rev/blood" && blood build -o "$work/memd")
  python3 example/socket_test.py "$work/client" "$work/memd"
  python3 "$work/$rev/blood/replay.py" "$work/exchanges.json" "$work/memd" --preview --client "$work/client"
done
