"""Verify negotiation, authorization and framing over Unix sockets and TCP."""
from contextlib import contextmanager
import json
from pathlib import Path
import select
import socket
import subprocess
import sys
import tempfile
import time


TOKEN = "ab"*32
DISCOVERY = (b"GET /v1/capabilities HTTP/1.1\r\nHost: localhost\r\n"
             b"Connection: close\r\n\r\n")
CUE_DEFAULTS = {"who": [], "where": [], "task": [], "entities": [], "topic": []}
MEMORY_DEFAULTS = dict(status="active", salience=0.0, stability=1.0, last_reviewed_day=0,
                       use_count=0, gist=None, supersedes=None, superseded_by=None,
                       change_reason=None, change_note=False, trigger=[], success_count=0,
                       failure_count=0, derived_from=[], audience_id=None, cues=CUE_DEFAULTS)


@contextmanager
def endpoint(path):
    with socket.socket(socket.AF_UNIX if path is not None else socket.AF_INET) as listener:
        if path is None:
            host = "127.0.0.1"
            listener.bind((host, 0))
            target = f"tcp://{host}:{listener.getsockname()[1]}"
        else:
            listener.bind(str(path))
            path.chmod(0o600)
            target = str(path)
        listener.listen()
        listener.settimeout(5)
        try:
            yield listener, target
        finally:
            if path is not None:
                path.unlink()


def read_head(conn):
    conn.settimeout(5)
    wire = b""
    while b"\r\n\r\n" not in wire:
        chunk = conn.recv(4096)
        assert chunk
        wire += chunk
    return wire


