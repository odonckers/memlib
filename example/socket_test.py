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


def phase3(call):
    old = call("remember-kind", "skill", "Use the blue kettle.")["id"]
    reason = "The blue kettle broke."
    replacement = call("supersede", old, "Use the green kettle.", reason)
    new, note = replacement["id"], replacement["change_note_id"]
    assert len({old, new, note}) == 3 and replacement["superseded_id"] == old
    previous = call("read", old)
    assert previous["status"] == "superseded" and previous["superseded_by"] == new
    memory = call("read", new)
    assert memory["id"] == replacement["memory"]["id"] and memory["supersedes"] == old
    assert memory["content"] == replacement["memory"]["content"] == "Use the green kettle."
    change = call("read", note)
    assert change["id"] == replacement["change_note"]["id"] and change["change_note"]
    assert change["change_reason"] == reason
    call("supersede", new, "Foreign edit", reason, agent="chief", error="not_found")

    used = call("use", new, "succeeded")
    assert used["use_count"] == memory["use_count"] + 1
    assert used["success_count"] == memory["success_count"] + 1
    status, body = call("exchange", "GET", f"/v1/memories/{new}?include_weights=true", "")
    assert status == 200 and json.loads(body)["use_count"] == used["use_count"]
    call("use", new, "used", agent="chief", error="not_found")

    trigger = "brew oolong"
    status, body = call("exchange", "POST", "/v1/memories", json.dumps({
        "kind": "skill", "content": "Warm the teapot.", "trigger": [trigger],
        "cues": {"who": ["Alice"]},
    }))
    assert status == 201
    skill = json.loads(body)["id"]
    fired = call("triggers", trigger)["fired"]
    assert any(record["id"] == skill and record["trigger"] == [trigger]
               and record["cues"]["who"] == ["Alice"] for record in fired)
    assert call("triggers", trigger, agent="chief")["fired"] == []

    goals = ["Serve green kettle tea", "Warm the teapot"]
    assert call("working-self", json.dumps(goals)) == dict(agent="scout", goals=goals)
    status, body = call("exchange", "GET", "/v1/working-self", "")
    assert status == 200 and json.loads(body) == dict(agent="scout", goals=goals)
    assert call("working-self", "[]", agent="chief") == dict(agent="chief", goals=[])
    assert call("working-self", "[]") == dict(agent="scout", goals=[])

    assert call("pin", skill)["pinned"]
    dream = call("dream")
    for key in ("faded_ids", "consolidated_ids"):
        assert isinstance(dream[key], list) and all(isinstance(mid, str) for mid in dream[key])
    for key in ("skipped_protected", "active_day"):
        assert type(dream[key]) is int and dream[key] >= 0
    assert skill not in dream["faded_ids"] and call("read", skill)["status"] == "active"

    new_trigger = ["brew jasmine"]
    overridden = call("supersede", skill, "Warm a cup.", "Use a cup instead.",
                      json.dumps(new_trigger))
    assert overridden["memory"]["trigger"] == new_trigger
    assert call("read", overridden["id"])["trigger"] == new_trigger
    inherited = call("supersede", overridden["id"], "Warm the cups first.", "New tea service.")
    assert inherited["memory"]["trigger"] == new_trigger
    assert inherited["id"] in {m["id"] for m in call("triggers", new_trigger[0])["fired"]}
    print("Phase 3 live calls passed")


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
        if args[0] == "exchange":
            status, body = p.stdout.split("\n", 1)
            return int(status), body
        return json.loads(p.stdout)

    grant(tokens)
    env = dict(MEMD_TEST_HOME=root, HOME=root, XDG_RUNTIME_DIR=root, BOTD_MEM_ACCESS_FILE=policy)

    @contextmanager
    def running():
        service = subprocess.Popen([server, "serve"], env=env, umask=0o077)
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
            if service.poll() is None:
                service.terminate()
                try:
                    service.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    service.kill()
                    service.wait(timeout=5)
            else:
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

        payload = {"cited": ["abc"], "turn": 42, "context": {"seen": True}}
        cues = {"who": ["Alice"], "where": ["orchard"], "task": ["harvest"],
                "entities": ["apples"], "topic": ["gardening"]}
        ep_id = call("create", json.dumps(payload), json.dumps(cues))["id"]
        ep = call("read", ep_id)
        assert ep["kind"] == "episode" and ep["content"] == "Orchard harvest"
        assert ep["channel_id"] == "01938a6e-7c2b-7f3d-9e41-2a5b6c7d8e9f"
        assert ep["subject_ids"] == ["01938a6e-7c2b-7f3d-9e41-2a5b6c7d8e90"]
        assert ep["valid_to"] == "2035-01-01T00:00:00Z"
        assert ep["source_type"] == "conversation" and ep["payload"] == payload
        assert ep["cues"] == cues
        assert [m["id"] for m in call("list-kind", "episode")["memories"]] == [ep_id]

        cleared = call("clear", ep_id)
        assert cleared["kind"] == "fact" and cleared["valid_to"] is None and cleared["subject_ids"] == []
        assert call("list-kind", "episode")["memories"] == []
        assert call("read", mid) == baseline

        extra_ids = [ep_id]
        for kind in ("intent", "skill", "trait", "narrative", "belief"):
            kid = call("remember-kind", kind, f"typed {kind} record")["id"]
            rec = call("read", kid)
            assert rec["kind"] == kind and rec["content"] == f"typed {kind} record"
            assert [m["id"] for m in call("list-kind", kind)["memories"]] == [kid]
            extra_ids.append(kid)

        archive = {"files": []}
        if "export" in calls:
            archive = call("export")
            assert len(archive["files"]) == 1 + len(extra_ids)
        else:
            call("export", error="unsupported")

        if "import" in calls:
            assert call("import", json.dumps(archive)) == {
                "imported": len(archive["files"]), "refused": []}
        else:
            call("import", json.dumps(archive), error="unsupported")
            assert call("read", mid) == baseline

        for xid in extra_ids:
            assert call("forget", xid) is None

        phase3(call)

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
            reader.wait(timeout=5)
            raise
    try:
        with running():
            rotate("ef" * 32)
            after = call("edit", mid, "reopened")
            output, _ = reader.communicate("", timeout=5)
            assert reader.returncode == 0 and before["content"] == text
            assert json.loads(output) == after and after["content"] == "reopened"
    finally:
        if reader.poll() is None:
            reader.kill()
            reader.wait(timeout=5)
        for stream in (reader.stdin, reader.stdout):
            if stream:
                stream.close()


    # Exercise opt-in TCP transport against the same memd binary (capabilities, CRUD,
    # rotating endpoint-bound credentials, revocation, and unreachable port fail-closed).
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe_port:
        probe_port.bind(("127.0.0.1", 0))
        tcp_port = probe_port.getsockname()[1]
    tcp_endpoint = f"tcp://127.0.0.1:{tcp_port}"
    tcp_creds = root / "tcp-credentials.json"

    def rotate_tcp(token):
        tokens["scout"] = token
        grant(tokens)
        entries = [dict(agent=name, token=value) for name, value in tokens.items()]
        with tempfile.NamedTemporaryFile("w", dir=root, delete=False) as out:
            json.dump(dict(version=1, endpoint=tcp_endpoint, tokens=entries), out)
        os.chmod(out.name, 0o600)
        os.replace(out.name, tcp_creds)

    def call_tcp(*args, agent="scout", error=None, use_creds=False, anon=False):
        run_env = {}
        if use_creds:
            run_env["BOTD_MEM_SOCKET_CREDENTIALS"] = str(tcp_creds)
        elif not anon:
            run_env["MEMLIB_TEST_TOKEN"] = tokens[agent]
        p = subprocess.run([client, tcp_endpoint, agent, *args], capture_output=True,
                           env=run_env, timeout=5, text=True)
        if error:
            assert p.returncode == 2 and p.stderr.startswith(error + ":"), p
            assert not p.stdout
            return
        assert p.returncode == 0, p
        return json.loads(p.stdout)

    # Unreachable closed TCP port fails closed before starting listener
    closed = subprocess.run([client, tcp_endpoint, "scout", "capabilities"],
                            capture_output=True, env={}, timeout=5, text=True)
    assert closed.returncode == 1, closed

    rotate_tcp("11" * 32)
    tcp_service = subprocess.Popen([server, "serve", "--listen", f"127.0.0.1:{tcp_port}"], env=env, umask=0o077)
    try:
        for _ in range(200):
            assert tcp_service.poll() is None
            try:
                with socket.create_connection(("127.0.0.1", tcp_port), timeout=0.2):
                    break
            except OSError:
                time.sleep(.02)
        else:
            raise TimeoutError(tcp_endpoint)
        assert call_tcp("capabilities", anon=True)["server"]["name"] == "memd"
        anon_write = subprocess.run([client, tcp_endpoint, "scout", "remember", "blocked"],
                                    capture_output=True, env={}, timeout=5, text=True)
        assert anon_write.returncode == 1, anon_write
        tcp_id = call_tcp("remember-kind", "intent", "tcp orchard note", use_creds=True)["id"]
        assert call_tcp("read", tcp_id, use_creds=True)["kind"] == "intent"
        rotate_tcp("22" * 32)
        assert call_tcp("read", tcp_id, use_creds=True)["id"] == tcp_id
        grant(["chief"])
        call_tcp("read", tcp_id, error="forbidden", use_creds=True)
        grant(tokens)
        assert call_tcp("forget", tcp_id, use_creds=True) is None
    finally:
        if tcp_service.poll() is None:
            tcp_service.terminate()
            try:
                tcp_service.wait(timeout=5)
            except subprocess.TimeoutExpired:
                tcp_service.kill()
                tcp_service.wait(timeout=5)
        else:
            tcp_service.wait(timeout=5)


def short_tmp():
    return "/private/tmp" if Path("/private/tmp").is_dir() else "/tmp"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="memlib-", dir=short_tmp()) as home:
        exercise(*sys.argv[1:], Path(home).resolve())
