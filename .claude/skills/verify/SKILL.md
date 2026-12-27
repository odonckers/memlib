---
name: verify
description: "Verify the memlib Blood 0.0.22 connector SDK using the compiled example.main CLI against a disposable Blood memd Unix socket, mock TCP peers, or a configured remote NAS endpoint."
---

# Verify memlib

Read [features/README.md](features/README.md) before driving a feature. All commands run from the `memlib` repository root with Blood `0.0.22` and Python 3.11+ on `PATH`.

## Launch

Start a disposable `memd` instance and compile `example.main` in an isolated scratch home under `/private/tmp` (macOS) or `/tmp` (Linux). By default `ctl.sh launch` builds `../memd/workspace.blood` automatically; pass `MEMD_BIN` to reuse an existing compiled Blood `memd` binary.

```sh
./.claude/skills/verify/helpers/ctl.sh launch
```

Launch seeds three scoped agents in isolated `0600` policy and credential files (`scout` with full calls, `chief` with full calls in a separate mind, and `readonly` with only `read` and `list`). Launch succeeds only after `memd` binds `botd-mem/memory.sock` with mode `0600` and the compiled `example.main` client completes `GET /v1/capabilities` returning `protocol: "0.1"` and `priming: "0.6-draft"`. Any build error, timeout, or interrupt terminates the started daemon (with `SIGKILL` fallback after 3 seconds) and removes the scratch directory.

Set `VERIFY_RUN_ID=<slug>` before `launch` when running concurrent sessions so each run gets its own scratch home, PID record, and artifact directory without touching `.current`. Pass the same `VERIFY_RUN_ID=<slug>` to `artifacts-dir`, `doctor`, `drive`, `evidence`, and `cleanup`. `launch` refuses to overwrite a live active run with the same `VERIFY_RUN_ID`.

## Doctor

Run this read-only health check before driving any feature or whenever an unexpected failure occurs.

```sh
./.claude/skills/verify/helpers/ctl.sh doctor
```

Doctor checks five facts without mutating state: the recorded `memd` PID is alive and matches the launched `memd` binary, the compiled `client` binary is executable, `botd-mem/memory.sock` is a mode-`0600` Unix socket, an anonymous `capabilities` call returns `protocol: "0.1"` and `priming: "0.6-draft"`, and an authenticated `recall "doctor-probe"` call succeeds under the active credentials file. Never drive an instance whose doctor check fails or that was not launched by `ctl.sh`.

## Drive

Run any `example.main` subcommand against the active isolated socket through `ctl.sh drive`.

```sh
./.claude/skills/verify/helpers/ctl.sh drive [--auth creds|none|bad-creds|both-auth|token|token:<hex>] <agent> <subcommand> [args...]
```

Auth modes map to real `memlib` entry points:

- `creds` (default) sets `BOTD_MEM_SOCKET_CREDENTIALS` to the isolated v1 credentials file (`memlib.with_endpoint_credentials`).
- `none` unsets both auth env vars (`memlib.connect_endpoint` with `.None`).
- `bad-creds` points `BOTD_MEM_SOCKET_CREDENTIALS` at a mode-`0644` copy so `with_endpoint_credentials` rejects it before connecting.
- `both-auth` sets both `BOTD_MEM_SOCKET_CREDENTIALS` and `MEMLIB_TEST_TOKEN` so `example.main` fails with `Invalid`.
- `token` reads the matching agent's bearer token into `MEMLIB_TEST_TOKEN` for `memlib.connect_endpoint` without exposing hex tokens in shell arguments.
- `token:<64-hex>` sets `MEMLIB_TEST_TOKEN` directly for synthetic token tests; evidence capture redacts it to `"token"`.

Common subcommands on `example.main`: `capabilities`, `remember <text>`, `read <uuid>`, `edit <uuid> <text>`, `recall <query>`, `page <query> [cursor]`, `pin <uuid>`, `unpin <uuid>`, `forget <uuid>`, `prime <text>`, `cached <text> <standing-hash>`, `export`, `import <archive-json>`, and `exchange <method> <path> <body>`.

