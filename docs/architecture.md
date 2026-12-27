# Architecture

`memlib` is the Blood (`0.0.22`) client SDK for `memd`. It speaks the Memory v1 and Priming `0.6-draft` HTTP/1.1 protocol over an owner-only local Unix socket or a remote TCP address. It has no local storage, indexing, or caching.

## System boundary

`memlib` handles connection configuration, credential validation, capability negotiation, request framing, and typed JSON decoding. `memd` owns every durable artifact on disk, including Markdown memory files, UUID assignment, search indexes, access policy evaluation, and exclusive workspace locks. It also owns supersession, use feedback, trigger matching, dream maintenance, working-self goals, and all scoring. The SDK only projects requests and validates replies.

```mermaid
flowchart LR
    App["Caller application (Blood)"] --> SDK["memlib SDK"]

    subgraph memlib_boundary["memlib (connector and query SDK)"]
        SDK --> Creds["credentials.blood\n(v1 credential file checks)"]
        SDK --> Client["client.blood\n(HTTP/1.1 framing,\ncapability negotiation)"]
        Client --> Transport["transport.blood\n(Endpoint, dialing and deadlines)"]
        SDK --> Curation["curation.blood\n(NewMemory, Patch, pin, export/import)"]
        SDK --> Priming["priming.blood\n(PrimeRequest, Standing, Layer)"]
        SDK --> MemoryModel["memory_model.blood\n(supersession, use, triggers, dream, goals)"]
    end

    Transport -- "HTTP/1.1 over Unix or TCP\n(Memory 0.1 + Priming 0.6-draft)" --> Daemon

    subgraph memd_boundary["memd (daemon and storage)"]
        Daemon["memd HTTP server\n(transport checks + grant policy)"] --> Store["memd store\n(Markdown files, index, locks)"]
        Store --> Disk[("Local filesystem\n(XDG data and runtime dirs)")]
    end
```

`memlib` never opens memory files, never writes to the memory directory, and never interprets paths returned by `export_files()` as filesystem targets. Every memory mutation and query goes to `memd`.

## Internal Blood workspace

The repository contains one Blood workspace (`workspace.blood`, toolchain `0.0.22`) with two members.

```mermaid
flowchart TB
    WS["workspace.blood\nmembers: ['.', 'example']\ntoolchain: 0.0.22"]

    subgraph lib["Package: memlib (root)"]
        PKG1["package.blood\nffi: []"]
        CL["client.blood\nClient, connect, scoped, exchange,\nremember, read, edit, recall, list,\nprime, capabilities, forget"]
        TR["transport.blood\nEndpoint parsing, Unix and TCP I/O"]
        CR["credentials.blood\nwith_credentials, with_endpoint_credentials,\nfstat/O_NOFOLLOW, exact destination binding"]
        CU["curation.blood\ncreate, patch, pin,\nexport_files, import_files"]
        PR["priming.blood\nprime_with, Standing cache check,\nUUID verification"]
        MM["memory_model.blood\nsupersede, record_use, triggers,\ndream, set_working_self"]
        CT["client_tests.blood\nVM unit tests"]
    end

    subgraph ex["Package: example (example/)"]
        PKG2["example/package.blood\nentry: example.main\ndep: memlib (path '..')"]
        MAIN["example/main.blood\nCLI driver over memlib"]
        TESTS["example/negotiation_test.py\nexample/socket_test.py\nexample/verify.sh"]
    end

    WS --> lib
    WS --> ex
    ex -- "path dependency" --> lib
    TESTS -- "drives compiled binary" --> MAIN
```

Both packages declare `ffi: .Some { value: Ffi { symbols: [] } }` so Blood grants `std.os.Libc` socket and file-descriptor system calls without importing custom C symbols. `example.main` exercises every public `memlib` method from the command line and serves as the verification binary for CI and `/verify`.

## Request, negotiation, and credentials flow

Every protected typed call opens a fresh connection for capability discovery and a second fresh connection for the operation itself. The client never pools connections or retries requests automatically.

