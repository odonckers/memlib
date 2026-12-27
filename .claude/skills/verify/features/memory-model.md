# Phase 3 memory model

Exercise supersession, use feedback, triggers, dreaming, and working-self goals through the compiled client against an isolated Phase 3B `memd`.

## Sub-features

- `supersession` links the previous and replacement memories and records the reason in a change note.
- `use-feedback` reports an outcome and confirms the memory's updated use count.
- `triggers` finds a skill that fires for the situation and checks mind isolation.
- `dream` reports the server's maintenance results and preserves a pinned skill.
- `working-self` reads, sets, or clears goals in the caller's mind.

## How to get to it (user POV)

- Call `Client.supersede`, `Client.supersede_with`, `Client.record_use`, `Client.triggers`, `Client.dream`, or `Client.set_working_self` in Blood.
- Drive `supersede`, `use`, `triggers`, `dream`, `working-self`, and `exchange GET /v1/working-self ""` through `ctl.sh evidence`.

## Driving it with ctl.sh

Preconditions:

- Launch with `MEMD_BIN=/path/to/phase-3b-memd .claude/skills/verify/helpers/ctl.sh launch`, then run `ctl.sh doctor` and confirm it reports a healthy setup.
- Resolve `CTL=.claude/skills/verify/helpers/ctl.sh` and `ART_DIR="$("$CTL" artifacts-dir)"`.

- **Save and supersede a skill.** Run:
  ```sh
  "$CTL" evidence memory-model original scout remember-kind skill "Use the blue kettle."
  OLD="$(python3 -B -c 'import json,sys; print(json.load(sys.stdin)["id"])' < "$ART_DIR/memory-model/original.out")"
  "$CTL" evidence memory-model replace scout supersede "$OLD" "Use the green kettle." "The blue kettle broke."
  NEW="$(python3 -B -c 'import json,sys; print(json.load(sys.stdin)["id"])' < "$ART_DIR/memory-model/replace.out")"
  NOTE="$(python3 -B -c 'import json,sys; print(json.load(sys.stdin)["change_note_id"])' < "$ART_DIR/memory-model/replace.out")"
  "$CTL" evidence memory-model original-after scout read "$OLD"
  "$CTL" evidence memory-model replacement-after scout read "$NEW"
  "$CTL" evidence memory-model change-note scout read "$NOTE"
  ```
  The original points to `NEW` with `superseded_by`, the replacement points back via `supersedes`, and the change note contains the reason. An optional final JSON string array replaces the trigger list; omit it to inherit the list.
- **Report successful use.** Run `"$CTL" evidence memory-model use scout use "$NEW" succeeded`, then `"$CTL" evidence memory-model use-after scout exchange GET "/v1/memories/$NEW?include_weights=true" ""`. Both replies report an increased `use_count`. A `chief use "$NEW" used` evidence call with `--expect-exit 2` returns `not_found`.
- **Match a skill trigger.** Run:
  ```sh
  "$CTL" evidence memory-model skill scout exchange POST /v1/memories '{"kind":"skill","content":"Warm the teapot.","trigger":["brew oolong"]}'
  SKILL="$(tail -n +2 "$ART_DIR/memory-model/skill.out" | python3 -B -c 'import json,sys; print(json.load(sys.stdin)["id"])')"
  "$CTL" evidence memory-model fire scout triggers "brew oolong"
  "$CTL" evidence memory-model fire-chief chief triggers "brew oolong"
  ```
  `scout`'s `fired` array contains `SKILL` and `chief`'s array is empty.
- **Set, read, and clear goals.** Run `"$CTL" evidence memory-model goals scout working-self '["Warm the teapot"]'`, `"$CTL" evidence memory-model read-goals scout exchange GET /v1/working-self ""`, and `"$CTL" evidence memory-model clear-goals scout working-self '[]'`. The read returns HTTP `200` with `scout`'s persisted goals, and the last reply returns an empty array.
- **Run dream maintenance.** Pin the skill with `"$CTL" evidence memory-model pin-skill scout pin "$SKILL"`, run `"$CTL" evidence memory-model dream scout dream`, then `"$CTL" evidence memory-model protected scout read "$SKILL"`. `dream.out` has ID arrays and counts; `SKILL` is not faded and the confirming read reports it active.

## Gotchas

- `example/verify.sh` always exercises the Phase 3 routes against the selected daemon.
- `working-self` expects one JSON string-array argument; quote it as a single shell argument.
- Plain `read` may omit weights and counters. Use `exchange GET` with `include_weights=true` to verify the persisted use count.
