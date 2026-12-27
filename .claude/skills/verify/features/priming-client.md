# Priming client

Priming client verifies that `memlib` requests prompt layers (`standing`, `cued`, `recent`), validates UUIDs and hashes, and handles cached standing hashes with per-layer budgets.

## Sub-features

- `prime-default` calls `Client.prime(text)` and returns `cued` items with `id`, `ref`, `tokens`, `source`, `decision_id`, `standing.hash`, and `context_hash`.
- `prime-cached-standing` calls `Client.prime_with(PrimeRequest)` passing the previous `standing.hash` and `Budget { cued: 0 }`, confirming `standing.unchanged == true`, empty standing `text`/`items`, omitted `cued` count, and a fresh `decision_id`.

## How to get to it (user POV)

- Call `Client.prime(text)` or `Client.prime_with(PrimeRequest)` in Blood.
- Drive `example.main` via `ctl.sh drive` and `ctl.sh evidence` using `prime <text>` and `cached <text> <standing-hash>`.

## Driving it with ctl.sh

Preconditions:

- `ctl.sh launch` succeeded and `ctl.sh doctor` reports `"healthy": true` and `"auth_probe": "ok"`.
- At least one memory matching `orchard` exists in `scout`'s mind (seeded in the first step below).

- **Resolve active artifact directory.** Pin the current run's exact artifact path. Run `ART_DIR="$(.claude/skills/verify/helpers/ctl.sh artifacts-dir)"`. Exit code `0`.
- **Seed a cueable fact.** Store a fact under `scout` and capture its UUID. Run:
  ```sh
  .claude/skills/verify/helpers/ctl.sh evidence priming-client seed scout remember "The orchard gate sticks in winter."
  MID="$(python3 -B -c 'import json,sys; print(json.load(sys.stdin)["id"])' < "$ART_DIR/priming-client/seed.out")"
  ```
  Exit code `0`; `seed.out` returns the UUID stored in `MID`.
- **Prime with default budgets.** Request priming layers for `orchard` and capture `standing.hash`. Run:
  ```sh
  .claude/skills/verify/helpers/ctl.sh evidence priming-client prime-default scout prime orchard
  HASH="$(python3 -B -c 'import json,sys; print(json.load(sys.stdin)["standing"]["hash"])' < "$ART_DIR/priming-client/prime-default.out")"
  ```
  Exit code `0`; `prime-default.out` contains `"cued"` with `"orchard gate"` in `cued.text`, `cued.items` containing `MID` with `tokens > 0`, a UUIDv7 `decision_id`, and a non-empty `standing.hash` stored in `HASH`.
- **Prime with cached standing hash and zero cued budget.** Pass `HASH` back to `cached`. Run `.claude/skills/verify/helpers/ctl.sh evidence priming-client prime-cached scout cached orchard "$HASH"`. Exit code `0`; `prime-cached.out` shows `"standing": {"hash": "$HASH", "unchanged": true, "text": "", "items": []}`, `"left_out": {"cued": <N>, ...}` (`N >= 1`), `"cued": {"text": "", "items": []}`, and a new `decision_id` distinct from `prime-default.out`.

## Gotchas

- `memlib` fails locally with `Invalid` if the server returns `standing.unchanged == true` with a mismatched hash or with non-empty wire `text`/`items`.
- `prime` requires the `prime` capability advertised in `/v1/capabilities` and a server grant allowing priming (`prime_with_person` in `access.json`).
- Empty minds return empty `cued.items`. Seed a fact matching the event query before asserting `cued.items[0]`.