def check(client, path, reply, data_reply=None, args=("remember", "private"),
          expected=None, invalid=False, auth="token", request=None, error=None):
    with endpoint(path) as (listener, target), tempfile.TemporaryDirectory() as home:
        env = {}
        if auth == "token":
            env["MEMLIB_TEST_TOKEN"] = TOKEN
        if auth == "endpoint":
            creds = Path(home) / "credentials.json"
            creds.write_text(json.dumps(dict(version=1, endpoint=target,
                                             tokens=[dict(agent="scout", token=TOKEN)])))
            creds.chmod(0o600)
            env["BOTD_MEM_SOCKET_CREDENTIALS"] = str(creds)
        proc = subprocess.Popen([client, target, "scout", *args], env=env,
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        try:
            with listener.accept()[0] as conn:
                assert read_head(conn) == DISCOVERY
                conn.sendall(reply)
            if data_reply is not None:
                with listener.accept()[0] as conn:
                    head, body = read_head(conn).split(b"\r\n\r\n", 1)
                    length = int(head.split(b"Content-Length: ")[1])
                    while len(body) < length:
                        chunk = conn.recv(4096)
                        assert chunk
                        body += chunk
                    assert b"Memory-Agent: scout" in head
                    assert b"Authorization: Bearer " + TOKEN.encode() in head
                    if args[0] == "page":
                        assert head.startswith(b"GET /v1/memories?limit=1&q=a%26b&kind=fact&cursor=a%2Bb%3D HTTP/1.1")
                    if args[0] == "remember":
                        assert json.loads(body) == {"kind": "fact", "content": "private"}
                    if request is not None:
                        route, payload = request
                        assert head.split(b"\r\n", 1)[0] == f"POST {route} HTTP/1.1".encode()
                        assert len(body) == length and json.loads(body) == payload
                    conn.sendall(data_reply)
            stdout, stderr = proc.communicate(timeout=3)
            assert not select.select([listener], [], [], 0)[0], "unexpected retry"
            if expected is not None:
                assert proc.returncode == 0 and not stderr and json.loads(stdout) == expected
            else:
                assert proc.returncode in (1, 2) and not stdout and b"private" not in stderr
                if invalid:
                    assert proc.returncode == 1 and b"framing" in stderr, stderr
                if error:
                    assert proc.returncode == 2 and stderr.startswith(error.encode() + b":"), stderr
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            for stream in (proc.stdout, proc.stderr):
                if stream:
                    stream.close()


def frame(data, status=200, extra=b""):
    return (f"HTTP/1.1 {status} OK\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(data)}\r\n").encode() + extra + b"\r\n" + data


def phase3(client, dest, caps, record):
    uid = record["id"]
    replacement_id = uid[:-1] + "0"
    note_id = uid[:-1] + "1"
    content, reason = 'New "tea" — café', "Changed taste\n"
    replacement = record | dict(id=replacement_id, content=content, supersedes=uid)
    note = record | dict(id=note_id, change_note=True, change_reason=reason)
    superseded = dict(id=replacement_id, superseded_id=uid, change_note_id=note_id,
                      memory=replacement, change_note=note)
    skill = record | dict(kind="skill", trigger=["tea break"], success_count=2,
                          cues={"who": ["Alice"], "where": ["kitchen"]})
    projected_skill = MEMORY_DEFAULTS | skill | dict(cues=CUE_DEFAULTS | skill["cues"])
    used = record | dict(use_count=3, success_count=1, salience=0.5, stability=2.5)
    dream = dict(faded_ids=[uid], consolidated_ids=[replacement_id],
                 skipped_protected=1, active_day=7)
    goals = ["brew tea", 'buy "cake"']
    working = dict(agent="scout", goals=goals)

    operations = [
        ("edit", ("supersede", uid, content, reason), f"/v1/memories/{uid}/supersede",
         dict(content=content, reason=reason), 201, superseded,
         superseded | dict(memory=MEMORY_DEFAULTS | replacement, change_note=MEMORY_DEFAULTS | note)),
        ("edit", ("use", uid, "succeeded"), f"/v1/memories/{uid}/use",
         dict(outcome="succeeded"), 200, used, MEMORY_DEFAULTS | used),
        ("prime", ("triggers", 'take a "tea break"'), "/v1/triggers",
         dict(situation='take a "tea break"'), 200, dict(fired=[skill]), dict(fired=[projected_skill])),
        ("edit", ("dream",), "/v1/dream", {}, 200, dream, dream),
        ("edit", ("working-self", json.dumps(goals)), "/v1/working-self",
         dict(goals=goals), 200, working, working),
    ]
    hello = frame(json.dumps(caps).encode())
    for operation, args, route, payload, status, reply, expected in operations:
        check(client, dest, hello, frame(json.dumps(reply).encode(), status), args,
              expected=expected, request=(route, payload))
        partial = caps | dict(calls=[name for name in caps["calls"] if name != operation])
        check(client, dest, frame(json.dumps(partial).encode()), args=args, error="unsupported")
        wrong_status = 200 if status == 201 else 201
        check(client, dest, hello, frame(json.dumps(reply).encode(), wrong_status), args,
              request=(route, payload))

    invalid_replies = [
        (0, superseded | dict(memory=replacement | dict(mind="chief"))),
        (0, superseded | dict(change_note=note | dict(mind="chief"))),
        (0, superseded | dict(superseded_id=note_id)),
        (0, superseded | dict(memory=replacement | dict(id=uid))),
        (0, superseded | dict(change_note=note | dict(id=uid))),
        (1, used | dict(mind="chief")),
        (1, used | dict(id=replacement_id)),
        (2, dict(fired=[skill, skill | dict(mind="chief")])),
        (4, working | dict(agent="chief")),
    ]
    for index, reply in invalid_replies:
        _, args, route, payload, status, _, _ = operations[index]
        check(client, dest, hello, frame(json.dumps(reply).encode(), status), args,
              invalid=True, request=(route, payload))
    _, args, route, payload, status, _, _ = operations[0]
    for change in (dict(id="bad", memory=replacement | dict(id="bad")),
                   dict(superseded_id="bad"),
                   dict(change_note_id="bad", change_note=note | dict(id="bad"))):
        reply = superseded | change
        check(client, dest, hello, frame(json.dumps(reply).encode(), status), args,
              request=(route, payload))


short_tmp = "/private/tmp" if Path("/private/tmp").is_dir() else "/tmp"
with tempfile.TemporaryDirectory(prefix="memlib-", dir=short_tmp) as home:
    root = Path(home).resolve()
    dest = root / "memory.sock"
    valid = dict(protocol="0.1", priming="0.6-draft", calls=["remember", "read", "edit", "list", "prime"],
                 server=dict(name="example", version="1"))
    good = json.dumps(valid).encode()
    for change in [dict(protocol="1"), dict(priming="0.6"), dict(calls=[]), dict(priming=None)]:
        check(sys.argv[1], dest, frame(json.dumps(valid | change).encode()))
    for reply in [frame(b"{}"), frame(b"{"), frame(good)[:-1], frame(good, 403),
                  frame(good, extra=b"Content-Length: 2\r\n"), frame(good + b"{}")]:
        check(sys.argv[1], dest, reply)
    for reply in [frame(b"{}", 201), frame(b'{"id":"wrong"}', 201), frame(b"{", 201)]:
        check(sys.argv[1], dest, frame(good), reply)
    uid = "01938a6e-7c2b-7f3d-9e41-2a5b6c7d8e9f"
    record = dict(id=uid, mind="scout", kind="fact", content="private", pinned=False,
                  channel_id=None, subject_ids=[], valid_to=None, source_type="inferred",
                  written_by="agent", recorded_at="2026-01-01T00:00:00Z",
                  updated_at="2026-01-01T00:00:00Z", payload={})
    check(sys.argv[1], dest, frame(good), args=("capabilities",), expected=valid)
    for args in (("read", uid), ("edit", uid, "private")):
        check(sys.argv[1], dest, frame(good), frame(json.dumps(record).encode()), args,
              expected=MEMORY_DEFAULTS | record)
        for change in (dict(id=uid[:-1]+"0"), dict(mind="chief")):
            bad = frame(json.dumps(record | change).encode())
            check(sys.argv[1], dest, frame(good), bad, args, invalid=True)
    for args in (("recall", "private"), ("page", "a&b", "a+b=")):
        page = dict(memories=[record], next=None)
        check(sys.argv[1], dest, frame(good), frame(json.dumps(page).encode()), args,
              expected=dict(memories=[MEMORY_DEFAULTS | record], next=None))
        page["memories"][0] = record | dict(mind="chief")
        check(sys.argv[1], dest, frame(good), frame(json.dumps(page).encode()), args, invalid=True)
    phase3(sys.argv[1], dest, valid, record)
    check(sys.argv[1], dest, frame(good), b"")  # lost write response
    created = frame(json.dumps({"id": uid}).encode(), 201)
    for old, new in [(b"application/json", b"text/plain"), (b"201", b"0201"),
                     (b"Content-Type", b" Content-Type"), (b"Length: ", b"Length: +"),
                     (b"\r\nContent-Type", b"\nContent-Type"),
                     (b"Content-Type", b"Transfer-Encoding : chunked\r\nContent-Type"),
                     (b"Content-Type", b"colonless\r\nContent-Type"),
                     (b"Content-Type", b"Transfer-Encoding: chunked\r\nContent-Type"),
                     (b"Content-Type", b"bad header\r\nContent-Type")]:
        check(sys.argv[1], dest, frame(good), created.replace(old, new, 1))

    # A permissive socket must receive nothing, even an anonymous GET.
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(dest))
        listener.listen()
        dest.chmod(0o666)
        args = [sys.argv[1], dest, "scout", "remember", "private"]
        result = subprocess.run(args, capture_output=True, timeout=5, env={})
        assert result.returncode == 1 and not select.select([listener], [], [], 0)[0]
        dest.chmod(0o600)
        # A private but silent peer must not hang the application.
        proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env={})
        try:
            listener.settimeout(5)
            with listener.accept()[0] as conn:
                conn.settimeout(5)
                assert conn.recv(4096).startswith(b"GET /v1/capabilities")
                stdout, stderr = proc.communicate(timeout=5)
                assert proc.returncode == 1 and not stdout and b"private" not in stderr
        finally:
            if proc.poll() is None:
                proc.kill()
            proc.wait(timeout=5)
            for stream in (proc.stdout, proc.stderr):
                if stream:
                    stream.close()

        # Invalid client documents must fail before any connection.
        path = root / "credentials.json"
        token = "ab"*32
        entry = dict(agent="scout", token=token)
        config = dict(version=1, socket=str(dest), tokens=[entry])

        def reject():
            result = subprocess.run(args, env={"BOTD_MEM_SOCKET_CREDENTIALS": path},
                                    capture_output=True, timeout=5)
            assert result.returncode == 1 and not result.stdout
            assert token.encode() not in result.stderr
            assert not select.select([listener], [], [], 0)[0]

        reject()
        valid_text = json.dumps(config)
        path.write_text(valid_text)
        path.chmod(0o644)
        reject()
        path.chmod(0o600)
        link = path.with_suffix(".link")
        link.hardlink_to(path)
        reject()
        link.unlink()
        path.rename(link)
        path.symlink_to(link)
        reject()
        path.unlink()
        for change in (dict(version=2), dict(extra=True), dict(socket="/wrong"),
                       dict(tokens=[]), dict(tokens=[entry | dict(agent="chief")]),
                       dict(tokens=[entry, entry | dict(token="cd"*32)]),
                       dict(tokens=[entry, entry | dict(agent="chief")]),
                       dict(tokens=[entry | dict(extra=True)])):
            path.write_text(json.dumps(config | change))
            path.chmod(0o600)
            reject()
        for malformed in ("{", '{"version":1,' + valid_text[1:],
                          valid_text.replace('"agent":', '"agent":"scout","agent":'),
                          valid_text + " " * 1048576):
            path.write_text(malformed)
            reject()

