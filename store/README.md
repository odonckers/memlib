# Embedded fact store

Blood 0.0.22 on Unix. See [probe](probe/main.blood) for a native consumer.
Use a trusted, stable absolute path on a local filesystem. Its parent must
exist. Stop Blood memd before embedding. At 9761596e it locks the runtime
directory only. This package and Rust lock the minds directory itself.

```blood
let db = store.open(minds)?
defer db.close()
let id = db.remember("scout", "Use UTC")?
let fact = db.pin("scout", id, true)?
```

Authorize each agent before calling and serialize operations. Agent names
use 1–64 lowercase ASCII letters, digits or hyphens. `person` is excluded.
`read`, `edit`, `pin` and `forget` take the agent and canonical UUID.
`list(agent)` rescans active files in descending recorded time and UUID order.

The codec follows [memd](https://github.com/odonckers/memd/blob/9761596efed86422d43b53c30530c8bc06b42d1d/blood/store.blood)
for agent facts and explicit-ID person notes. New content takes 1–20000
characters. Owner-only 0700 directories and single-link 0600 regular files
up to 1 MiB are required. Edits use synced atomic replacement. Forget
archives without overwriting. Malformed rows are omitted from lists and
read as `Missing`. Uncertain identities block mutations with `Invalid`.
Duplicates and occupied archive paths return `Conflict`.

## Verify from store/

```sh
blood check
blood test --engine vm
blood build probe.main -o ../store-probe
python3 verify.py ../store-probe
# With memd 9761596e and both binaries built
PYTHONPATH="$MEMD/blood" python3 -B interop.py ../store-probe "$BLOOD_MEMD" "$RUST_MEMD"
```

## memd cutover

Open once before listening and retain the socket lock. After authorization,
delegate fact routes and replace rebuild with `build_index(db.list(agent)?)`.
Map missing to 404, duplicate edits and pins to 501, forget conflicts to
409 and storage failures to 500. Keep request validation, ranking, Priming,
transfer and policy in memd. Retire local helpers only after transfer uses
the same locked storage and socket differential and recovery checks pass.
