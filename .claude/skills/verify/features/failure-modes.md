# Failure modes

Failure modes verifies that `memlib` distinguishes server protocol refusals (`Rejection`, exit `2`) from local validation, credential, and framing errors (`Invalid`, exit `1`) without leaking bearer tokens.

## Sub-features

- `reject-forbidden-grant` confirms a scoped agent (`readonly`) cannot call `remember` or `forget` and receives `forbidden:` with exit code `2`.
- `reject-missing-bearer` confirms calling a scoped Unix `memd` with `--auth none` fails with `forbidden:` and exit code `2`. On TCP, `memlib` rejects protected calls without credentials before dialing (`Invalid`, exit `1`).
- `reject-bad-request` confirms empty memory content returns `bad_request:` with exit code `2`.
- `reject-bad-credentials-mode` confirms a mode-`0644` credentials file fails locally with exit code `1` before connecting.
- `reject-conflicting-auth` confirms supplying both `BOTD_MEM_SOCKET_CREDENTIALS` and `MEMLIB_TEST_TOKEN` fails locally with exit code `1`.
- `reject-header-injection` confirms CRLF characters in `exchange` paths fail locally with exit code `1` and a framing message.

## How to get to it (user POV)

- Handle `memlib.Rejection { code, message }` and `memlib.Invalid {}` in Blood callers.
- Drive failure paths through `ctl.sh evidence` with `--expect-exit 2` (protocol refusals) or `--expect-exit 1` (local validation errors).

## Driving it with ctl.sh

Preconditions:

- `ctl.sh launch` succeeded and `ctl.sh doctor` reports `"healthy": true` and `"auth_probe": "ok"`.
- `readonly` is granted only `read` and `list` in the disposable policy.

- **Resolve active artifact directory.** Pin the current run's exact artifact path. Run `ART_DIR="$(.claude/skills/verify/helpers/ctl.sh artifacts-dir)"`. Exit code `0`.
- **Forbidden write on read-only grant.** Attempt `remember` as `readonly`. Run `.claude/skills/verify/helpers/ctl.sh evidence failure-modes readonly-remember --expect-exit 2 readonly remember "denied write"`. Exit code `2`; `.out` is empty and `.err` starts with `forbidden:`.
- **Forbidden delete on read-only grant.** Seed a fact as `scout`, attempt `forget` as `readonly`, and confirm `scout` can still read the unchanged fact. Run:
  ```sh
  .claude/skills/verify/helpers/ctl.sh evidence failure-modes seed-for-delete scout remember "Protected fact."
  MID="$(python3 -B -c 'import json,sys; print(json.load(sys.stdin)["id"])' < "$ART_DIR/failure-modes/seed-for-delete.out")"
  .claude/skills/verify/helpers/ctl.sh evidence failure-modes readonly-forget --expect-exit 2 readonly forget "$MID"
  .claude/skills/verify/helpers/ctl.sh evidence failure-modes confirm-still-present scout read "$MID"
  ```
  `readonly-forget` exits `2` with empty `.out` and `forbidden:` in `.err`; `confirm-still-present` exits `0` with `"content": "Protected fact."`.
- **Missing bearer token.** Attempt `recall` without credentials. Run `.claude/skills/verify/helpers/ctl.sh evidence failure-modes no-bearer --expect-exit 2 --auth none scout recall orchard`. Exit code `2`; `.out` is empty and `.err` starts with `forbidden:`.
- **Empty content rejected.** Attempt `remember` with empty content as `scout`. Run `.claude/skills/verify/helpers/ctl.sh evidence failure-modes empty-content --expect-exit 2 scout remember ""`. Exit code `2`; `.out` is empty and `.err` starts with `bad_request:`.
- **Permissive credentials file rejected locally.** Attempt `recall` with a `0644` credentials file. Run `.claude/skills/verify/helpers/ctl.sh evidence failure-modes bad-creds-mode --expect-exit 1 --auth bad-creds scout recall orchard`. Exit code `1`; `.out` is empty, `.err` reports the local validation error, and `.err` contains zero hex token material.
- **Conflicting auth env rejected locally.** Supply both credentials file and test token. Run `.claude/skills/verify/helpers/ctl.sh evidence failure-modes both-auth --expect-exit 1 --auth both-auth scout capabilities`. Exit code `1`; `.out` is empty.
- **Request path framing injection rejected locally.** Pass CRLF in an `exchange` path. Run `.claude/skills/verify/helpers/ctl.sh evidence failure-modes crlf-path --expect-exit 1 scout exchange GET $'/v1/memories\r\nX: bad' ""`. Exit code `1`; `.out` is empty and `.err` mentions `framing`.

## Gotchas

- `ctl.sh evidence` returns exit code `0` when `--expect-exit` matches the observed client exit code, while recording the real client exit code in `<label>.json`.
- For malformed framing, symlinks, hardlinks, oversized credential files, and TCP refusals (missing bearer, mismatched credential endpoint, closed port, truncated frame, and slow peer), run `python3 -B example/negotiation_test.py <client-bin>`.
- Never assert that `stderr` contains a token or credential snippet. Assert the opposite: bearer tokens must never appear in error output.
