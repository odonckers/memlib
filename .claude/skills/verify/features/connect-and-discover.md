# Connect and discover

Connect and discover verifies that `memlib` negotiates protocol versions over an owner-only Unix socket or a TCP `Endpoint`. `ctl.sh` exercises Unix; see [Verify TCP](../SKILL.md#verify-tcp) for mock and live NAS commands.

## Sub-features

- `discover-anonymous` queries `/v1/capabilities` through `memlib.connect` without credentials.
- `discover-credentials` loads a `0600` v1 credentials document through `memlib.with_credentials` before querying `/v1/capabilities`.
- `discover-scoped` binds an explicit bearer token through `memlib.scoped` (`MEMLIB_TEST_TOKEN`) for capability discovery and an authenticated `recall` call without recording raw token hex in evidence.
- `capabilities-contract` verifies `protocol == "0.1"`, `priming == "0.6-draft"`, server metadata, and advertised call names.

## How to get to it (user POV)

- Call `memlib.connect(socket, agent)?.capabilities()?` in Blood or run `.claude/skills/verify/helpers/ctl.sh drive --auth none scout capabilities`.
- Call `memlib.with_credentials(socket, agent, path)?.capabilities()?` in Blood or run `.claude/skills/verify/helpers/ctl.sh drive --auth creds scout capabilities`.
- Call `memlib.scoped(socket, agent, token)?.capabilities()?` or `recall(...)` in Blood, or run `.claude/skills/verify/helpers/ctl.sh drive --auth token scout capabilities` and `.claude/skills/verify/helpers/ctl.sh drive --auth token scout recall orchard`.
- Call `memlib.connect_tcp_public(host, port, agent)?.capabilities()?` for anonymous TCP discovery, and `memlib.connect_tcp(host, port, agent, token)?.recall(...)` for a protected TCP call.

## Driving it with ctl.sh

Preconditions:

- `ctl.sh launch` succeeded and created an isolated `memd` socket with `0600` permissions.
- `ctl.sh doctor` reports `"healthy": true` and `"auth_probe": "ok"`.

- **Resolve active artifact directory.** Pin the current run's exact artifact path. Run `ART_DIR="$(.claude/skills/verify/helpers/ctl.sh artifacts-dir)"`. Exit code `0`; `ART_DIR` holds the active `.verify-artifacts/<run-id>` path.
- **Anonymous discovery.** Query capabilities without sending credentials. Run `.claude/skills/verify/helpers/ctl.sh evidence connect-and-discover anon-caps --auth none scout capabilities`. Exit code `0`; `"$ART_DIR/connect-and-discover/anon-caps.out"` contains valid JSON with `"protocol": "0.1"`, `"priming": "0.6-draft"`, and non-empty `"calls"` and `"server"`.
- **Credential-backed discovery.** Query capabilities with the `0600` v1 credentials file bound to `scout`. Run `.claude/skills/verify/helpers/ctl.sh evidence connect-and-discover creds-caps --auth creds scout capabilities`. Exit code `0`; `"$ART_DIR/connect-and-discover/creds-caps.out"` matches the anonymous capability payload and `.err` is empty.
- **Explicit-token discovery and scoped call.** Exercise `memlib.scoped` (`MEMLIB_TEST_TOKEN`) for both discovery and an authenticated `recall`. Run `.claude/skills/verify/helpers/ctl.sh evidence connect-and-discover scoped-caps --auth token scout capabilities` and `.claude/skills/verify/helpers/ctl.sh evidence connect-and-discover scoped-recall --auth token scout recall orchard`. Both exit `0`; `scoped-caps.out` matches the capability contract, `scoped-recall.out` returns `{"memories": ...}`, and both `.json` metadata files record `"auth": "token"` with zero raw token hex.
- **Verify advertised operations.** Inspect the active run's captured capability document directly. Run `python3 -B - "$ART_DIR/connect-and-discover/creds-caps.out" <<'PY'
import json, sys
d = json.load(open(sys.argv[1], encoding="utf-8"))
assert d["protocol"] == "0.1" and d["priming"] == "0.6-draft" and {"remember", "read", "edit", "list", "forget"}.issubset(set(d["calls"])), d
print("verified", d["server"])
PY`. Command prints `verified` with the server name and version.

## Gotchas

- `with_credentials` validates the credentials file on every exchange, including `capabilities`, even though the HTTP discovery request itself never transmits the bearer token.
- `--auth token` reads the active agent's token from the isolated credentials file internally so bearer hex never appears on command lines or in evidence JSON.
- macOS `/tmp` and `/var` are symlinks to `/private/tmp` and `/private/var`. `ctl.sh` resolves scratch directories under `/private/tmp` so socket paths stay under 104 bytes and avoid symlink rejections.
- Passing `person` as the agent name to `with_credentials` is rejected locally with `Invalid`.
