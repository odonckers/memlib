# Typed memory calls

Typed memory calls verifies the full CRUD, search, pagination, pin, and mind-isolation lifecycle exposed by `memlib` against a live `memd` daemon.

## Sub-features

- `memory-remember-read` saves a fact, checks the server-assigned UUID, and reads back the full `Memory` record.
- `memory-recall-page` searches saved facts and steps through one-item pages using the opaque `next` cursor.
- `memory-edit` updates Markdown content while preserving `id` and `recorded_at`, then verifies search reflects the new text.
- `memory-pin-unpin` toggles pin state when `pin` is advertised and confirms the flag via a follow-up `read`.
- `memory-typed-kinds` creates an `episode` with full v1 metadata and JSON payload via `create`, filters via `list-kind`, clears `valid_to` via `clear`, and round-trips `intent`, `skill`, `trait`, `narrative`, and `belief` records.
- `memory-isolation` verifies a second agent (`chief`) cannot read or recall `scout`'s memories.
- `memory-forget` deletes a memory (HTTP `204`) and verifies a subsequent `read` returns `not_found`.

## How to get to it (user POV)

- Call `Client.remember`, `Client.read`, `Client.recall`, `Client.list`, `Client.edit`, `Client.pin`, and `Client.forget` in Blood.
- Drive the matching `example.main` subcommands through `ctl.sh drive` and `ctl.sh evidence`: `remember`, `read`, `recall`, `page`, `edit`, `pin`, `unpin`, and `forget`.

## Driving it with ctl.sh

Preconditions:

- `ctl.sh launch` succeeded and `ctl.sh doctor` reports `"healthy": true` and `"auth_probe": "ok"`.
- Agents `scout` and `chief` have full calls in the isolated policy.

- **Resolve active artifact directory.** Pin the current run's exact artifact path. Run `ART_DIR="$(.claude/skills/verify/helpers/ctl.sh artifacts-dir)"`. Exit code `0`.
- **Save first fact.** Store a fact under `scout` and capture its UUID. Run:
  ```sh
  .claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls remember-1 scout remember "The orchard gate sticks."
  MID1="$(python3 -B -c 'import json,sys; print(json.load(sys.stdin)["id"])' < "$ART_DIR/typed-memory-calls/remember-1.out")"
  ```
  Exit code `0`; `remember-1.out` contains `{"id":"..."}` and `MID1` holds the UUID.
- **Read back saved fact.** Fetch `MID1` by UUID. Run `.claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls read-1 scout read "$MID1"`. Exit code `0`; `read-1.out` has `"id": "$MID1"`, `"mind": "scout"`, `"content": "The orchard gate sticks."`, and `"pinned": false`.
- **Save second fact and paginate.** Store a second matching fact and step through two one-item pages. Run:
  ```sh
  .claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls remember-2 scout remember "The orchard fence leans."
  .claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls page-1 scout page orchard
  CURSOR="$(python3 -B -c 'import json,sys; print(json.load(sys.stdin)["next"])' < "$ART_DIR/typed-memory-calls/page-1.out")"
  .claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls page-2 scout page orchard "$CURSOR"
  ```
  `page-2.out` has `"next": null`, and the two pages return both UUIDs.
- **Edit and verify search.** Update `MID1` text and confirm `recall` finds the updated term. Run `.claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls edit-1 scout edit "$MID1" "The orchard gate is oiled."` followed by `.claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls recall-oiled scout recall oiled`. `edit-1.out` keeps `recorded_at` unchanged; `recall-oiled.out` returns `MID1`.
- **Pin and unpin.** Toggle the pin flag on `MID1`. Run `.claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls pin-1 scout pin "$MID1"`, then `.claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls unpin-1 scout unpin "$MID1"`, then `.claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls read-after-unpin scout read "$MID1"`. `pin-1.out` shows `"pinned": true`; `unpin-1.out` and `read-after-unpin.out` show `"pinned": false`.
- **Cross-agent isolation.** Query `MID1` as `chief`. Run `.claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls chief-read --expect-exit 2 chief read "$MID1"` and `.claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls chief-recall chief recall orchard`. `chief-read.err` starts with `not_found:`; `chief-recall.out` has `"memories": []`.
- **Forget and confirm deletion.** Delete `MID1` and try to read it back. Run `.claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls forget-1 scout forget "$MID1"` and `.claude/skills/verify/helpers/ctl.sh evidence typed-memory-calls read-gone --expect-exit 2 scout read "$MID1"`. `forget-1.out` is `null` (exit `0`); `read-gone.err` starts with `not_found:` (exit `2`).

## Gotchas

- `pin` and `unpin` require `"pin"` in the server's advertised `calls`. If a server omits `"pin"`, `memlib` fails with `unsupported` (`exit 2`) before sending the pin request.
- `edit` advances `updated_at` and leaves `recorded_at` fixed. Do not assert full-object equality between pre-pin and post-unpin records without accounting for `updated_at`.
- Cursors returned by `page` are server-owned opaque tokens. Always reuse the exact filter parameters alongside `cursor`.
