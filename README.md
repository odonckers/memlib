# memlib

[Save a fact and read it by ID](https://github.com/odonckers/memlib/blob/main/blood/README.md#install-in-a-clean-project)
with the Blood client. The example checks that the server refuses a
delete outside the grant and returns the original fact afterward.

Use the root `memlib` package to call [memd](https://github.com/odonckers/memd)
over a private Unix socket. The server owns memory IDs, files, indexing
and grants. The [SDK guide](https://github.com/odonckers/memlib/blob/main/blood/README.md) covers installation,
[connection options](https://github.com/odonckers/memlib/blob/main/blood/README.md#connect), [calls](https://github.com/odonckers/memlib/blob/main/blood/README.md#calls)
and [error handling](https://github.com/odonckers/memlib/blob/main/blood/README.md#failures-and-limits).

For a trusted application that manages its own files, see the
[embedded Rust store](https://github.com/odonckers/memlib/blob/main/docs/store.md).

[Memory protocol](https://botd.sh/specs/memory) · [Priming](https://botd.sh/specs/priming) · [MIT license](https://github.com/odonckers/memlib/blob/main/LICENSE)
