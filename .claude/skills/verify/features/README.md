# memlib verification map

This directory is the maintained source for verifying the user-facing behavior of `memlib`. Read this index before driving the SDK, then follow the matching feature file as the recipe.

## Baseline preconditions

- Put Blood `0.0.22` and Python 3.11+ on `PATH`.
- Keep a sibling `../memd/workspace.blood` checkout available, or set `MEMD_BIN` to override with a prebuilt Blood `memd` binary.
- Launch an isolated run with `.claude/skills/verify/helpers/ctl.sh launch` (set `VERIFY_RUN_ID=<slug>` for concurrent runs).
- Launch creates an empty disposable home under `/private/tmp` (macOS) or `/tmp` (Linux) and seeds three agents: `scout` (full calls), `chief` (full calls, separate mind), and `readonly` (`read` and `list` only).
- Run `.claude/skills/verify/helpers/ctl.sh doctor` and confirm `"healthy": true`, `socket_mode: "0o600"`, `auth_probe: "ok"`, `protocol: "0.1"`, and `priming: "0.6-draft"`.
- Resolve the active run's exact artifact directory into the shell with `ART_DIR="$(.claude/skills/verify/helpers/ctl.sh artifacts-dir)"` so commands read `$ART_DIR` directly.
- Never drive a `memd` instance that was not started by `ctl.sh launch`.

## Driving conventions

- Start every recipe from a freshly launched baseline state unless its preconditions state otherwise.
- Run every action through `.claude/skills/verify/helpers/ctl.sh drive` or `.claude/skills/verify/helpers/ctl.sh evidence`.
- Treat quoted arguments, flags, and agent names as literal.
- Never pass bearer tokens in `example.main` positional arguments. Use `--auth creds` or `--auth token` (or `--auth token:<hex>` when supplying a custom test token; `ctl.sh evidence` always redacts tokens to `"auth_mode": "token"`).
- Always run `.claude/skills/verify/helpers/ctl.sh cleanup` after verification, even on failure. Cleanup removes the process and scratch directory while preserving `$ART_DIR`.

## Proof and skip reporting

- Capture both the user action and a confirming observation in `$ART_DIR/<feature-id>/`.
- Every artifact includes the command, agent, redacted auth mode, stdout, stderr, and exit code.
- Mutation proofs include a follow-up `read` or `recall` confirming persisted state.
- Refusal proofs assert the exact exit code (`2` for `memlib.Rejection`, `1` for `memlib.Invalid`) and confirm no token or secret appears in `stderr`.
- Report any unreachable path with the attempted command and the unmet precondition. Do not claim a skipped path passed via another entry point.

## Feature entry contract

Each feature file starts with an H1 title and one paragraph describing the user-visible behavior. It then uses four H2 sections in this exact order:

1. `Sub-features` lists short IDs with one line for each behavior.
2. `How to get to it (user POV)` lists every user entry point.
3. `Driving it with ctl.sh` starts with `Preconditions:` and uses labeled bullets pairing each action with an exact command and observable result.
4. `Gotchas` lists traps that can waste or invalidate a verification run.

Keep implementation details out of the map. Name only public SDK operations, CLI subcommands, required state, commands, and observable proof.

## Features

- [Connect and discover](./connect-and-discover.md) covers anonymous and scoped connections, capability discovery, explicit bearer tokens, and credentials-file authentication.
- [Typed memory calls](./typed-memory-calls.md) covers `remember`, `read`, `recall`, pagination, `edit`, `pin`, `unpin`, cross-agent isolation, and `forget`.
- [Phase 3 memory model](./memory-model.md) covers supersession, use feedback, triggers, dreaming, and working-self goals.
- [Priming client](./priming-client.md) covers `prime`, standing hash caching via `cached` (`prime_with`), and zero-budget omission reporting.
- [Failure modes](./failure-modes.md) covers `forbidden`, `not_found`, `bad_request`, invalid credentials files, conflicting auth configuration, and framing rejection.
