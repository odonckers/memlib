# memlib

Follow [odonckers/conventions](https://github.com/odonckers/conventions) for the rules every odonckers repository shares. This file adds only `memlib`'s own rules.

`memlib` is the pure Blood (`0.0.22`) connector and query SDK for [memd](https://github.com/odonckers/memd). See [docs/architecture.md](docs/architecture.md) for the full system boundary and flow diagrams.

## Strict connector-only boundary

- `memlib` is a client SDK only. Never add filesystem memory storage, Markdown file persistence, search indexing, lock management, or local caching of memories to this repository.
- All durable storage and access policy enforcement live in `memd`.
- Never reintroduce Rust, Cargo, or `store/` code into `memlib`.
- Treat exported document paths from `export_files()` as untrusted data. Never open, create, or delete memory files in `memlib`.
- Protocol changes observable by clients start in `botd` (`docs/specs/`) before changing `memlib`.

## Workspace layout

- `workspace.blood`: Blood `0.0.22` workspace with members `.` (`memlib`) and `example`.
- `client.blood`, `credentials.blood`, `curation.blood`, `priming.blood`: library modules.
- `client_tests.blood`: VM unit tests.
- `example/main.blood`: CLI consumer that exercises every `memlib` public method.
- `example/negotiation_test.py`, `example/socket_test.py`, `example/verify.sh`: live socket and protocol verification scripts.

## Checks and gates

Run these from the repository root with Blood `0.0.22` on `PATH` before finishing any change:

- `blood check`
- `blood test --engine vm`
- `bash example/verify.sh` (or `MEMD_BIN=/path/to/memd bash example/verify.sh` when a Blood `memd` binary is already built)

On macOS, temporary socket directories must use resolved short paths under `/private/tmp` so `/tmp` and `/var` symlinks never trip `memd`'s symlink checks and Unix socket paths stay under 104 bytes.

## Live verification skill

Use the project-local `/verify` skill at `.claude/skills/verify/` (symlinked at `.opencode/skills/verify`) to drive the compiled `example.main` client against a disposable Blood `memd` instance, capture evidence under `.verify-artifacts/<run-id>/`, and tear down cleanly.