```mermaid
sequenceDiagram
    autonumber
    participant Caller
    participant Client as memlib Client
    participant Creds as credentials.blood
    participant Sock as memd via Unix or TCP

    Caller->>Client: read(id) / remember(...) / prime_with(...)
    alt Client configured with a credential file
        Client->>Creds: authorization(c)
        Creds->>Creds: open(O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW)
        Creds->>Creds: fstat: euid match, mode 0100600, nlink == 1, size <= 1 MiB
        Creds->>Creds: parse strict v1 JSON, exact keys, matching destination and agent
        Creds-->>Client: Authorization: Bearer <token> header (or fail Invalid)
    end

    Client->>Client: reject protected TCP call without a bearer before dialing
    Client->>Sock: dial (Unix owner/mode and peer UID checks, or TCP connect deadline)
    Client->>Sock: GET /v1/capabilities HTTP/1.1 (anonymous, Connection: close)
    Sock-->>Client: 200 OK { protocol: "0.1", priming: "0.6-draft", calls: [...] }
    Client->>Client: verify protocol, priming version, and advertised call

    alt Operation is not capabilities
        Client->>Sock: dial again with the same transport checks
        Client->>Sock: <METHOD> <PATH> HTTP/1.1 + Memory-Agent + Authorization + Content-Length
        Sock-->>Client: HTTP/1.1 status + Content-Length JSON (or 204 empty)
        Client->>Client: validate HTTP framing, status, UUIDs, and record.mind == agent
        Client-->>Caller: typed Memory / Saved / Page / Priming (or Rejection / Invalid)
    end
```

Security invariants enforced at the client boundary:

- Credential files are validated on the open file descriptor before connecting, so invalid or world-readable files fail before any socket bytes are sent.
- Capability discovery never sends a bearer token.
- Response framing rejects `Transfer-Encoding`, duplicate `Content-Length`, and non-JSON content types on non-204 responses. The transport caps replies at 8 MiB.
- Typed memory calls validate record IDs and mind identity where applicable. Supersession checks the replacement and change note against their reported IDs and the caller's mind; trigger results verify every record's mind; working-self replies must name the caller.
- The same `Memory` decoder handles 13-field v1 replies and Phase 3 replies. Optional request fields are omitted when absent, so callers using older servers keep their existing payloads.

## Unix and TCP transport

`Client` binds an `Endpoint` to one agent. `parse_endpoint` accepts an absolute path, a `unix://` URI, or a `tcp://` URI with a numeric IP and nonzero port. `Endpoint.uri()` formats the destination, while `with_endpoint_credentials` preserves the supplied spelling for exact v1 `endpoint` matching. Legacy `socket` documents bind to the absolute Unix path.

`connect_tcp(host, port, agent, token)` requires a bearer for protected NAS calls; `connect_tcp_public(host, port, agent)` supports anonymous discovery. Use TCP on a trusted private network or encrypted tunnel: the SDK transmits plain HTTP and does not authenticate the server.

```mermaid
flowchart TB
    API["Typed SDK methods\n(remember, read, edit, patch, list,\npin, forget, prime_with, export, import)"]
    EX["Client.exchange(method, path, body)\n- route-to-operation mapping\n- credential resolution\n- capability negotiation"]
    HTTP["HTTP/1.1 framing and validation\n(response(), Content-Length, JSON)"]

    API --> EX
    EX --> HTTP

    subgraph transport["transport.blood (transfer boundary)"]
        direction LR
        LOCAL["Unix\n- lstat for owner-only socket\n- nonblocking connect + peer UID\n- 3 s idle read/write timeout"]
        REMOTE["TCP\n- 3 s connect timeout\n- nonblocking socket\n- separate absolute 3 s send/receive deadlines"]
    end

    HTTP --> LOCAL
    HTTP --> REMOTE
    LOCAL --> MEMD_LOCAL["Local memd daemon"]
    REMOTE --> MEMD_REMOTE["Remote memd daemon (NAS)"]
```

`transport.blood` owns socket file descriptors and returns the bytes of one exchange as UTF-8. TCP deadlines use a monotonic clock and span every partial write or read, including response EOF. The typed API, capability negotiation, and HTTP framing are shared across both transports.
