# memlib

## Current Rust library

Rust applications embed `memlib` to store durable, editable Markdown
memories on macOS and Linux.
The SQLite search index can be rebuilt from the files. A separate priming
log records which memories were used, without recording the event text.

| Layer | Responsibility |
| --- | --- |
| [botd](https://github.com/odonckers/botd) | Orchestrate sessions and define the memory protocol |
| [memd](https://github.com/odonckers/memd) | Bind the Unix socket, enforce access policy and manage service paths |
| memlib | Store, retrieve, rank and curate local memories |

## Opt-in Blood client preview

The [Blood SDK](https://github.com/odonckers/memlib/tree/15eea5d7e0e118b1c6e65a66495ed8d8cc629109/blood)
lets independent applications call memd over HTTP on a private Unix socket.
The client needs no store access. The Rust library above remains the current
storage implementation. Use synthetic data for preview tests and keep real
credentials in the trusted Rust client.

With Blood 0.0.22, add the preview to a consuming project at the tested revision.

```sh
blood pkg add github:odonckers/memlib@15eea5d7e0e118b1c6e65a66495ed8d8cc629109 --path blood --name memlib --allow-ffi
```

The client checks for memory protocol `0.1`, Priming `0.6-draft` and the
requested operation before sending data. The typed subset covers `remember`,
`read`, content-only `edit`, first-page `recall` and `prime` with default
budgets. memd authorizes calls and manages Markdown, IDs, indexing, recall
and Priming. The client never retries writes. Read back state after a lost
reply. See the [SDK guide](https://github.com/odonckers/memlib/blob/15eea5d7e0e118b1c6e65a66495ed8d8cc629109/blood/README.md)
for the executable example, raw exchange and transport limits.

## Embed the Rust store

For the Rust revision used by [botd-mem](https://github.com/odonckers/memd/blob/08adc3d6d0cdd347f2790f8545426431956710a2/Cargo.toml), add this to your Cargo manifest.
The example uses `serde_json` and `tempfile`.

```toml
[dependencies]
memlib = { git = "https://github.com/odonckers/memlib", rev = "98afd67c13789e12dc063c4d248c9a732b49e7fe" }
serde_json = "1"
tempfile = "3"
```

Use a dedicated private directory on a local filesystem. The store takes
an exclusive advisory lock on the minds directory. The caller must supply
trusted paths, authorize access to each mind and serialize calls. Use
`prime` for a single mind. Only use `prime_with_person` with explicit
permission to include the person's memories. For untrusted clients,
configure [scoped access in memd](https://github.com/odonckers/memd#scoped-memory-access).

```rust
use memlib::{Settings, Store, StorePaths, memory::Mind};
use serde_json::json;

fn main() -> Result<(), Box<dyn std::error::Error>> {
    let root = tempfile::tempdir()?;
    let paths = StorePaths::under(root.path());
    let mut store = Store::open(&paths, Settings::default())?;
    let mind = Mind::parse("research").unwrap();
    let body = serde_json::from_value(json!({"kind":"fact","content":"Use UTC"}))?;
    let id = store.remember(&mind, body).unwrap();
    assert_eq!(store.read(&mind, id).unwrap().content, "Use UTC");
    Ok(())
}
```

## Development

From a standalone checkout, use the [pinned Rust toolchain](https://github.com/odonckers/memlib/blob/main/rust-toolchain.toml).
Cargo fetches the Git dependencies without a sibling botd checkout.

```sh
rustup toolchain install
cargo fmt --all --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
cargo doc --locked --no-deps
```

[Cargo.toml](https://github.com/odonckers/memlib/blob/main/Cargo.toml) pins `botd-memory-server` to a botd commit until a
compatible registry release is available.
[CI](https://github.com/odonckers/memlib/blob/main/.github/workflows/ci.yml)
checks Rust on Linux and macOS and the Blood preview on Ubuntu 24.04.

Keep the Markdown tree and priming log together when
backing up a stopped store.

### Check the Blood preview

From the repository root, use Blood 0.0.22 and the pinned Rust toolchain.
The negotiation test uses synthetic peers. The socket test runs the pinned
Rust memd in a disposable home and checks scoped access, edits, recall,
Priming and grant revocation.

```sh
blood check
blood test --engine vm
out=$(mktemp -d)
blood build example.main -o "$out/client"
python3 example/negotiation_test.py "$out/client"
cargo install --locked --git https://github.com/odonckers/memd --rev 0b761e1858e2ffb7d91b1f60b69e30b44bdf5b73 --root "$out" botd-mem
python3 example/socket_test.py "$out/client" "$out/bin/botd-mem"
```

Extracted from [the memory server](https://github.com/odonckers/memd/tree/f9329f84af60c4f633bd0f5f213e17926baa4276).
Existing memory IDs and the priming policy version are preserved.
[Documentation](https://botd.sh) · [MIT license](https://github.com/odonckers/memlib/blob/main/LICENSE)
