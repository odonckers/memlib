"""Run a built standalone client against a real, scoped server."""
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import uuid


def exercise(client, server, root):
    policy = root / "access.json"
    sock = root / "botd-mem/memory.sock"
    tokens = {"scout": "ab" * 32, "chief": "cd" * 32}

    def grant(agents):
        grants = [
            dict(agent=name, token_sha256=hashlib.sha256(tokens[name].encode()).hexdigest(),
                 calls=["remember", "read", "edit", "list", "forget", "prime_with_person"],
                 expires=int(time.time() * 1000) + 120000)
            for name in agents
        ]
        with tempfile.NamedTemporaryFile("w", dir=root, delete=False) as out:
            json.dump(dict(version=1, grants=grants), out)
        os.replace(out.name, policy)

    def call(*args, agent="scout", error=None):
        p = subprocess.run([client, sock, agent, *args], capture_output=True,
                           env={"MEMLIB_TEST_TOKEN": tokens[agent]}, timeout=5, text=True)
        if error:
            assert p.returncode == 2 and p.stderr.startswith(error + ":"), p
            assert not p.stdout
            return
        assert p.returncode == 0, p
        return json.loads(p.stdout)

    grant(tokens)
    env = dict(MEMD_TEST_HOME=root, HOME=root, XDG_RUNTIME_DIR=root, BOTD_MEM_ACCESS_FILE=policy)
    with subprocess.Popen([server, "serve"], env=env, umask=0o077) as service:
        try:
            for _ in range(200):
                if sock.exists():
                    break
                assert service.poll() is None
                time.sleep(.02)
            bad = subprocess.run([client, sock, "scout", "exchange", "GET",
                                  "/v1/memories\r\nX: bad", ""], timeout=5, capture_output=True)
            assert bad.returncode == 1 and b"framing" in bad.stderr
            caps = call("capabilities", "-")
            assert caps["protocol"] == "0.1" and caps["priming"] == "0.6-draft"
            assert "forget" in caps["calls"] and caps["server"]["version"]
            call("remember", "", error="bad_request")
            mid = call("remember", "The orchard gate sticks.")["id"]
            assert str(uuid.UUID(mid)) == mid
            assert call("recall", "orchard")["memories"][0]["id"] == mid
            original = call("read", mid)
            assert original["source_type"] == "inferred" and original["written_by"] == "agent"
            assert original["payload"] == {} and not original["pinned"]
            assert original["recorded_at"] and original["updated_at"]
            assert call("recall", "orchard")["memories"] == [original]
            other = call("remember", "The orchard fence.")["id"]
            first = call("page", "orchard")
            second = call("page", "orchard", first["next"])
            assert second["next"] is None
            assert {first["memories"][0]["id"], second["memories"][0]["id"]} == {mid, other}
            assert call("forget", other) is None
            call("read", other, error="not_found")
            call("forget", other, error="not_found")
            assert call("recall", "orchard", agent="chief")["memories"] == []
            call("read", mid, agent="chief", error="not_found")
            text = '# Orchard\n\n"oiled" — café\n+++\n'
            edit = call("edit", mid, text)
            assert edit["recorded_at"] == original["recorded_at"]
            assert edit["id"] == mid and edit["mind"] == "scout" and edit["content"] == text
            assert call("read", mid) == edit
            assert call("recall", "oiled")["memories"] == [edit]
            assert call("recall", "sticks")["memories"] == []
            assert "oiled" in call("prime", "orchard")["cued"]["text"]
            grant(["chief"])
            call("read", mid, error="forbidden")
            call("edit", mid, "denied", error="forbidden")
            grant(tokens)
            assert call("read", mid) == edit
        finally:
            service.terminate()
            service.wait(timeout=5)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        exercise(*sys.argv[1:], Path(home))
