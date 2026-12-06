import subprocess

from cyelm.providers.common import error_text
from cyelm.runner import run_command


def test_runner_passes_only_documented_environment(monkeypatch):
    captured = {}
    monkeypatch.setenv("HOME", "/home/example")
    monkeypatch.setenv("XDG_RUNTIME_DIR", "/run/user/1000")
    monkeypatch.setenv("SECRET", "not passed")

    def fake_run(args, **kwargs):
        captured.update(kwargs)
        return subprocess.CompletedProcess(args, 0, b"ok", b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert run_command(["example"]).stdout == "ok"
    assert captured["env"] == {
        "HOME": "/home/example",
        "LC_ALL": "C",
        "PATH": "/bin:/usr/bin",
        "XDG_RUNTIME_DIR": "/run/user/1000",
    }
    assert captured["text"] is False
    assert captured["stdin"] is subprocess.DEVNULL


def test_runner_decodes_bad_bytes_with_replacement(monkeypatch):
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda args, **kwargs: subprocess.CompletedProcess(args, 1, b"out\xff", b"err\xfe"),
    )
    value = run_command(["example"])
    assert value.stdout == "out\ufffd"
    assert value.stderr == "err\ufffd"


def test_runner_timeout_decodes_partial_bytes(monkeypatch):
    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired(["example"], 2, output=b"partial\xff", stderr=b"problem\xfe")

    monkeypatch.setattr(subprocess, "run", timeout)
    value = run_command(["example"], timeout=2)
    assert value.error == "timed out after 2s"
    assert value.stdout == "partial\ufffd"
    assert value.stderr == "problem\ufffd"


def test_provider_error_redacts_home_and_escapes_controls(monkeypatch):
    monkeypatch.setenv("HOME", "/home/example")
    assert error_text("failed at /home/example/file\x1b", 1) == "failed at ~/file\\x1b"
