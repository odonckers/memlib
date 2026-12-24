"""Run a built standalone client against a real, scoped server."""
import hashlib
import json
import os
from pathlib import Path
import select
import socket
import subprocess
from contextlib import contextmanager
import sys
import tempfile
import time
import uuid


def exercise(client, server, root):
    policy = root / "access.json"
    sock = root / "botd-mem/memory.sock"
    tokens = {"scout": "ab" * 32, "chief": "cd" * 32}

    credentials = root / "credentials.json"

    def rotate(token):
        tokens["scout"] = token
        grant(tokens)
        entries = [dict(agent=name, token=value) for name, value in tokens.items()]
        with tempfile.NamedTemporaryFile("w", dir=root, delete=False) as out:
            json.dump(dict(version=1, socket=str(sock), tokens=entries), out)
        os.replace(out.name, credentials)

    def grant(agents):
        grants = [
            dict(agent=name, token_sha256=hashlib.sha256(tokens[name].encode()).hexdigest(),
                 calls=["remember", "read", "edit", "list", "forget", "pin", "export", "import",
                        "prime_with_person"],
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

    @contextmanager
    def running():
        with subprocess.Popen([server, "serve"], env=env, umask=0o077) as service:
            try:
                for _ in range(200):
                    assert service.poll() is None
                    try:
                        with socket.socket(socket.AF_UNIX) as probe:
                            probe.connect(str(sock))
                        break
                    except (FileNotFoundError, ConnectionRefusedError):
                        time.sleep(.02)
                else:
                    raise TimeoutError(sock)
                yield
            finally:
                service.terminate()
                service.wait(timeout=5)

    with running():
        bad = subprocess.run([client, sock, "scout", "exchange", "GET",
                              "/v1/memories\r\nX: bad", ""], timeout=5, capture_output=True)
        assert bad.returncode == 1 and b"framing" in bad.stderr
        caps = call("capabilities")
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
        prime = call("prime", "orchard")
        assert "oiled" in prime["cued"]["text"]
        item = prime["cued"]["items"][0]
        assert item["id"] == mid and item["tokens"] > 0 and item["ref"]
        assert item["source"]["mind"]["id"] == "scout"
        cached = call("cached", "orchard", prime["standing"]["hash"])
        assert cached["standing"]["unchanged"] and cached["left_out"]["cued"] == 1
        assert not cached["cued"]["items"] and cached["context_hash"] != prime["context_hash"]
        assert cached["decision_id"] != prime["decision_id"]
        grant(["chief"])
        call("read", mid, error="forbidden")
        call("edit", mid, "denied", error="forbidden")
        grant(tokens)
        assert call("read", mid) == edit

        calls = caps["calls"]
        if "pin" in calls:
            assert call("pin", mid)["pinned"]
            unpinned = call("unpin", mid)
            assert not unpinned["pinned"]
            # Pinning can advance updated_at even after the flag is restored.
            baseline = call("read", mid)
            assert baseline == unpinned == {**edit, "updated_at": unpinned["updated_at"]}
        else:
            call("pin", mid, error="unsupported")
            call("unpin", mid, error="unsupported")
            baseline = edit
            assert call("read", mid) == baseline

        # Memory 0.1 advertises remember without listing supported kinds.
        # Only the pinned botd-mem reference accepts this full episode.
        payload = {"cited": ["abc"], "turn": 42, "context": {"seen": True}}
        episode = None
        if caps["server"]["name"] == "botd-mem":
            episode = call("create", json.dumps(payload))["id"]
            saved = call("read", episode)
            assert saved["payload"] == payload and saved["source_type"] == "conversation"
            assert saved["channel_id"] == "01938a6e-7c2b-7f3d-9e41-2a5b6c7d8e9f"
            assert saved["subject_ids"] == ["01938a6e-7c2b-7f3d-9e41-2a5b6c7d8e90"]
            assert saved["valid_to"].startswith("2035-01-01")
            cleared = call("clear", episode)
            assert cleared["kind"] == "fact" and cleared["valid_to"] is None
            assert cleared["subject_ids"] == [] and cleared["channel_id"] == saved["channel_id"]
            call("create", '{"invalid":null}', error="bad_request")
        else:
            call("create", json.dumps(payload), error="unsupported")
            call("clear", mid, error="unsupported")
            assert call("read", mid) == baseline

        archive = {"files": []}
        if "export" in calls:
            archive = call("export")
            assert len(archive["files"]) == (2 if episode else 1)
        else:
            call("export", error="unsupported")

        if "import" in calls:
            assert call("import", json.dumps(archive)) == {
                "imported": len(archive["files"]), "refused": []}
            if episode:
                assert call("read", episode)["payload"] == payload
        else:
            call("import", json.dumps(archive), error="unsupported")
            assert call("read", mid) == baseline

    # Keep one client alive across a restart and replace both grants atomically.
    rotate("de" * 32)
    with running():
        reader = subprocess.Popen([client, sock, "scout", "reconnect", mid],
                                  env={"BOTD_MEM_SOCKET_CREDENTIALS": credentials},
                                  stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        try:
            assert select.select([reader.stdout], [], [], 5)[0]
            before = json.loads(reader.stdout.readline())
        except BaseException:
            reader.kill()
            reader.wait()
            raise
    try:
        with running():
            rotate("ef" * 32)
            after = call("edit", mid, "reopened")
            output, _ = reader.communicate("", timeout=5)
            assert reader.returncode == 0 and before["content"] == text
            assert json.loads(output) == after and after["content"] == "reopened"
    finally:
        reader.kill()
        reader.wait()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as home:
        exercise(*sys.argv[1:], Path(home))