client = sys.argv[1]
phase3(client, None, valid, record)
check(client, None, frame(good), args=("capabilities",), expected=valid, auth=None)
check(client, None, frame(good), created, expected={"id": uid})
check(client, None, frame(good), created, expected={"id": uid}, auth="endpoint")
check(client, None, frame(good), created[:-1], invalid=True)

with endpoint(None) as (listener, target):
    args = [client, target, "scout", "remember", "private"]
    result = subprocess.run(args, env={}, capture_output=True, timeout=5)
    assert result.returncode == 1 and not result.stdout and b"framing" in result.stderr
    assert not select.select([listener], [], [], 0)[0], "anonymous protected call dialed TCP"

    with tempfile.TemporaryDirectory() as home:
        creds = Path(home) / "credentials.json"
        creds.write_text(json.dumps(dict(version=1, endpoint="tcp://127.0.0.2:80",
                                         tokens=[dict(agent="scout", token=TOKEN)])))
        creds.chmod(0o600)
        result = subprocess.run(args, env={"BOTD_MEM_SOCKET_CREDENTIALS": str(creds)},
                                capture_output=True, timeout=5)
        assert result.returncode == 1 and not result.stdout and TOKEN.encode() not in result.stderr
        assert not select.select([listener], [], [], 0)[0], "mismatched credentials dialed TCP"

