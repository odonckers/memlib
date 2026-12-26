"""Use memd's pinned replay helpers and two real owner sockets."""
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import sys
import tempfile

from replay import exchange, policy, start

probe, blood, rust = sys.argv[1:]
token = "ab" * 32
agent = "scout"
route = "/v1/memories"


with tempfile.TemporaryDirectory() as tmp:
    home = Path(tmp).resolve()
    minds = home / ".local/share/botd-mem/minds"
    policy(home, agent, ["remember", "read", "edit", "pin", "list"], token)

    def local(*args):
        return subprocess.check_output([probe, minds, agent, *args], text=True).strip()

    def request(method, path, expected=200, **fields):
        code, data = exchange(None, sock, agent, token, method, path,
                              json.dumps(fields) if fields else "")
        assert code == expected, (code, data)
        return data

    with ExitStack() as stack:
        sock = start(stack, blood, home)
        mid = request("POST", route, 201, kind="fact", content="first")["id"]
        path = route + "/" + mid
        before = request("GET", path)
    assert json.loads(local("read", mid)) == before
    local("pin", mid, "true")
    body = "# revision\n+++\ncafé\n"
    after = json.loads(local("edit", mid, body))
    second = local("remember", "another")
    for server in (blood, rust):
        with ExitStack() as stack:
            sock = start(stack, server, home)
            if server == rust:
                assert subprocess.run([probe, minds, agent, "list"]).returncode == 1
            row = request("GET", path)
            assert row["content"] == body and row["id"] == mid and row["pinned"]
            if server == blood:
                assert row == after
            assert request("GET", route + "/" + second)["content"] == "another"
            assert [r["id"] for r in request("GET", route)["memories"]] == [second, mid]
    local("forget", mid)
    with ExitStack() as stack:
        sock = start(stack, rust, home)
        request("GET", path, 404)
    print("Blood and Rust reattachment passed")
