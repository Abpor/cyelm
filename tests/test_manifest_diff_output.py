import errno
import json
import os
import stat

import pytest

from cyelm.diffing import diff_manifests, diff_text
from cyelm.manifest import ManifestError, collect_inventory, json_bytes, load_manifest, validate_manifest
from cyelm.output import OutputError, write_private


def valid_manifest(data=None):
    return {
        "schema_version": 1,
        "cyelm_version": "0.1.0.dev0",
        "providers": {"example": {"status": "ok", "data": [] if data is None else data}},
    }


def test_validation_valid_invalid_and_unknown():
    value = valid_manifest()
    assert validate_manifest(value) is value
    with pytest.raises(ManifestError, match="providers"):
        validate_manifest({"schema_version": 1})
    with pytest.raises(ManifestError, match="unknown schema version"):
        validate_manifest({"schema_version": 99, "providers": {}})
    with pytest.raises(ManifestError, match="invalid status"):
        validate_manifest(
            {
                "schema_version": 1,
                "cyelm_version": "0.1.0.dev0",
                "providers": {"x": {"status": "maybe", "data": {}}},
            }
        )


def test_deterministic_inventory_and_sensitive_exclusion(monkeypatch):
    monkeypatch.setenv("EXAMPLE_PRIVATE_VALUE", "must-not-appear")
    providers = {
        "z": lambda: {"status": "ok", "data": ["b", "a"]},
        "a": lambda: {"status": "ok", "data": {}},
    }
    first = json_bytes(collect_inventory(providers=providers))
    second = json_bytes(collect_inventory(providers=providers))
    assert first == second
    decoded = json.loads(first)
    assert "hostname" not in decoded
    assert "generated_at" not in decoded
    assert b"EXAMPLE_PRIVATE_VALUE" not in first
    assert b"must-not-appear" not in first
    assert list(decoded["providers"]) == ["a", "z"]


def test_hostname_is_opt_in(monkeypatch):
    monkeypatch.setattr("cyelm.manifest.socket.gethostname", lambda: "example-host")
    value = collect_inventory([], include_hostname=True, providers={})
    assert value["hostname"] == "example-host"


def test_partial_provider_exception_becomes_failure():
    def broken():
        raise RuntimeError("synthetic failure")

    result = collect_inventory(providers={"broken": broken})
    assert result["providers"]["broken"]["status"] == "failed"


def test_diff_semantics():
    original = valid_manifest(["a"])
    same = valid_manifest(["a"])
    changed = valid_manifest(["a", "b"])
    assert diff_manifests(original, same) == {"different": False, "providers": {}}
    result = diff_manifests(original, changed)
    assert result["different"] is True
    assert result["providers"]["example"]["added"] == ["b"]


def test_output_exclusive_force_and_mode(tmp_path):
    target = tmp_path / "spore.json"
    write_private(target, b"first\n")
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    with pytest.raises(OutputError, match="exists"):
        write_private(target, b"second\n")
    target.chmod(0o644)
    write_private(target, b"second\n", force=True)
    assert target.read_bytes() == b"second\n"
    assert stat.S_IMODE(os.stat(target).st_mode) == 0o600


def test_output_no_force_publish_race_does_not_overwrite(tmp_path, monkeypatch):
    target = tmp_path / "spore.json"
    real_link = os.link

    def create_target_then_link(source, destination):
        target.write_bytes(b"racing writer")
        real_link(source, destination)

    monkeypatch.setattr("cyelm.output.os.link", create_target_then_link)
    with pytest.raises(OutputError, match="output exists"):
        write_private(target, b"replacement")
    assert target.read_bytes() == b"racing writer"
    assert list(tmp_path.iterdir()) == [target]


def test_output_no_force_refuses_dangling_symlink(tmp_path):
    target = tmp_path / "spore.json"
    target.symlink_to(tmp_path / "missing")
    with pytest.raises(OutputError, match="output exists"):
        write_private(target, b"replacement")
    assert target.is_symlink()
    assert list(tmp_path.iterdir()) == [target]