# Reserve a port without listening, so connect fails and no other process can take it.
with socket.socket(socket.AF_INET) as bound:
    bound.bind(("127.0.0.1", 0))
    target = f"tcp://127.0.0.1:{bound.getsockname()[1]}"
    result = subprocess.run([client, target, "scout", "capabilities"], env={},
                            capture_output=True, timeout=4.5)
    assert result.returncode == 1 and not result.stdout and (
        b"I/O failed" in result.stderr or b"timed out" in result.stderr
    )

with endpoint(None) as (listener, target):
    with subprocess.Popen([client, target, "scout", "capabilities"], env={},
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        try:
            with listener.accept()[0] as conn:
                assert read_head(conn) == DISCOVERY
                start = time.monotonic()
                # Keep poll readable throughout the budget without finishing the frame or sending EOF.
                for byte in frame(good):
                    elapsed = time.monotonic() - start
                    assert elapsed < 3.75, "TCP receive deadline reset on a partial reply"
                    conn.sendall(bytes([byte]))
                    if select.select([conn], [], [], 0.25)[0]:
                        assert conn.recv(1) == b""
                        break
                stdout, stderr = proc.communicate(timeout=1)
                assert 2.5 <= time.monotonic() - start < 3.75
                assert proc.returncode == 1 and not stdout and b"timed out" in stderr
        finally:
            if proc.poll() is None:
                proc.kill()
