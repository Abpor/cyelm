import json
import os
from pathlib import Path

import pytest

from cyelm.providers import flatpak, os_info, pacman, receipts, systemd
from cyelm.runner import CommandResult


def result(argv, stdout="", stderr="", code=0, error=None):
    return CommandResult(tuple(argv), code, stdout, stderr, error)


def test_os_provider_success_and_unsupported(tmp_path, monkeypatch):
    release = tmp_path / "os-release"
    release.write_text('ID=arch\nNAME="Example Linux"\n', encoding="utf-8")
    memory = tmp_path / "meminfo"
    memory.write_text("MemTotal:       2048 kB\n", encoding="utf-8")
    monkeypatch.setattr(os_info.platform, "machine", lambda: "test-arch")
    monkeypatch.setattr(os_info.platform, "release", lambda: "1.2-test")
    value = os_info.collect(os_release_path=release, meminfo_path=memory, system="Linux")
    assert value == {
        "status": "ok",
        "data": {
            "architecture": "test-arch",
            "kernel": "1.2-test",
            "memory_kib": 2048,
            "os": {"id": "arch", "name": "Example Linux"},
        },
    }
    assert os_info.collect(system="ExampleOS")["status"] == "unsupported"


def arch_release(tmp_path: Path) -> Path:
    path = tmp_path / "os-release"
    path.write_text("ID=arch\n", encoding="utf-8")
    return path


def test_pacman_success_malformed_and_empty(tmp_path):
    outputs = {
        ("pacman", "-Qqen"): "zlib\nbad name\nalpha\n",
        ("pacman", "-Qqem"): "local-app\n",
        ("pacman", "-Q"): "zlib 2.0\nalpha 1.0\nlocal-app 3.0\nbroken\n",
    }

    def runner(argv):
        return result(argv, outputs[tuple(argv)])

    value = pacman.collect(runner, os_release_path=arch_release(tmp_path), system="Linux")
    assert [item["name"] for item in value["data"]["native"]] == ["alpha", "zlib"]
    assert value["data"]["foreign"] == [{"name": "local-app", "version": "3.0"}]
    assert len(value["warnings"]) == 2

    empty = pacman.collect(lambda argv: result(argv), os_release_path=arch_release(tmp_path), system="Linux")
    assert empty["status"] == "ok"
    assert empty["data"] == {"foreign": [], "native": []}


def test_pacman_filtered_empty_exit_one_is_success(tmp_path):
    def filtered_empty(argv):
        code = 1 if argv[1] in {"-Qqen", "-Qqem"} else 0
        return result(argv, code=code)

    value = pacman.collect(filtered_empty, os_release_path=arch_release(tmp_path), system="Linux")
    assert value["status"] == "ok"
    assert value["data"] == {"foreign": [], "native": []}


@pytest.mark.parametrize(("stdout", "stderr"), [("unexpected output", ""), ("", "database unavailable")])
def test_pacman_filtered_output_or_error_is_failure(tmp_path, stdout, stderr):
    def filtered_error(argv):
        if argv[1] == "-Qqen":
            return result(argv, stdout=stdout, stderr=stderr, code=1)
        return result(argv)

    value = pacman.collect(filtered_error, os_release_path=arch_release(tmp_path), system="Linux")
    assert value["status"] == "failed"


def test_pacman_plain_empty_exit_one_is_failure(tmp_path):

    def plain_empty_failure(argv):
        return result(argv, code=1 if argv[1] == "-Q" else 0)

    value = pacman.collect(plain_empty_failure, os_release_path=arch_release(tmp_path), system="Linux")
    assert value["status"] == "failed"


def test_pacman_missing_failure_and_unsupported(tmp_path):
    def missing(argv):
        return result(argv, code=None, error="not found")

    value = pacman.collect(missing, os_release_path=arch_release(tmp_path), system="Linux")
    assert value["status"] == "unavailable"

    def failing(argv):
        return result(argv, stderr="database unavailable", code=1)

    value = pacman.collect(failing, os_release_path=arch_release(tmp_path), system="Linux")
    assert value["status"] == "failed"

    other = tmp_path / "other-release"
    other.write_text("ID=example\n", encoding="utf-8")
    assert pacman.collect(missing, os_release_path=other, system="Linux")["status"] == "unsupported"
    assert pacman.collect(missing, os_release_path=other, system="Other")["status"] == "unsupported"


