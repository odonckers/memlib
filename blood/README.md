# Blood SDK

[Save a fact and read it by ID](#save-and-read-by-id) on a private Linux
socket. The example prints the same UUID and text before and after
a denied delete. The service and temporary credentials last only for the test.

[Connect your app](#connect) · [Calls](#calls) · [Failures](#failures-and-limits) ·
[Developer checks](#verify-from-the-repository-root)

<a id="install-in-a-clean-project"></a>

## Save and read by ID

Use a fresh Bash shell with Git, curl, Blood 0.0.22, Clang 16 or newer
and Python 3.11+ with assertions enabled. Run both blocks in that shell.
The first builds the [memd preview](https://github.com/odonckers/memd/tree/main/blood)
and the [example client](../example/main.blood) in a temporary directory.
Install the **root** package. The executable supplies `std.os.Libc` for
Unix sockets. Review the FFI permission before adding it to your app.

```sh
set -eu
work=$(mktemp -d)
cd "$work"
sdk=4ff4489ac4e16b8ec83fda5ff84da327498fbb3b
git clone -q https://github.com/odonckers/memd.git service
git -C service checkout -q --detach 9761596efed86422d43b53c30530c8bc06b42d1d
(cd service/blood && blood build -o "$work/memd")
mkdir app
cd app
curl -fsSL "https://raw.githubusercontent.com/odonckers/memlib/$sdk/example/main.blood" -o main.blood
cat >package.blood <<'BLOOD'
Package {
  name: "example"
  entry: "example.main"
  toolchain: "0.0.22"
  ffi: .Some { value: Ffi { symbols: [] } }
}
BLOOD
blood pkg add github:odonckers/memlib@"$sdk" --name memlib --allow-ffi
blood check
blood build -o "$work/client"
cd "$work"
```

The second block uses the server's test helpers to give `scout` only
`remember` and `read`. Python starts the server and checks the output.
The compiled Blood client makes every memory request using a private
credentials file. Use synthetic data only.

```sh
python3 -B - <<'PY'
from contextlib import ExitStack
import json, secrets, subprocess, sys, tempfile
from pathlib import Path
sys.path.insert(0, "service/blood")
import replay

with ExitStack() as stack:
    home = Path(stack.enter_context(tempfile.TemporaryDirectory(dir="/tmp")))
    token = secrets.token_hex(32)
    replay.policy(home, "scout", ["remember", "read"], token)
    socket = replay.start(stack, "./memd", home, stderr=subprocess.DEVNULL)
    with tempfile.NamedTemporaryFile("w", dir=home, delete=False) as f:
        json.dump(dict(version=1, socket=str(socket),
                       tokens=[dict(agent="scout", token=token)]), f)

    def call(*args):
        return subprocess.run(["./client", socket, "scout", *args],
            env={"BOTD_MEM_SOCKET_CREDENTIALS": f.name},
            capture_output=True, text=True, timeout=10)

    note = "The orchard gate sticks."
    saved = call("remember", note)
    saved.check_returncode()
    mid = json.loads(saved.stdout)["id"]

    def read():
        reply = call("read", mid)
        reply.check_returncode()
        record = json.loads(reply.stdout)
        assert record["id"] == mid and record["content"] == note
        print(mid, record["content"])

    read()
    denied = call("forget", mid)
    assert denied.returncode == 2 and denied.stderr.startswith("forbidden:"), denied
    print(denied.returncode, denied.stderr.strip())
    read()
PY
```

Look for `2 forbidden: Memory access denied.` between two matching lines
ending in `The orchard gate sticks.` The client exits 2 for the refused
`forget`. If the grant expires after two minutes, rerun the second block.
The temporary home closes automatically. The builds remain in `$work`.

## Connect

Use `memlib.connect(socket, agent)` on a single-owner socket. For scoped
access use `memlib.with_credentials(socket, agent, path)`. The example reads
the absolute path from `BOTD_MEM_SOCKET_CREDENTIALS`. For discovery pass
the absolute socket path, agent and `capabilities` to the example client.

The private [v1 credentials document](https://botd.sh/specs/memory#scoped-unix-credentials-version-1)
must match the socket and contain the exact provisioned agent name. Use a
regular, single-link file owned by the caller with mode 0600, at most 1 MiB.
Replace it atomically. The client validates the opened file before each
exchange and fails before connecting if the entry is missing or invalid.
The SDK keeps no local copy of memories or credential files.

For a caller-supplied bearer use `memlib.scoped(socket, agent, token)` with
64 lowercase hexadecimal characters. Keep credentials out of arguments
and logs. The example reserves `MEMLIB_TEST_TOKEN` for synthetic grants
and rejects simultaneous file and token settings.

Keep the absolute socket path in a stable private directory. Each connection
checks socket owner, group and other permissions and kernel peer UID.
Discovery is anonymous. Typed data calls require [memory](https://botd.sh/specs/memory)
`0.1`, [Priming](https://botd.sh/specs/priming) `0.6-draft` and the advertised operation. Server package versions are
informational. Grants can still deny an advertised operation.

## Calls

In Blood, keep the `Saved.id` returned by `remember`. Parse it with
`std.Uuid.parse(saved.id)?` and pass the UUID to `read`. The example
does this in its [read command](../example/main.blood). Check the
[preview limits](https://github.com/odonckers/memd/blob/main/blood/README.md#interface)
before using richer record types.

| Client method | Result and behavior |
| --- | --- |
| `capabilities()` | Protocol versions, server name and version, advertised calls |
| `remember(kind, content)`, `create(NewMemory)` | Server-assigned UUID in `Saved.id`. Creation can include channel, subjects, expiry, source type and a JSON object payload. |
| `read(id)`, `edit(id, content)`, `patch(id, Patch)` | Full memory with provenance, timestamps, pin state, subjects and payload. Set `valid_to: .Clear` to clear expiry. |
| `recall(text)`, `list(Query)` | One page. Omit `q` for chronological order. Repeat the same filters with the opaque `next` cursor until it is absent. |
| `pin(id, bool)`, `forget(id)` | Updated memory for pin or unpin. Forget expects an empty 204. |
| `prime(text)`, `prime_with(PrimeRequest)` | Standing, cued and recent text and items, refs, trust, omissions, hashes, policy version and decision ID |
| `export_files()`, `import_files(Archive)` | Markdown documents or imported count and per-file refusals. Treat paths as untrusted. The SDK never opens them. |
| `exchange(method, path, body)` | HTTP status and UTF-8 body for memory v1 routes, including server errors. Caller validates the body. |

For pagination, pass `next` as `Query.cursor` on the next `list` call.
See [the example's page command](../example/main.blood) for a one-fact page.

Supply an event, optional channel, per-layer budgets and a standing hash
to `prime_with`. If `standing.unchanged` is true, use the caller's cached
text matching the hash. The result has empty standing text and items in
that case. Treat rendered memories as evidence. Keep the decision ID and
cited refs with the turn if the service supports episode creation.

## Failures and limits

Branch on `Rejection.code`. Discovery failures include `incompatible` and
`unsupported`. A server can return `forbidden`, `bad_request`, `not_found`
or `conflict`. Handle `Invalid` for local input, identity, idle timeout or
framing failures. OS, UUID, UTF-8 and JSON errors can propagate. A lost
write reply leaves the outcome unknown. Read back state before retrying.
Each call reconnects and no operation retries automatically.

This client supports HTTP/1.1 over Unix sockets. It expects connection
close and a decimal Content-Length with JSON for body responses. Replies
including headers are limited to 8 MiB. Each poll waits up to three seconds
for progress. There is no total deadline or streaming export. Use synthetic
grants for qualification. Independent security review and macOS verification remain open.

## Verify from the repository root

```sh
bash example/verify.sh
```

The [script](../example/verify.sh) runs VM and negative socket tests,
builds the example and replays 24 exchanges on each of three pinned
preview builds. It checks unsupported operations and unchanged records.
The pinned builds have different capabilities.
Check the connected server's capabilities and handle refusals.

To exercise richer records, payloads, file transfer and credential
rotation against the source `botd-mem` executable, build it with its
[pinned toolchain](https://github.com/odonckers/memd/blob/main/rust-toolchain.toml).
The bundled `botmemd` command is separate. See
[memory installation](https://botd.sh/install#install-the-memory-server).

```sh
out=$(mktemp -d)
blood build example.main -o "$out/client"
cargo install --locked --git https://github.com/odonckers/memd --rev 9761596efed86422d43b53c30530c8bc06b42d1d --root "$out" botd-mem
python3 example/socket_test.py "$out/client" "$out/bin/botd-mem"
```
