import copy
import json

import pytest

from cyelm.cli import main
from cyelm.diffing import diff_manifests
from cyelm.providers import flatpak
from cyelm.recovery import recovery_plan
from cyelm.runner import CommandResult


def manifest():
    return {
        "schema_version": 1,
        "cyelm_version": "0.1.0.dev0",
        "providers": {
            "pacman": {
                "status": "ok",
                "data": {"native": [{"name": "example-package", "version": "1"}], "foreign": []},
            },
            "flatpak": {
                "status": "ok",
                "data": {
                    "system": [{"application": "org.example.App", "origin": "example-origin", "ref": "example-ref"}],
                    "user": [],
                },
            },
            "systemd": {
                "status": "ok",
                "data": {
                    "system": {"enabled_units": ["example.service"], "timers": []},
                    "user": {"enabled_units": [], "timers": []},
                },
            },
        },
    }


def empty_current():
    value = manifest()
    value["providers"]["pacman"]["data"] = {"native": [], "foreign": []}
    value["providers"]["flatpak"]["data"] = {"system": [], "user": []}
    value["providers"]["systemd"]["data"]["system"]["enabled_units"] = []
    return value


def test_recovery_plan_is_text_only(monkeypatch):
    called = False

    def forbidden_runner(*args, **kwargs):
        nonlocal called
        called = True
        raise AssertionError("runner must not be called")

    monkeypatch.setattr("cyelm.runner.run_command", forbidden_runner)
    text = recovery_plan(manifest(), empty_current())
    assert text.startswith("PLAN ONLY - nothing executed")
    assert "pacman -S -- example-package" in text
    assert "flatpak install --system example-origin org.example.App" in text
    assert "systemctl enable example.service" in text
    assert called is False


def test_recovery_skips_unsafe_names_and_keeps_safe_actions():
    expected = manifest()
    expected["providers"]["pacman"]["data"]["native"].append({"name": "unsafe\npackage", "version": "1"})
    expected["providers"]["flatpak"]["data"]["system"].append(
        {"application": "unsafe;app", "origin": "example-origin", "ref": "example-ref"}
    )
    expected["providers"]["systemd"]["data"]["system"]["enabled_units"].append("unsafe\x1bunit")
    text = recovery_plan(expected, empty_current())
    assert "pacman -S -- example-package" in text
    assert "flatpak install --system example-origin org.example.App" in text
    assert "systemctl enable example.service" in text
    assert "Skipped (unsafe name):" in text
    assert "package name: unsafe\\x0apackage" in text
    assert "Flatpak application: unsafe;app" in text
    assert "unit name: unsafe\\x1bunit" in text


def test_recovery_skips_flatpak_with_empty_origin():
    expected = manifest()
    expected["providers"]["flatpak"]["data"]["system"][0]["origin"] = ""
    text = recovery_plan(expected, empty_current())
    assert "skipped Flatpak application org.example.App: empty origin" in text
    assert "flatpak install" not in text


def test_flatpak_empty_origin_survives_inventory_diff_and_plan():
    def runner(argv):
        stdout = "org.example.App\tapp/org.example.App/x86_64/stable\t\n" if "--system" in argv else ""
        return CommandResult(tuple(argv), 0, stdout, "")

    expected = manifest()
    expected["providers"]["flatpak"] = flatpak.collect(runner)
    current = empty_current()
    assert expected["providers"]["flatpak"]["data"]["system"][0]["origin"] == ""
    assert diff_manifests(current, expected)["different"] is True
    text = recovery_plan(expected, current)
    assert "skipped Flatpak application org.example.App: empty origin" in text
    assert "flatpak install" not in text


@pytest.mark.parametrize("status", ["failed", "unavailable", "unsupported"])
def test_recovery_skips_target_provider_that_is_not_ok(status):
    current = empty_current()
    current["providers"]["pacman"] = {"status": status, "data": {}}
    text = recovery_plan(manifest(), current)
    assert "Sections skipped (provider not ok on target): pacman" in text.splitlines()[:2]
    assert "provider pacman not ok on target; section skipped" in text
    assert "pacman -S" not in text
    assert "flatpak install" in text
    assert "systemctl enable" in text


def test_recovery_skipped_name_escapes_lone_surrogate():
    expected = manifest()
    expected["providers"]["pacman"]["data"]["native"] = [{"name": "bad\ud800name", "version": "1"}]
    text = recovery_plan(expected, empty_current())
    assert "package name: bad\\ud800name" in text


