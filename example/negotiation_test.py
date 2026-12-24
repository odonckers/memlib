"""Observe the first bytes sent to an incompatible local peer."""
import json
from pathlib import Path
import socket
import subprocess
import sys
import tempfile


def check(client, path, reply, data_reply=None, args=("remember", "private")):
    with socket.socket(socket.AF_UNIX) as listener:
        listener.bind(str(path))
        path.chmod(0o600)
        listener.listen()
        listener.settimeout(3)
        with subprocess.Popen([client, path, "scout", *args],
                              env={"MEMLIB_TEST_TOKEN": "ab"*32},
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
            with listener.accept()[0] as conn:
                conn.settimeout(3)
                request = b""
                while b"\r\n\r\n" not in request:
                    chunk = conn.recv(4096)
                    assert chunk
                    request += chunk
                assert request == (b"GET /v1/capabilities HTTP/1.1\r\nHost: localhost\r\n"
                                   b"Connection: close\r\n\r\n")
                conn.sendall(reply)
            if data_reply:
                with listener.accept()[0] as conn:
                    conn.settimeout(3)
                    assert b"/v1/memories" in conn.recv(4096)
                    conn.sendall(data_reply)
            stdout, stderr = proc.communicate(timeout=3)
            assert proc.returncode and not stdout and b"private" not in stderr
    path.unlink()


def frame(data, status=200, extra=b""):
    return (f"HTTP/1.1 {status} OK\r\nContent-Type: application/json\r\n"
            f"Content-Length: {len(data)}\r\n").encode() + extra + b"\r\n" + data


with tempfile.TemporaryDirectory() as home:
    dest = Path(home) / "memory.sock"
    valid = dict(protocol="0.1", priming="0.6-draft", calls=["remember", "read", "edit", "list"],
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
    record = dict(id=uid, mind="scout", kind="fact", content="private")
    for change in (dict(id=uid[:-1]+"0"), dict(mind="chief")):
        bad = frame(json.dumps(record | change).encode())
        for args in (("read", uid), ("edit", uid, "private")):
            check(sys.argv[1], dest, frame(good), bad, args)
    page = dict(memories=[record | dict(mind="chief")], next=None)
    check(sys.argv[1], dest, frame(good), frame(json.dumps(page).encode()), ("recall", "private"))
    created = frame(json.dumps({"id": uid}).encode(), 201)
    for old, new in [(b"application/json", b"text/plain"), (b"201", b"0201"),
                     (b"Content-Type", b" Content-Type"), (b"Length: ", b"Length: +"),
                     (b"\r\nContent-Type", b"\nContent-Type"),
                     (b"Content-Type", b"Transfer-Encoding : chunked\r\nContent-Type"),
                     (b"Content-Type", b"colonless\r\nContent-Type"),
                     (b"Content-Type", b"Transfer-Encoding: chunked\r\nContent-Type"),
                     (b"Content-Type", b"bad header\r\nContent-Type")]:
        check(sys.argv[1], dest, frame(good), created.replace(old, new, 1))