def test_flatpak_success_empty_missing_failure():
    def successful(argv):
        scope = "system" if "--system" in argv else "user"
        text = "org.example.App\tapp/org.example.App/x86_64/stable\texample-origin\n"
        if scope == "user":
            text += "org.example.NoOrigin\tapp/org.example.NoOrigin/x86_64/stable\t\n"
            text += "\tapp/org.example.Empty/x86_64/stable\texample-origin\nmalformed\n"
        return result(argv, text)

    value = flatpak.collect(successful)
    assert value["status"] == "ok"
    assert value["data"]["system"][0]["application"] == "org.example.App"
    assert value["data"]["user"] == [
        {
            "application": "org.example.App",
            "origin": "example-origin",
            "ref": "app/org.example.App/x86_64/stable",
        },
        {
            "application": "org.example.NoOrigin",
            "origin": "",
            "ref": "app/org.example.NoOrigin/x86_64/stable",
        },
    ]
    assert len(value["warnings"]) == 2
    assert flatpak.collect(lambda argv: result(argv))["data"] == {"system": [], "user": []}
    assert flatpak.collect(lambda argv: result(argv, code=None, error="not found"))["status"] == "unavailable"
    assert flatpak.collect(lambda argv: result(argv, code=1, stderr="failed"))["status"] == "failed"


def test_systemd_success_empty_missing_failure_unsupported():
    def successful(argv):
        if "--type=timer" in argv:
            return result(argv, "example.timer enabled enabled\n")
        return result(argv, "z.service enabled enabled\nmalformed\na.service enabled enabled\n")

    value = systemd.collect(successful, system="Linux")
    assert value["status"] == "ok"
    assert value["data"]["system"]["enabled_units"] == ["a.service", "z.service"]
    assert value["data"]["user"]["timers"] == ["example.timer"]
    assert value["warnings"]
    empty = systemd.collect(lambda argv: result(argv), system="Linux")
    assert empty["status"] == "ok"
    unavailable = systemd.collect(lambda argv: result(argv, code=None, error="not found"), system="Linux")
    assert unavailable["status"] == "unavailable"
    assert systemd.collect(lambda argv: result(argv, code=1), system="Linux")["status"] == "failed"
    assert systemd.collect(system="Other")["status"] == "unsupported"


def test_receipts_success_malformed_and_empty(tmp_path):
    directory = tmp_path / "receipts"
    directory.mkdir()
    (directory / "good.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "name": "example-app",
                "version": "1",
                "path": "opt/example-app",
                "sha256": "0" * 64,
            }
        ),
        encoding="utf-8",
    )
    (directory / "bad.json").write_text("not json", encoding="utf-8")
    value = receipts.collect(paths=(directory,))
    assert value["status"] == "ok"
    assert value["data"]["receipts"][0]["name"] == "example-app"
    assert len(value["warnings"]) == 1
    assert receipts.collect(paths=(tmp_path / "absent",))["data"] == {"receipts": []}


def test_receipts_refuse_symlink_fifo_and_oversize(tmp_path, monkeypatch):
    monkeypatch.setattr(receipts, "MAX_RECEIPT_SIZE", 64)
    directory = tmp_path / "receipts"
    directory.mkdir()
    outside = tmp_path / "outside.json"
    outside.write_text("{}", encoding="utf-8")
    (directory / "link.json").symlink_to(outside)
    os.mkfifo(directory / "pipe.json")
    (directory / "large.json").write_bytes(b" " * (receipts.MAX_RECEIPT_SIZE + 1))
    value = receipts.collect(paths=(directory,))
    assert value["data"] == {"receipts": []}
    assert len(value["warnings"]) == 3
    assert any("regular file" in warning for warning in value["warnings"])
    assert any("size limit" in warning for warning in value["warnings"])


def test_receipts_skip_non_os_safe_paths(tmp_path):
    directory = tmp_path / "receipts"
    directory.mkdir()
    for number, receipt_path in enumerate(("a\0b", "\ud800")):
        (directory / f"bad-{number}.json").write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "name": "example",
                    "version": "1",
                    "path": receipt_path,
                    "sha256": "0" * 64,
                }
            ),
            encoding="utf-8",
        )
    value = receipts.collect(paths=(directory,))
    assert value["data"] == {"receipts": []}
    assert len(value["warnings"]) == 2


def test_receipts_skip_json_recursion_error(tmp_path, monkeypatch):
    directory = tmp_path / "receipts"
    directory.mkdir()
    (directory / "deep.json").write_text("{}", encoding="utf-8")

    def too_deep(_text):
        raise RecursionError("synthetic nesting")

    monkeypatch.setattr(receipts.json, "loads", too_deep)
    value = receipts.collect(paths=(directory,))
    assert value["data"] == {"receipts": []}
    assert "skipped malformed receipt" in value["warnings"][0]