def test_output_link_unsupported_fallback_is_exclusive_and_private(tmp_path, monkeypatch):
    target = tmp_path / "spore.json"
    raced_target = tmp_path / "raced.json"
    content = b"fallback content\n"

    def unsupported_link(source, destination):
        raise OSError(errno.EPERM, "hard links unsupported")

    monkeypatch.setattr("cyelm.output.os.link", unsupported_link)
    write_private(target, content)
    assert target.read_bytes() == content
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
    assert list(tmp_path.iterdir()) == [target]

    with pytest.raises(OutputError, match="output exists"):
        write_private(target, b"replacement")
    assert target.read_bytes() == content

    def race_then_report_unsupported(source, destination):
        destination.write_bytes(b"racing writer")
        raise OSError(errno.EPERM, "hard links unsupported")

    monkeypatch.setattr("cyelm.output.os.link", race_then_report_unsupported)
    with pytest.raises(OutputError, match="output exists"):
        write_private(raced_target, b"replacement")
    assert raced_target.read_bytes() == b"racing writer"
    assert set(tmp_path.iterdir()) == {target, raced_target}


def test_output_link_fallback_failure_removes_partial_and_temporary(tmp_path, monkeypatch):
    target = tmp_path / "spore.json"
    real_fsync = os.fsync
    fsync_calls = 0

    def unsupported_link(source, destination):
        raise OSError(errno.EPERM, "hard links unsupported")

    def fail_fsync(descriptor):
        nonlocal fsync_calls
        fsync_calls += 1
        if fsync_calls == 2:
            raise OSError("synthetic fsync failure")
        real_fsync(descriptor)

    monkeypatch.setattr("cyelm.output.os.link", unsupported_link)
    monkeypatch.setattr("cyelm.output.os.fsync", fail_fsync)
    with pytest.raises(OutputError, match="synthetic fsync failure"):
        write_private(target, b"partial content")
    assert fsync_calls == 2
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("kind", ["symlink", "fifo", "directory"])
def test_output_force_refuses_non_regular_targets(tmp_path, kind):
    target = tmp_path / "output"
    if kind == "symlink":
        destination = tmp_path / "destination"
        destination.write_bytes(b"unchanged")
        target.symlink_to(destination)
    elif kind == "fifo":
        os.mkfifo(target)
    else:
        target.mkdir()
    with pytest.raises(OutputError, match="non-regular"):
        write_private(target, b"replacement", force=True)
    if kind == "symlink":
        assert destination.read_bytes() == b"unchanged"


def test_output_failure_leaves_original_and_no_partial_file(tmp_path, monkeypatch):
    target = tmp_path / "spore.json"
    target.write_bytes(b"original")

    def fail_replace(source, destination):
        raise OSError("synthetic replace failure")

    monkeypatch.setattr("cyelm.output.os.replace", fail_replace)
    with pytest.raises(OutputError, match="synthetic replace failure"):
        write_private(target, b"replacement", force=True)
    assert target.read_bytes() == b"original"
    assert list(tmp_path.iterdir()) == [target]


def test_manifest_provider_data_shapes_are_validated():
    value = valid_manifest()
    value["providers"] = {"pacman": {"status": "ok", "data": []}}
    with pytest.raises(ManifestError, match="pacman.*data"):
        validate_manifest(value)


def test_manifest_input_size_limit(tmp_path, monkeypatch):
    monkeypatch.setattr("cyelm.manifest.MAX_INPUT_SIZE", 16)
    path = tmp_path / "large.json"
    path.write_bytes(b" " * 17)
    with pytest.raises(ManifestError, match="32 MiB size limit"):
        load_manifest(path)


def test_manifest_json_recursion_is_clean_error(tmp_path, monkeypatch):
    path = tmp_path / "deep.json"
    path.write_text("{}", encoding="utf-8")

    def too_deep(*args, **kwargs):
        raise RecursionError

    monkeypatch.setattr("cyelm.manifest.json.loads", too_deep)
    with pytest.raises(ManifestError, match="nesting is too deep"):
        load_manifest(path)


def test_diff_text_escapes_control_characters():
    result = diff_manifests(valid_manifest(["safe"]), valid_manifest(["unsafe\x1b\x85\nvalue"]))
    rendered = diff_text(result)
    assert "\\u001b" in rendered
    assert "\\x85" in rendered
    assert "\x1b" not in rendered
    assert "\x85" not in rendered


def test_diff_text_escapes_lone_surrogate():
    result = diff_manifests(valid_manifest(["safe"]), valid_manifest(["unsafe\ud800value"]))
    assert "unsafe\\ud800value" in diff_text(result)
