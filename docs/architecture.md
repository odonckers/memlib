# Architecture

`memlib` is the Blood (`0.0.22`) client SDK for `memd`. It speaks the Memory v1 and Priming `0.6-draft` HTTP/1.1 protocol over a local Unix socket and owns zero memory storage.

## System boundary

`memlib` handles connection configuration, credential validation, capability negotiation, request framing, and typed JSON decoding. `memd` owns every durable artifact on disk, including Markdown memory files, UUID assignment, search indexes, access policy evaluation, and exclusive workspace locks.

```mermaid
flowchart LR
    App["Caller application (Blood)"] --> SDK["memlib SDK"]

    subgraph memlib_boundary["memlib (connector and query SDK)"]
        SDK --> Creds["credentials.blood\n(v1 credential file checks)"]
        SDK --> Client["client.blood\n(Unix socket, HTTP/1.1 framing,\ncapability negotiation)"]
        SDK --> Curation["curation.blood\n(NewMemory, Patch, pin, export/import)"]
        SDK --> Priming["priming.blood\n(PrimeRequest, Standing, Layer)"]
    end

    Client -- "HTTP/1.1 over owner-only Unix socket\n(Memory 0.1 + Priming 0.6-draft)" --> Daemon

    subgraph memd_boundary["memd (daemon and storage)"]
        Daemon["memd HTTP server\n(peer UID + grant policy)"] --> Store["memd store\n(Markdown files, index, locks)"]
        Store --> Disk[("Local filesystem\n(XDG data and runtime dirs)")]
    end
```

`memlib` never opens memory files, never writes to the memory directory, and never interprets paths returned by `export_files()` as filesystem targets. Every memory mutation and query crosses the Unix socket boundary to `memd`.

## Internal Blood workspace

The repository contains one Blood workspace (`workspace.blood`, toolchain `0.0.22`) with two members.

```mermaid
flowchart TB
    WS["workspace.blood\nmembers: ['.', 'example']\ntoolchain: 0.0.22"]

    subgraph lib["Package: memlib (root)"]
        PKG1["package.blood\nffi: []"]
        CL["client.blood\nClient, connect, scoped, exchange,\nremember, read, edit, recall, list,\nprime, capabilities, forget"]
        CR["credentials.blood\nwith_credentials, fstat/O_NOFOLLOW,\nstrict v1 JSON validation"]
        CU["curation.blood\ncreate, patch, pin,\nexport_files, import_files"]
        PR["priming.blood\nprime_with, Standing cache check,\nUUID verification"]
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

Every typed call opens a fresh Unix socket connection for capability discovery and a second fresh connection for the operation itself. The client never pools connections and never retries a request automatically.

```mermaid
sequenceDiagram
    autonumber
    participant Caller
    participant Client as memlib Client
    participant Creds as credentials.blood
    participant Sock as Unix socket (memd)

    Caller->>Client: read(id) / remember(...) / prime_with(...)
    alt with_credentials(socket, agent, path)
        Client->>Creds: authorization(c)
        Creds->>Creds: open(O_RDONLY | O_NONBLOCK | O_CLOEXEC | O_NOFOLLOW)
        Creds->>Creds: fstat: euid match, mode 0100600, nlink == 1, size <= 1 MiB
        Creds->>Creds: parse strict v1 JSON, exact keys, matching socket and agent
        Creds-->>Client: Authorization: Bearer <token> header (or fail Invalid)
    end

    Client->>Sock: lstat(socket): verify owner euid and mode 0140000 (no group/other bits)
    Client->>Sock: connect + unix_peer().uid() == euid
    Client->>Sock: GET /v1/capabilities HTTP/1.1 (anonymous, Connection: close)
    Sock-->>Client: 200 OK { protocol: "0.1", priming: "0.6-draft", calls: [...] }
    Client->>Client: verify protocol, priming version, and advertised call

    alt Operation is not capabilities
        Client->>Sock: new connection + peer UID check
        Client->>Sock: <METHOD> <PATH> HTTP/1.1 + Memory-Agent + Authorization + Content-Length
        Sock-->>Client: HTTP/1.1 status + Content-Length JSON (or 204 empty)
        Client->>Client: validate HTTP framing, status, UUIDs, and record.mind == agent
        Client-->>Caller: typed Memory / Saved / Page / Priming (or Rejection / Invalid)
    end
```

Security invariants enforced at the client boundary:

- Credential files are validated on the open file descriptor before connecting, so invalid or world-readable files fail before any socket bytes are sent.
- Capability discovery never sends a bearer token.
- Response framing rejects `Transfer-Encoding`, duplicate `Content-Length`, non-JSON content types on non-204 responses, payloads above 8 MiB, and idle reads or writes exceeding 3 seconds per poll.
- Typed reads (`read`, `edit`, `patch`, `pin`, `list`) reject responses whose returned `id` or `mind` disagrees with the request.

## Local Unix socket and future remote transport seam

Today `client.blood` couples `Client` to a local owner-only Unix socket inside the private `send(c: Client, wire: str)` helper. All higher-level modules (`curation.blood`, `priming.blood`, and the typed methods on `Client`) depend only on `Client.exchange()` and `request<T>()`, never on socket file descriptors.

```mermaid
flowchart TB
    API["Typed SDK methods\n(remember, read, edit, patch, list,\npin, forget, prime_with, export, import)"]
    EX["Client.exchange(method, path, body)\n- route-to-operation mapping\n- credential resolution\n- capability negotiation"]
    HTTP["HTTP/1.1 framing and validation\n(response(), Content-Length, JSON)"]

    API --> EX
    EX --> HTTP

    subgraph transport["Transport seam (current send() boundary)"]
        direction LR
        LOCAL["Current: Local UnixSocket transport\n- lstat(socket) owner-only mode (no group/other bits)\n- unix_connect_nonblocking + peer UID\n- poll(3000 ms) + 8 MiB cap"]
        REMOTE["Future: Remote NAS / network transport\n- TLS client/server authentication\n- remote endpoint + scoped bearer\n- same Memory 0.1 + Priming 0.6-draft contract"]
    end

    HTTP --> LOCAL
    HTTP -. "planned seam" .-> REMOTE
    LOCAL --> MEMD_LOCAL["Local memd daemon"]
    REMOTE -. "over network" .-> MEMD_REMOTE["Remote memd daemon (NAS)"]
```

Keeping storage out of `memlib` keeps the protocol layer independent of the socket. Adding remote NAS transport will introduce a `Transport` abstraction beneath `Client.exchange()` and lift the current absolute-Unix-socket path checks in `client.blood` (`connect`) and `credentials.blood` (`with_credentials` and `select_grant`), while keeping every typed struct, capability check, and error type unchanged.
