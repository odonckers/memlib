# memlib 0.1.0 for Blood 0.0.22

Use this preview with synthetic data on a private Unix socket. From a consuming
Blood project, replace REV with a reviewed 40-character commit.

```sh
blood pkg add github:odonckers/memlib@REV --path blood --name memlib --allow-ffi
```

See [the executable](../example/main.blood) for error handling. The executable
provides std.os.Libc for the standard Unix socket calls with an empty FFI symbol
list. No store, Rust runtime, botd process or memory file access is required.

```blood
let client = memlib.connect(socket, "scout")?
let saved = client.remember("fact", "The orchard gate sticks.")?
let id = std.Uuid.parse(saved.id)?
let edited = client.edit(id, "The orchard gate was oiled.")?
let current = client.read(id)?
let page = client.recall("orchard")?
let layers = client.prime("orchard")?
```

Each call checks the peer UID before sending HTTP/1.1. For scoped tests use
`memlib.scoped(socket, agent, token)` with a synthetic lowercase hex token.
The client never retries writes. Read back the state after a lost response.
Handle Rejection.code and display Rejection.message. Invalid covers the local
configuration, peer check and HTTP framing. OS, UTF-8 and JSON failures propagate.

## Reproduce from the repository root

```sh
blood check
blood test --engine vm
out=$(mktemp -d)
blood build example.main -o "$out/client"
cargo install --locked --git https://github.com/odonckers/memd --rev 0b761e1858e2ffb7d91b1f60b69e30b44bdf5b73 --root "$out" botd-mem
python3 example/socket_test.py "$out/client" "$out/bin/botd-mem"
```

The harness supplies disposable HOME, grants and MEMLIB_TEST_TOKEN. It checks
rejected input, isolation, Markdown, stale search hits, Priming and revocation.

## Qualification and rollback

- Replace the Rust reference in parity runs only after replaying shared memory
  0.1 and Priming 0.6-draft fixtures against both services. This slice projects
  core fields, first-page recall, content edits and default prompt texts.
- Keep real credential handling in the trusted Rust client pending private
  credential file validation, rotation and independent security review.
- Qualify deadlines and streaming before use with untrusted peers. The transport
  blocks until close and requires Content-Length within an 8 MiB response.
- Keep existing integrations on Rust until botd passes the same checks. To
  roll back this trial, stop the example and run `cargo test --locked` at
  98afd67c13789e12dc063c4d248c9a732b49e7fe. No migration or release occurs.

For conformance tests, Client.exchange(method, path, body) returns the HTTP
status and raw UTF-8 body, including errors. It accepts only memory v1 paths
and GET, POST, PUT, DELETE or PATCH. The example's exchange command takes those
three arguments and prints the status line followed by the body. Use this for
malformed JSON cases, budgets, discovery and forget. These lack typed methods.
