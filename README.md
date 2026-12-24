# memlib

A Rust library for durable, editable Markdown memories on macOS and Linux.
The SQLite search index can be rebuilt from the files. A separate priming
log records which memories were used, without recording the event text.

| Layer | Responsibility |
| --- | --- |
| [botd](https://github.com/odonckers/botd) | Orchestrate sessions and define the memory protocol |
| [memd](https://github.com/odonckers/memd) | Bind the Unix socket, enforce access policy and manage service paths |
| memlib | Store, retrieve, rank and curate local memories |

Use a dedicated private directory on a local filesystem. The store takes
an exclusive advisory lock on the minds directory. The caller must supply
trusted paths, authorize access to each mind and serialize calls. Use
`prime` for a single mind. Only use `prime_with_person` with explicit
permission to include the person's memories. Use memd for untrusted clients.

```rust
use memlib::{Settings, Store, StorePaths, memory::Mind};
use serde_json::json;

let root = tempfile::tempdir()?;
let paths = StorePaths::under(root.path());
let mut store = Store::open(&paths, Settings::default())?;
let mind = Mind::parse("research").unwrap();
let body = serde_json::from_value(json!({"kind":"fact","content":"Use UTC"}))?;
let id = store.remember(&mind, body).unwrap();
assert_eq!(store.read(&mind, id).unwrap().content, "Use UTC");
# Ok::<(), Box<dyn std::error::Error>>(())
```

## Development

Clone this repository and run the following commands with rustup installed.

```sh
cargo fmt --all --check
cargo clippy --locked --all-targets -- -D warnings
cargo test --locked
```

The protocol dependency is pinned to a botd commit until a compatible
registry release is available. Use a reviewed Git revision of this library
in the meantime. Keep the Markdown tree and priming log together when
backing up a stopped store.

Extracted from [the memory server](https://github.com/odonckers/memd/tree/f9329f84af60c4f633bd0f5f213e17926baa4276).
Existing memory IDs and the priming policy version are preserved.
[Documentation](https://botd.sh) · [MIT license](LICENSE)
