# Blood SDK

## Install in a clean project

Use Blood 0.0.22, Git and Clang 16 or newer. In an empty directory save
[main.blood](../example/main.blood) and this `package.blood` beside it.
The executable provides `std.os.Libc` for Unix sockets. It declares no
additional FFI symbols. The SDK requires no Rust runtime.

```blood
Package {
  name: "example"
  entry: "example.main"
  toolchain: "0.0.22"
  ffi: .Some { value: Ffi { symbols: [] } }
}
```

```sh
blood pkg add github:odonckers/memlib@ad1189b79bc51e65e5d80adf85624a27c6c8e079 --name memlib --allow-ffi
blood check
blood build -o client
```

## Connect

Use `memlib.connect(socket, agent)` on a single-owner socket. For scoped
access use `memlib.with_credentials(socket, agent, path)`. The example reads
the absolute path from `BOTD_MEM_SOCKET_CREDENTIALS`. To check discovery
run `./client "$socket" scout capabilities` with the configured socket path.

The private [v1 credentials document](https://github.com/odonckers/botd/blob/f0bc20bdfbe795d1fd988acab8b53ae98baa9f4c/docs/specs/memory.md#scoped-unix-credentials-version-1)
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
Discovery is anonymous. Each data call requires memory `0.1`, Priming
`0.6-draft` and the advertised operation. Server package versions are
informational. Grants can still deny an advertised operation.

## Calls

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

```blood
let page = c.list(memlib.Query { q: .Some("orchard"), kinds: ["fact"], limit: 1 })?
if page.next is .Some(cursor) {
  let more = c.list(memlib.Query { q: .Some("orchard"), kinds: ["fact"], limit: 1, cursor: .Some(cursor) })?
}
```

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

The [script](../example/verify.sh) builds the native client, runs VM and
negative socket tests and replays 24 pinned exchanges on each Blood memd.
All three pinned servers accept basic facts and content edits. Revision
`75c4183` also supports pin and unpin. The two earlier revisions omit them.
None of the three supports full episode creation, export or import.
The suite checks that unsupported requests leave the record unchanged.
Each service uses its own disposable private home.
Run with Python 3.11 or newer and assertions enabled.

For the full curation tests with the reference service, use Rust 1.99.1
in addition to the tools above.

```sh
out=$(mktemp -d)
blood build example.main -o "$out/client"
cargo install --locked --git https://github.com/odonckers/memd --rev 5cc8a6a5e36c5c61c9f4ef09e01b665bea3cdd54 --root "$out" botd-mem
python3 example/socket_test.py "$out/client" "$out/bin/botd-mem"
```