## Verify TCP

Run `python3 -B example/negotiation_test.py <client-bin>` for Unix and loopback TCP protocol tests. TCP coverage includes anonymous discovery, authenticated calls, rejection before dialing without a bearer or with a mismatched credential endpoint, a closed port, a truncated response, and an absolute deadline with a peer that trickles response bytes.

The `ctl.sh` commands above drive the disposable Unix daemon. For live remote NAS discovery, point the compiled client directly at the configured `Endpoint.Tcp` over a trusted private network or encrypted tunnel:

```sh
endpoint=tcp://192.0.2.10:8080  # Substitute the NAS numeric address and port.
env -u BOTD_MEM_SOCKET_CREDENTIALS -u MEMLIB_TEST_TOKEN ./client "$endpoint" scout capabilities
env -u MEMLIB_TEST_TOKEN BOTD_MEM_SOCKET_CREDENTIALS="$HOME/.config/memlib/nas.json" \
  ./client "$endpoint" scout recall orchard
```

The private v1 credentials file must use an `endpoint` field that matches the CLI argument verbatim. In Blood, use `connect_tcp_public(host, port, agent)` for discovery and `connect_tcp(host, port, agent, token)` or `with_endpoint_credentials(raw, agent, path)` for protected calls. `parse_endpoint` also accepts `/abs/path` and `unix:///abs/path` as `Endpoint.Unix`.

## Evidence

Capture proof under the active run's artifact directory (`./.claude/skills/verify/helpers/ctl.sh artifacts-dir`) using `ctl.sh evidence`. Each capture writes `<label>.json` (timestamp, run ID, feature ID, redacted auth mode, agent, subcommand, args, exit code, stdout, stderr), `<label>.out`, and `<label>.err`. Raw bearer token values are never written to evidence JSON (`token:<hex>` is recorded as `"token"`).

```sh
./.claude/skills/verify/helpers/ctl.sh evidence <feature-id> <label> [--auth <mode>] [--expect-exit <N>] <agent> <subcommand> [args...]
```

Proof standards:

- Exercise the real compiled `example.main` client against the real Blood `memd` socket. Never substitute unit tests or mock sockets for live feature proof.
- Capture both the action and a confirming read. For writes (`remember`, `edit`, `pin`, `forget`), capture the subsequent `read` or `recall` that observes the resulting state.
- For refusal proofs (`forbidden`, `not_found`, `bad_request`, `Invalid`), pass `--expect-exit 2` (protocol `Rejection`) or `--expect-exit 1` (local `Invalid`) and verify `stderr` contains the expected error code and zero credential text.
- Evidence lives in `.verify-artifacts/<run-id>/` and must survive `ctl.sh cleanup`.

## Cleanup

Stop the recorded `memd` process and remove the disposable scratch home after every run, including failed runs.

```sh
./.claude/skills/verify/helpers/ctl.sh cleanup
```

Cleanup requires a valid `state.env` inside an owner-matching `/tmp/memlib-v.*` or `/private/tmp/memlib-v.*` scratch directory, verifies the recorded PID command matches the launched `memd` binary before signaling (`SIGTERM`, then `SIGKILL` after 5 seconds if still alive), copies `memd.log` into the run's artifact directory, removes the scratch directory and pointer file, and preserves `.verify-artifacts/<run-id>/`. Cleanup is idempotent and never kills processes by name.

## Helpers

- `.claude/skills/verify/helpers/ctl.sh` is an executable Bash controller supporting `launch`, `artifacts-dir`, `doctor`, `drive`, `evidence`, and `cleanup`.
- `.claude/skills/verify/features/README.md` indexes the mapped user journeys (`connect-and-discover`, `typed-memory-calls`, `memory-model`, `priming-client`, `failure-modes`).
- Run `/maintain-verification-skill` after changing `memlib` public APIs or `example/main.blood` commands to keep the feature map accurate.
