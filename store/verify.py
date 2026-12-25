"""Run against the compiled probe in an isolated local directory."""
import json
from pathlib import Path
import resource
import signal
import subprocess
import sys
import tempfile


def interrupt():
    resource.setrlimit(resource.RLIMIT_FSIZE, (512, 512))
    signal.signal(signal.SIGXFSZ, signal.SIG_DFL)


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp).resolve()
    minds = root / "minds"

    def call(*args, mind="scout", path=minds, status=0, **kwargs):
        result = subprocess.run([sys.argv[1], path, mind, *args], capture_output=True, **kwargs)
        assert result.returncode == status, (args[0], result.returncode, result.stderr)
        return result.stdout.strip().decode()

    alias = root / "alias"
    alias.symlink_to(root)
    call("list", path=alias / "minds", status=1)
    assert not minds.exists()
    for invalid in ("../escape", "person", "", "A"):
        call("list", mind=invalid, status=1)
    assert not (root / "escape").exists()
    with subprocess.Popen([sys.argv[1], minds, "scout", "hold"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE) as owner:
        assert owner.stdout.readline() == b"ready\n"
        try:
            call("list", status=1)
        finally:
            owner.communicate(timeout=5)
        assert owner.returncode == 0
    minds.chmod(0o755)
    call("list", status=1)
    minds.chmod(0o700)
    link = minds / "alias"
    link.symlink_to(root)
    call("list", mind="alias", status=1)
    mid = call("remember", "first")
    folder = minds / "scout"
    file = folder / (mid + ".md")
    assert file.stat().st_mode == 0o100600
    assert folder.stat().st_mode == minds.stat().st_mode == 0o40700
    call("read", mid, mind="other", status=3)
    call("read", "../escape", status=1)
    call("edit", mid, "", status=1)
    call("pin", mid, "true")
    text = '# line\n+++\n"café"\n'
    call("edit", mid, text)
    row = json.loads(call("read", mid))
    assert row["content"] == text and row["pinned"] and row["id"] == mid
    assert json.loads(call("list")) == [row]
    original = file.read_bytes()
    call("edit", mid, "x" * 10000, preexec_fn=interrupt, status=-signal.SIGXFSZ)
    assert file.read_bytes() == original and json.loads(call("list")) == [row]
    raw = folder / "copy-\udcff.md"
    raw.write_bytes(original)
    raw.chmod(0o600)
    before = set(folder.iterdir())
    for operation in (("forget", mid), ("pin", mid, "false"), ("edit", mid, "changed"),
                      ("remember", "another")):
        call(*operation, status=1)
        assert file.read_bytes() == raw.read_bytes() == original
        assert set(folder.iterdir()) == before
        assert not (folder / "forgotten").exists()
        assert json.loads(call("read", mid)) == row
    raw.unlink()
    copy = folder / "copy.MD"
    copy.write_bytes(original)
    copy.chmod(0o600)
    call("forget", mid, status=4)
    copy.write_bytes(b"\xff")
    call("pin", mid, "false", status=1)
    assert file.read_bytes() == original
    copy.unlink()
    copy.hardlink_to(file)
    call("read", mid, status=1)
    copy.unlink()
    file.chmod(0o644)
    call("list", status=1)
    file.chmod(0o600)
    file.rename(copy)
    file.symlink_to(copy)
    call("read", mid, status=1)
    file.unlink()
    copy.rename(file)
    archive = folder / "forgotten"
    archive.symlink_to(root)
    call("forget", mid, status=1)
    archive.unlink()
    archive.mkdir(mode=0o700)
    target = archive / file.name
    target.symlink_to(root / "absent")
    call("forget", mid, status=4)
    assert target.is_symlink() and file.read_bytes() == original
    target.unlink()
    call("forget", mid)
    call("read", mid, status=3)
    assert (folder / "forgotten" / file.name).read_bytes() == original
    note_id = "01938a6e-7c2b-7f3d-9e41-2a5b6c7d8e9f"
    note = folder / (note_id + ".md")
    header = (f'+++\nkind = "fact"\nid = "{note_id}"\n'
              'recorded_at = 2026-01-01T01:00:00.260000001+01:00\n')
    note.write_text(header + "+++\nold\n")
    note.chmod(0o600)
    edited = json.loads(call("edit", note_id, "new"))
    assert edited["written_by"] == "person" and edited["source_type"] == "user_stated"
    assert note.read_text() == header + "+++\nnew\n"
    call("pin", note_id, "true")
    assert note.read_text() == header + "pinned = true\n+++\nnew\n"
    # A pin can grow an implicit header or expand true to false.
    for pin, value in (("", "true"), ("pinned = true\n", "false")):
        prefix = (header + pin + "+++\n").encode()
        full = prefix + b"x" * (1048575 - len(prefix)) + b"\n"
        note.write_bytes(full)
        call("pin", note_id, value, status=1)
        assert note.read_bytes() == full, note.stat().st_size
        assert json.loads(call("list")) == [json.loads(call("read", note_id))]
    note.write_bytes(full[:-2] + b"\n")
    assert not json.loads(call("pin", note_id, "false"))["pinned"]
    assert note.stat().st_size == 1048576
    note.write_bytes(b"\xff")
    assert json.loads(call("list")) == []
    call("read", note_id, status=3)
    call("forget", note_id, status=1)
    assert note.read_bytes() == b"\xff"
    print("native storage checks passed")
