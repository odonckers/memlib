# Embed the Rust store

Save and read a fact in a temporary store. From a new Cargo binary project
(`cargo new --bin memory-demo`, then `cd memory-demo`), replace the empty
`[dependencies]` section in `Cargo.toml` with the following. This pins the
store revision used by [botd-mem](https://github.com/odonckers/memd/blob/9761596efed86422d43b53c30530c8bc06b42d1d/Cargo.toml).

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

Replace `src/main.rs` with this program and run `cargo run`. A successful
read matches `Use UTC` and the program exits silently with status 0.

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
cargo fmt --all --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
cargo doc --locked --no-deps
```

[Cargo.toml](https://github.com/odonckers/memlib/blob/main/Cargo.toml) pins `botd-memory-server` to a botd commit until a
compatible registry release is available.
[CI](https://github.com/odonckers/memlib/blob/main/.github/workflows/ci.yml)
checks Rust on Linux and macOS.

For service-owned data, follow [memd’s service instructions](https://github.com/odonckers/memd#use)
before backing up or restoring a store.
