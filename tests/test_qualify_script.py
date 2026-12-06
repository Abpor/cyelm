import os
import subprocess
import textwrap
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "qualify-system.sh"
LEAK_MARKER = "secret-package-name"


def test_qualification_script_is_executable_with_bash_shebang():
    assert SCRIPT.stat().st_mode & 0o111 == 0o111
    assert SCRIPT.read_text(encoding="utf-8").splitlines()[0] == "#!/usr/bin/env bash"


def fake_cyelm(path: Path) -> None:
    path.write_text(
        textwrap.dedent(
            f"""\
            #!/usr/bin/env python3
            import hashlib
            import json
            import sys
            from pathlib import Path

            marker = {LEAK_MARKER!r}
            args = sys.argv[1:]
            command = args[0]
            if command == "doctor":
                print(json.dumps({{"pacman": {{"status": "ok"}}, "systemd": {{"status": "ok"}}}}))
            elif command == "inventory":
                manifest = {{
                    "schema_version": 1,
                    "cyelm_version": "test",
                    "providers": {{
                        "pacman": {{
                            "status": "ok",
                            "data": {{"native": [{{"name": marker, "version": "1"}}], "foreign": []}},
                        }},
                        "systemd": {{
                            "status": "ok",
                            "data": {{
                                "system": {{"enabled_units": ["secret.service"], "timers": []}},
                                "user": {{"enabled_units": [], "timers": []}},
                            }},
                        }},
                    }},
                }}
                if "--output" in args:
                    output = Path(args[args.index("--output") + 1])
                    output.write_text(json.dumps(manifest), encoding="utf-8")
                else:
                    print(f"{{marker}}: secret.service")
            elif command == "validate":
                print("valid")
            elif command == "diff":
                print(json.dumps({{"different": False, "providers": {{}}}}))
            elif command == "recovery":
                print(f"PLAN ONLY - {{marker}}")
            elif command == "verify":
                checksums = Path(args[1])
                root = Path(args[args.index("--root") + 1])
                digest, name = checksums.read_text(encoding="utf-8").split()
                actual = hashlib.sha256((root / name).read_bytes()).hexdigest()
                if actual != digest:
                    print(f"mismatch: {{marker}}")
                    raise SystemExit(1)
                print(f"ok: {{marker}}")
            else:
                raise SystemExit(2)
            """
        ),
        encoding="utf-8",
    )
    path.chmod(0o755)


def script_environment(bin_dir: Path) -> dict[str, str]:
    environment = os.environ.copy()
    environment["PATH"] = f"{bin_dir}{os.pathsep}{environment['PATH']}"
    return environment


def test_qualification_succeeds_without_inventory_leakage(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_cyelm(bin_dir / "cyelm")
    outdir = tmp_path / "evidence"

    result = subprocess.run(
        ["bash", str(SCRIPT), "--outdir", str(outdir)],
        check=False,
        capture_output=True,
        text=True,
        env=script_environment(bin_dir),
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "QUALIFICATION RESULT: PASS" in result.stdout
    assert LEAK_MARKER not in result.stdout
    assert "secret.service" not in result.stdout
    assert result.stderr == ""


def test_qualification_refuses_nonempty_outdir(tmp_path):
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    fake_cyelm(bin_dir / "cyelm")
    outdir = tmp_path / "evidence"
    outdir.mkdir()
    (outdir / "keep.txt").write_text("keep", encoding="utf-8")

    result = subprocess.run(
        ["bash", str(SCRIPT), "--outdir", str(outdir)],
        check=False,
        capture_output=True,
        text=True,
        env=script_environment(bin_dir),
    )

    assert result.returncode != 0
    assert "outdir check: exit 1 FAIL" in result.stdout
    assert "QUALIFICATION RESULT: FAIL" in result.stdout
    assert (outdir / "keep.txt").read_text(encoding="utf-8") == "keep"
    assert result.stderr == ""
