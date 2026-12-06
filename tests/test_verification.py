import hashlib
import json
import os

import pytest

from cyelm.cli import main
from cyelm.verification import VerifyError, load_entries, verification_text, verify_entries


def checksum(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def write_list(tmp_path, digest, path):
    value = tmp_path / "checksums.txt"
    value.write_text(f"{digest}  {path}\n", encoding="utf-8")
    return value


def test_verify_ok_missing_and_mismatch(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    content = b"example content"
    (root / "good.bin").write_bytes(content)
    entries = load_entries(write_list(tmp_path, checksum(content), "good.bin"))
    assert verify_entries(entries, root)["findings"] == 0

    missing = load_entries(write_list(tmp_path, checksum(content), "missing.bin"))
    assert verify_entries(missing, root)["results"][0]["status"] == "missing"

    mismatch = load_entries(write_list(tmp_path, "0" * 64, "good.bin"))
    assert verify_entries(mismatch, root)["results"][0]["status"] == "mismatch"


def test_receipt_input(tmp_path):
    receipt = tmp_path / "receipt.json"
    receipt.write_text(
        json.dumps(
            {
                "schema_version": 1,
                "name": "example",
                "version": "1",
                "path": "example.bin",
                "sha256": "a" * 64,
            }
        ),
        encoding="utf-8",
    )
    assert load_entries(receipt) == [{"path": "example.bin", "sha256": "a" * 64}]


@pytest.mark.parametrize("path", ["../escape", "dir/../../escape", "/absolute/path"])
def test_rejects_traversal_and_absolute(tmp_path, path):
    with pytest.raises(VerifyError):
        load_entries(write_list(tmp_path, "0" * 64, path))


def test_unexpected_symlink(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    real = root / "real.bin"
    real.write_bytes(b"data")
    (root / "link.bin").symlink_to(real)
    value = verify_entries([{"path": "link.bin", "sha256": checksum(b"data")}], root)
    assert value["results"][0]["status"] == "unexpected_symlink"


def test_symlink_escape(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "value.bin").write_bytes(b"data")
    (root / "escape").symlink_to(outside, target_is_directory=True)
    value = verify_entries([{"path": "escape/value.bin", "sha256": checksum(b"data")}], root)
    assert value["results"][0]["status"] == "symlink_escape"


def test_intermediate_directory_symlink_is_not_followed(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    real = root / "real"
    real.mkdir()
    (real / "value.bin").write_bytes(b"data")
    (root / "link").symlink_to(real, target_is_directory=True)
    value = verify_entries([{"path": "link/value.bin", "sha256": checksum(b"data")}], root)
    assert value["results"][0]["status"] == "unexpected_symlink"


def test_fifo_leaf_is_not_opened_blocking(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    fifo = root / "value.bin"
    os.mkfifo(fifo)
    value = verify_entries([{"path": "value.bin", "sha256": checksum(b"")}], root)
    assert value["results"][0]["status"] == "not_a_file"


def test_invalid_checksum_input(tmp_path):
    value = tmp_path / "bad.txt"
    value.write_text("not a checksum\n", encoding="utf-8")
    with pytest.raises(VerifyError, match="line 1"):
        load_entries(value)


def test_checksum_parser_preserves_non_newline_separators_and_accepts_crlf(tmp_path):
    value = tmp_path / "checksums.txt"
    value.write_text(f"{'0' * 64}  name\x85part\r\n", encoding="utf-8", newline="")
    assert load_entries(value) == [{"path": "name\x85part", "sha256": "0" * 64}]


def test_checksum_parser_rejects_sha256sum_escaped_lines_clearly(tmp_path):
    value = tmp_path / "checksums.txt"
    value.write_text(f"\\{'0' * 64}  escaped\\nname\n", encoding="utf-8")
    with pytest.raises(VerifyError, match="escaped checksum line 1 is not supported"):
        load_entries(value)


def test_receipt_non_string_sha256_is_clean_error(tmp_path):
    receipt = tmp_path / "receipt.json"
    receipt.write_text(
        json.dumps({"schema_version": 1, "name": "x", "version": "1", "path": "x", "sha256": None}),
        encoding="utf-8",
    )
    with pytest.raises(VerifyError, match="invalid sha256"):
        load_entries(receipt)


@pytest.mark.parametrize("path", ["a\0b", "\ud800"])
def test_receipt_rejects_non_os_safe_path_with_clean_cli_error(tmp_path, capsys, path):
    receipt = tmp_path / "receipt.json"
    receipt.write_text(
        json.dumps({"schema_version": 1, "name": "x", "version": "1", "path": path, "sha256": "0" * 64}),
        encoding="utf-8",
    )
    root = tmp_path / "root"
    root.mkdir()
    assert main(["verify", str(receipt), "--root", str(root)]) == 2
    assert capsys.readouterr().err.startswith("cyelm: error: entry path must")


@pytest.mark.parametrize("path", ["a\0b", "\ud800"])
def test_result_backstop_reports_invalid_os_path_unreadable(tmp_path, path):
    root = tmp_path / "root"
    root.mkdir()
    result = verify_entries([{"path": path, "sha256": "0" * 64}], root)
    assert result["results"][0]["status"] == "unreadable"


def test_checksum_line_rejects_nul_path(tmp_path):
    value = tmp_path / "checksums.txt"
    value.write_bytes(("0" * 64).encode() + b"  a\0b\n")
    with pytest.raises(VerifyError, match="must not contain NUL"):
        load_entries(value)


def test_verification_input_size_limit(tmp_path, monkeypatch):
    monkeypatch.setattr("cyelm.verification.MAX_INPUT_SIZE", 16)
    value = tmp_path / "checksums.txt"
    value.write_bytes(b"x" * 17)
    with pytest.raises(VerifyError, match="32 MiB size limit"):
        load_entries(value)


def test_verification_json_recursion_is_clean_error(tmp_path, monkeypatch):
    value = tmp_path / "receipt.json"
    value.write_text("{}", encoding="utf-8")

    def too_deep(_text):
        raise RecursionError

    monkeypatch.setattr("cyelm.verification.json.loads", too_deep)
    with pytest.raises(VerifyError, match="nesting is too deep"):
        load_entries(value)


@pytest.mark.parametrize("name", ["checksums.txt", "receipt.json"])
def test_non_utf8_verification_input_is_clean_error(tmp_path, name):
    value = tmp_path / name
    value.write_bytes(b"\xff\xfe")
    with pytest.raises(VerifyError, match="cannot read verification input"):
        load_entries(value)


def test_verification_text_escapes_control_characters():
    rendered = verification_text({"results": [{"status": "missing", "path": "bad\x1b\x85\npath"}]})
    assert rendered == "missing: bad\\x1b\\x85\\x0apath\n"