def write_manifest(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def test_cli_exit_codes_and_diff(tmp_path, capsys):
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    write_manifest(first, manifest())
    write_manifest(second, copy.deepcopy(manifest()))
    assert main(["diff", str(first), str(second)]) == 0
    changed = empty_current()
    write_manifest(second, changed)
    assert main(["diff", str(first), str(second), "--format", "json"]) == 1
    assert json.loads(capsys.readouterr().out.split("No differences.\n", 1)[1])["different"] is True

    invalid = tmp_path / "invalid.json"
    invalid.write_text('{"schema_version": 99, "providers": {}}', encoding="utf-8")
    assert main(["validate", str(invalid)]) == 2
    assert "unknown schema version" in capsys.readouterr().err


def test_cli_inventory_provider_failure(monkeypatch, capsys):
    def broken_provider():
        raise RuntimeError("synthetic")

    monkeypatch.setattr("cyelm.manifest.PROVIDERS", {"example": broken_provider})
    assert main(["inventory", "--format", "json"]) == 3
    assert json.loads(capsys.readouterr().out)["providers"]["example"]["status"] == "failed"


def test_cli_unexpected_dispatch_error_is_sanitized(monkeypatch, capsys):
    def raising_provider_dispatch(*args, **kwargs):
        raise RuntimeError("sensitive detail")

    monkeypatch.setattr("cyelm.cli.collect_inventory", raising_provider_dispatch)
    assert main(["inventory"]) == 70
    assert capsys.readouterr().err == "cyelm: internal error: RuntimeError\n"


def test_cli_keyboard_interrupt_exit(monkeypatch, capsys):
    def interrupted(*args, **kwargs):
        raise KeyboardInterrupt

    monkeypatch.setattr("cyelm.cli.collect_inventory", interrupted)
    assert main(["inventory"]) == 130
    assert capsys.readouterr().err == ""


def test_global_json_aliases_inventory_format(tmp_path, capsys):
    assert main(["--json", "inventory", "--provider", "receipts", "--format", "text"]) == 0
    assert json.loads(capsys.readouterr().out)["schema_version"] == 1


def test_doctor_is_informational_on_provider_failure(monkeypatch):
    monkeypatch.setattr(
        "cyelm.cli.collect_inventory",
        lambda: {"providers": {"example": {"status": "failed", "data": {}, "error": "synthetic"}}},
    )
    assert main(["doctor"]) == 0


def test_doctor_escapes_lone_surrogate(monkeypatch, capsys):
    monkeypatch.setattr(
        "cyelm.cli.collect_inventory",
        lambda: {"providers": {"example": {"status": "failed", "data": {}, "error": "bad\ud800error"}}},
    )
    assert main(["doctor"]) == 0
    assert capsys.readouterr().out == "example: failed - bad\\ud800error\n"


@pytest.mark.parametrize("source", ["against", "live"])
def test_cli_recovery_reports_skipped_provider_for_both_sources(tmp_path, capsys, monkeypatch, source):
    desired = tmp_path / "desired.json"
    write_manifest(desired, manifest())
    current = empty_current()
    current["providers"]["pacman"] = {"status": "failed", "data": {}}
    if source == "against":
        target = tmp_path / "current.json"
        write_manifest(target, current)
        argv = ["recovery", "plan", str(desired), "--against", str(target)]
    else:
        monkeypatch.setattr("cyelm.cli.collect_inventory", lambda _names: current)
        argv = ["recovery", "plan", str(desired), "--live"]

    assert main(argv) == 0
    output = capsys.readouterr().out
    assert "Sections skipped (provider not ok on target): pacman" in output
    assert "provider pacman not ok on target; section skipped" in output


def test_help_documents_internal_error_exit(capsys):
    with pytest.raises(SystemExit, match="0"):
        main(["--help"])
    assert "70 internal error" in capsys.readouterr().out


def test_cli_verify_findings(tmp_path):
    root = tmp_path / "root"
    root.mkdir()
    checksums = tmp_path / "checksums.txt"
    checksums.write_text(f"{'0' * 64}  absent.bin\n", encoding="utf-8")
    assert main(["verify", str(checksums), "--root", str(root)]) == 1


@pytest.mark.parametrize(
    "content",
    [
        b"\xff\xfe",
        json.dumps({"schema_version": 1, "name": "x", "version": "1", "path": "x", "sha256": None}).encode(),
    ],
)
def test_cli_verify_malformed_input_is_clean_error(tmp_path, capsys, content):
    root = tmp_path / "root"
    root.mkdir()
    verification_input = tmp_path / "input"
    verification_input.write_bytes(content)
    assert main(["verify", str(verification_input), "--root", str(root)]) == 2
    assert capsys.readouterr().err.startswith("cyelm: error: ")


def test_cli_output_refuses_overwrite(tmp_path):
    output = tmp_path / "existing.json"
    output.write_text("existing", encoding="utf-8")
    assert main(["inventory", "--provider", "receipts", "--output", str(output)]) == 2


def test_cli_non_utf8_manifest_is_clean_input_error(tmp_path, capsys):
    invalid = tmp_path / "invalid.json"
    invalid.write_bytes(b"\xff\xfe")
    assert main(["validate", str(invalid)]) == 2
    assert "cyelm: error: invalid JSON" in capsys.readouterr().err


def test_cli_recovery_rejects_malformed_provider_data(tmp_path, capsys):
    expected = manifest()
    expected["providers"]["pacman"]["data"] = []
    desired = tmp_path / "desired.json"
    current = tmp_path / "current.json"
    write_manifest(desired, expected)
    write_manifest(current, empty_current())
    assert main(["recovery", "plan", str(desired), "--against", str(current)]) == 2
    assert "provider 'pacman' data must be an object" in capsys.readouterr().err


def test_cli_error_escapes_control_characters(tmp_path, capsys):
    invalid = tmp_path / "bad\x1b.json"
    assert main(["validate", str(invalid)]) == 2
    error = capsys.readouterr().err
    assert "\\x1b" in error
    assert "\x1b" not in error
