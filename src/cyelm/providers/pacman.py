from __future__ import annotations

import platform
from pathlib import Path

from cyelm.providers.common import ProviderResult, error_text, failed, ok, unavailable, unsupported
from cyelm.runner import run_command


def _arch_family(path: Path) -> bool:
    try:
        text = path.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return False
    values: dict[str, str] = {}
    for line in text.splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            key, value = line.split("=", 1)
            values[key] = value.strip().strip('"').lower()
    return values.get("ID") == "arch" or "arch" in values.get("ID_LIKE", "").split()


def _names(text: str, label: str, warnings: list[str]) -> list[str]:
    result = []
    for number, raw in enumerate(text.splitlines(), 1):
        name = raw.strip()
        if not name or any(char.isspace() for char in name):
            warnings.append(f"{label}: skipped malformed line {number}")
            continue
        result.append(name)
    return sorted(set(result))


def _versions(text: str, warnings: list[str]) -> dict[str, str]:
    versions = {}
    for number, raw in enumerate(text.splitlines(), 1):
        parts = raw.split(maxsplit=1)
        if len(parts) != 2:
            warnings.append(f"versions: skipped malformed line {number}")
            continue
        versions[parts[0]] = parts[1]
    return versions


def collect(
    runner=run_command,
    *,
    os_release_path: Path = Path("/etc/os-release"),
    system: str | None = None,
) -> ProviderResult:
    if (system or platform.system()) != "Linux":
        return unsupported("pacman inventory requires Linux")
    if not _arch_family(os_release_path):
        return unsupported("pacman provider supports Arch Linux and derivatives")
    commands = (("native", ["pacman", "-Qqen"]), ("foreign", ["pacman", "-Qqem"]), ("all", ["pacman", "-Q"]))
    results = {name: runner(argv) for name, argv in commands}
    missing = next((result for result in results.values() if result.missing), None)
    if missing:
        return unavailable("pacman executable not found")
    bad = next(
        (
            result
            for name, result in results.items()
            if not result.ok
            and not (
                name in {"native", "foreign"}
                and result.returncode == 1
                and result.error is None
                and result.stdout == ""
                and result.stderr == ""
            )
        ),
        None,
    )
    if bad:
        return failed(error_text(bad.stderr, bad.returncode))
    warnings: list[str] = []
    versions = _versions(results["all"].stdout, warnings)

    def packages(kind: str) -> list[dict[str, str | None]]:
        values = []
        for name in _names(results[kind].stdout, kind, warnings):
            if name not in versions:
                warnings.append(f"versions: no version found for {name}")
            values.append({"name": name, "version": versions.get(name)})
        return values

    return ok({"foreign": packages("foreign"), "native": packages("native")}, warnings)
