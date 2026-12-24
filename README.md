# memlib

Use memlib from Blood to save a memory in [memd](https://github.com/odonckers/memd),
recall it by text or UUID, and request Priming for a turn. The client talks
HTTP directly over a private Unix socket. The service owns the files,
search index, access policy and memory IDs.

From a Blood 0.0.22 project, install the tested root package.

```sh
blood pkg add github:odonckers/memlib@ad1189b79bc51e65e5d80adf85624a27c6c8e079 --name memlib --allow-ffi
```

```blood
let c = memlib.with_credentials(socket, "scout", path)?
let saved = c.remember("fact", "The orchard gate sticks.")?
let current = c.read(std.Uuid.parse(saved.id)?)?
let page = c.recall("orchard")?
let layers = c.prime("orchard")?
```

See the [SDK guide](blood/README.md) for setup, errors, supported calls and
verification with disposable data. The [example](example/main.blood) handles
failures and exercises the socket. The [embedded store guide](docs/store.md)
covers applications that open a store directly.

[Memory protocol](https://github.com/odonckers/botd/blob/f0bc20bdfbe795d1fd988acab8b53ae98baa9f4c/docs/specs/memory.md) · [Priming](https://github.com/odonckers/botd/blob/f0bc20bdfbe795d1fd988acab8b53ae98baa9f4c/docs/specs/priming.md) · [MIT license](LICENSE)
