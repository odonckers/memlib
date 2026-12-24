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

## Planned Blood SDK

[The component plan](https://github.com/odonckers/botd/issues/193) makes
`memlib` the public client SDK for [memd](https://github.com/odonckers/memd).
Both botd and independent applications will use the same SDK to request
memory operations. The service will own Markdown storage, memory IDs,
indexing, authorization, recall and Priming. Clients will need no direct
access to the store.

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
compatible registry release is available. Keep the Linux and macOS Rust jobs
in [CI](https://github.com/odonckers/memlib/blob/main/.github/workflows/ci.yml). When the Blood SDK package lands, add
the [verified Blood 0.0.22 installer](https://github.com/odonckers/botd/blob/bc6c7bf5b0d21567467d6c3769ec705e3e95a3e8/.github/workflows/botd-ci.yml)
on Ubuntu 24.04. Verify the archive checksum before extraction, then run
`blood check` and `blood test --engine vm` in the SDK package directory.

Keep the Markdown tree and priming log together when
backing up a stopped store.

Extracted from [the memory server](https://github.com/odonckers/memd/tree/f9329f84af60c4f633bd0f5f213e17926baa4276).
Existing memory IDs and the priming policy version are preserved.
[Documentation](https://botd.sh) · [MIT license](https://github.com/odonckers/memlib/blob/main/LICENSE)
