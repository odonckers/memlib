# memlib

`memlib` is the Blood (`0.0.22`) connector and query SDK for [memd](https://github.com/odonckers/memd). It sends typed Memory `0.1` and Priming `0.6-draft` requests over an owner-only Unix socket or over TCP to a remote `memd`, such as on a NAS. `memd` owns memory IDs, Markdown files, search indexes, locks, and access grants. `memlib` has no local storage, index, or cache.

[Save and read by ID](#save-and-read-by-id) · [Connect](#connect) · [Calls](#calls) · [Memory model](#memory-model) · [Priming](#priming) · [Error handling](#error-handling) · [Architecture](docs/architecture.md) · [Verify](#verify)

## Save and read by ID

Use a shell with Git, Blood `0.0.22`, Clang 16 or newer, and Python 3.11+ with assertions enabled. The commands below build a temporary `memd` binary and the `example.main` client, then save a fact, read it back, confirm a denied delete exits `2`, and read the unchanged fact again.

```sh
set -eu
tmp_base=/tmp
[ -d /private/tmp ] && tmp_base=/private/tmp
work=$(mktemp -d "$tmp_base/memlib-demo.XXXXXX")
trap 'rm -rf "$work"' EXIT

blood build example.main -o "$work/client"
```

If you already have a compiled `memd` binary, pass its path as `MEMD_BIN`. Otherwise build it from a sibling `../memd` checkout with `(cd ../memd && blood build memd.main -o "$work/memd")`.

```sh
MEMD_BIN="${MEMD_BIN:-$work/memd}" python3 -B - "$work/client" <<'PY'
from contextlib import ExitStack
import hashlib, json, os, secrets, socket, subprocess, sys, tempfile, time
from pathlib import Path

client = sys.argv[1]
server = os.environ["MEMD_BIN"]
tmp_base = "/private/tmp" if Path("/private/tmp").is_dir() else "/tmp"

with ExitStack() as stack:
    home = Path(stack.enter_context(tempfile.TemporaryDirectory(prefix="memlib-", dir=tmp_base))).resolve()
    token = secrets.token_hex(32)
    policy = home / "access.json"
    policy.write_text(json.dumps({
        "version": 1,
        "grants": [{
            "agent": "scout",
            "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
            "calls": ["remember", "read"],
            "expires": int(time.time() * 1000) + 120000,
        }],
    }))
    policy.chmod(0o600)

    sock = home / "botd-mem/memory.sock"
    env = {"HOME": str(home), "XDG_RUNTIME_DIR": str(home), "MEMD_TEST_HOME": str(home),
           "BOTD_MEM_ACCESS_FILE": str(policy)}
    proc = stack.enter_context(subprocess.Popen([server, "serve"], env=env, umask=0o077, stderr=subprocess.DEVNULL))
    stack.callback(proc.terminate)
    for _ in range(200):
        try:
            with socket.socket(socket.AF_UNIX) as probe:
                probe.connect(str(sock))
            break
        except (FileNotFoundError, ConnectionRefusedError):
            time.sleep(0.02)

    creds = home / "credentials.json"
    creds.write_text(json.dumps({"version": 1, "socket": str(sock),
                                 "tokens": [{"agent": "scout", "token": token}]}))
    creds.chmod(0o600)

    def call(*args):
        return subprocess.run([client, str(sock), "scout", *args],
                              env={"BOTD_MEM_SOCKET_CREDENTIALS": str(creds)},
                              capture_output=True, text=True, timeout=10)

    note = "The orchard gate sticks."
    saved = call("remember", note)
    saved.check_returncode()
    mid = json.loads(saved.stdout)["id"]

    read = call("read", mid)
    read.check_returncode()
    record = json.loads(read.stdout)
    assert record["id"] == mid and record["content"] == note
    print(mid, record["content"])

    denied = call("forget", mid)
    assert denied.returncode == 2 and denied.stderr.startswith("forbidden:"), denied
    print(denied.returncode, denied.stderr.strip())

    after = call("read", mid)
    after.check_returncode()
    assert json.loads(after.stdout) == record
PY
```

Add `memlib` to another Blood `0.0.22` package with `blood pkg add github:odonckers/memlib --name memlib --allow-ffi` or a local path dependency in `package.blood`. The calling executable must enable `ffi: .Some { value: Ffi { symbols: [] } }` so Blood permits `std.os.Libc` socket calls.

## Connect

Use `memlib.connect_endpoint(raw, agent, token)` or `memlib.with_endpoint_credentials(raw, agent, path)` when the destination comes from configuration. `memlib.parse_endpoint(raw)` accepts `/abs/path`, `unix:///abs/path`, `tcp://192.0.2.10:8080`, or `tcp://[2001:db8::10]:8080`. It returns `Endpoint.Unix { path }` or `Endpoint.Tcp { host, port }`; `endpoint.uri()` formats it as a bare path or a canonical TCP URI. TCP accepts numeric IPv4 and IPv6 literals and ports `1`–`65535`.

Transport-specific constructors:

- `memlib.connect(socket, agent)` binds an absolute Unix socket path and lowercase ASCII agent name (1 to 64 bytes, `a-z`, `0-9`, `-`) without a bearer token.
- `memlib.with_credentials(socket, agent, path)` reads a private [v1 credentials document](https://botd.sh/specs/memory#scoped-unix-credentials-version-1) before every exchange, including discovery.
- `memlib.scoped(socket, agent, token)` binds a 64-character lowercase hexadecimal bearer token directly for synthetic tests.
- `memlib.connect_tcp(host, port, agent, token)` binds a numeric IP address (no brackets around an IPv6 host argument) and requires a 64-character lowercase hexadecimal bearer token.
- `memlib.connect_tcp_public(host, port, agent)` and `memlib.connect_endpoint(raw, agent, .None)` on TCP support anonymous `capabilities()` discovery. Protected calls fail locally with `Invalid` before opening a connection unless a bearer or credentials file was configured.

Keep credentials out of command-line arguments and logs. The `example.main` client reads a credentials path from `BOTD_MEM_SOCKET_CREDENTIALS` or a test token from `MEMLIB_TEST_TOKEN`, and rejects setting both at once.

Both credential-file constructors validate the opened descriptor and its contents:

1. Regular file opened with `O_NOFOLLOW` (symlinks fail).
2. Owned by the current effective UID with mode `0600` and link count `1`.
3. Size at most 1 MiB.
4. Exact JSON keys: `version: 1`, `tokens`, and exactly one of `socket` or `endpoint`. A legacy `socket` value matches the absolute Unix path; `endpoint` must match the supplied destination verbatim, including any `unix://` prefix or IPv6 spelling. TCP requires `endpoint`. Tokens must have unique agent names and bearer values, no `person` entry, and an entry matching `agent`.

On Unix, `memlib` verifies that the socket file is owned by the current effective UID, has no group or other permission bits, and matches the kernel peer UID after connecting. On both transports, capability discovery (`GET /v1/capabilities`) runs anonymously before every typed call and requires Memory `0.1`, Priming `0.6-draft`, and the target operation in `calls`.

### Remote NAS

For a NAS running a TCP-enabled `memd`, use its numeric address on a trusted private network or encrypted tunnel. TCP carries plain HTTP, including the bearer; it does not provide TLS or authenticate the server.

```sh
# Replace the example address with the NAS address and port.
endpoint=tcp://192.0.2.10:8080
./client "$endpoint" scout capabilities
BOTD_MEM_SOCKET_CREDENTIALS="$HOME/.config/memlib/nas.json" \
  ./client "$endpoint" scout recall orchard
```

Set `nas.json` to mode `0600`. Its `endpoint` must match `$endpoint` exactly, and its token must match a scoped grant provisioned on the NAS:

```json
{"version":1,"endpoint":"tcp://192.0.2.10:8080","tokens":[{"agent":"scout","token":"<64 lowercase hex characters>"}]}
```

## Calls

Keep the `Saved.id` returned by `remember` or `create`, parse it with `std.Uuid.parse(saved.id)?`, and pass the `std.Uuid` to `read`, `edit`, `patch`, `pin`, or `forget`.

| Client method | Result and behavior |
| --- | --- |
| `capabilities()` | Protocol versions, server name and version, and advertised operations |
| `remember(kind, content)`, `create(NewMemory)` | Server-assigned UUID in `Saved.id`. `NewMemory` supports optional `channel_id`, `subject_ids`, `valid_to`, `source_type`, `payload`, `trigger`, `audience_id`, and `cues`. |
| `read(id)`, `edit(id, content)`, `patch(id, Patch)` | Full `Memory` record verified against the requested `id` and `agent`. Set `valid_to: .Clear` in `Patch` to remove expiry. |
| `recall(text)`, `list(Query)` | One `Page` of records plus optional opaque `next` cursor. Omit `q` for chronological order and pass `next` back as `Query.cursor`. |
| `pin(id, bool)`, `forget(id)` | `pin` returns the updated `Memory` and verifies `pinned` matches the request. `forget` expects an empty HTTP `204`. |
| `prime(text)`, `prime_with(PrimeRequest)` | `Priming` layers (`standing`, `cued`, `recent`), `decision_id`, `left_out` counts, `context_hash`, and `policy_version`. |
| `export_files()`, `import_files(Archive)` | Markdown `Document` payloads or `Imported` counts and per-file refusals. Treat exported paths as untrusted data. `memlib` never opens them. |
| `exchange(method, path, body)` | Raw HTTP `Response { status, body }` for Memory v1 routes, including server error replies. |

## Memory model

These methods send requests to a `memd` that supports the corresponding Phase 3 routes. Existing 13-field v1 replies still decode; fields omitted by the server receive their `Memory` defaults.

| Client method | Example CLI subcommand | Result |
| --- | --- | --- |
| `supersede(id, content, reason)` | `supersede <id> <content> <reason> [trigger-json]` | `Superseded`: replacement and change-note memories, with their IDs and the prior memory ID. Use `supersede_with(id, SupersedeRequest)` to specify a replacement kind or trigger list. Omit the list to inherit it; pass `[]` to clear it. |
| `record_use(id, outcome)` | `use <id> <outcome>` | Updated `Memory`. Outcomes are `used`, `confirmed`, `corrected`, `succeeded`, and `failed`; `memd` validates the outcome. |
| `triggers(situation)` | `triggers <situation>` | `TriggerResult` containing the `fired` memories from the caller's mind. |
| `dream()` | `dream` | `DreamResult` with `faded_ids`, `consolidated_ids`, `skipped_protected`, and `active_day`. |
| `set_working_self(goals)` | `working-self '["goal"]'` | `WorkingSelf` with the agent and its goals. An empty array clears the goals. Use `exchange("GET", "/v1/working-self", "")` to read the current goals. |

## Priming

Use `prime(text)` for default budgets or `prime_with(PrimeRequest)` to supply an `Event`, optional `channel_id`, per-layer `Budget` (`standing`, `cued`, `recent`), `standing_hash`, or `goals` on Phase 3 servers.

When `standing.unchanged` is `true`, `memlib` verifies that the returned `standing.hash` matches your requested `standing_hash` and that `standing.text` and `standing.items` are omitted on the wire. Reuse your cached standing text for that hash. Keep `decision_id` and item `ref` values with the turn when recording provenance.

## Error handling

Handle these failure types at the caller boundary:

- `memlib.Rejection { code, message }` represents a protocol refusal. Branch on `code`: `incompatible` and `unsupported` come from capability negotiation; `forbidden`, `bad_request`, `not_found`, and `conflict` come from `memd`.
- `memlib.Invalid {}` represents local input validation failure, missing TCP credentials for a protected call, bad credentials file or socket permissions, peer UID mismatch, send/receive timeout, malformed HTTP framing, or response identity mismatch (`id` or `mind`).
- `std.os.Errno`, `std.json.Bad`, and `std.Malformed` propagate OS socket/file errors, JSON decode failures, and invalid UUID or UTF-8 bytes.

Limits and transport guarantees:

- Replies including HTTP headers are capped at 8 MiB.
- Unix reads and writes have a 3-second idle timeout. TCP allows up to 3 seconds to dial, 3 seconds total to send, and 3 seconds total to receive through EOF, per connection.
- Every call uses a fresh connection and never retries automatically. If a write reply is lost, read state back before retrying.

## Architecture

See [docs/architecture.md](docs/architecture.md) for Mermaid diagrams covering the `memlib` and `memd` system boundary, workspace layout, request and credential flow, and both transports.

## Verify

Run all checks from the repository root with Blood `0.0.22` on `PATH`:

```sh
blood check
blood test --engine vm
bash example/verify.sh
```

`example/verify.sh` checks the workspace, runs VM tests, builds `example.main`, tests negotiation, framing, and credentials with mock Unix and TCP peers (`example/negotiation_test.py`), tests live Unix socket calls and credential rotation (`example/socket_test.py`), and replays the 24 pinned Memory v1 exchanges against Blood `memd`.

To point `example/verify.sh` at a prebuilt `memd` binary, pass `MEMD_BIN`:

```sh
MEMD_BIN=/path/to/memd bash example/verify.sh
```

The socket tests require a Phase 3B daemon. To test a local build, run `MEMD_BIN=/path/to/phase-3b-memd bash example/verify.sh`.

[Memory protocol](https://botd.sh/specs/memory) · [Priming](https://botd.sh/specs/priming) · [MIT license](LICENSE)
