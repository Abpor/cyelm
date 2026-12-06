from __future__ import annotations

import platform
from pathlib import Path

from cyelm.providers.common import ProviderResult, ok, unsupported
from cyelm.text import safe_error


def _key_values(path: Path) -> tuple[dict[str, str], list[str]]:
    values: dict[str, str] = {}
    warnings = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError as exc:
        return values, [f"os-release: could not read: {safe_error(exc)}"]
    for number, line in enumerate(lines, 1):
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if "=" not in line:
            warnings.append(f"os-release: skipped malformed line {number}")
            continue
        key, value = line.split("=", 1)
        values[key.strip()] = value.strip().strip('"').strip("'")
    return values, warnings


def _memory_kib(path: Path) -> tuple[int | None, list[str]]:
    try:
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith("MemTotal:"):
                parts = line.split()
                if len(parts) >= 2:
                    try:
                        return int(parts[1]), []
                    except ValueError:
                        pass
                return None, ["meminfo: malformed MemTotal"]
    except OSError as exc:
        return None, [f"meminfo: could not read: {safe_error(exc)}"]
    return None, ["meminfo: MemTotal not found"]


def collect(
    runner=None,
    *,
    os_release_path: Path = Path("/etc/os-release"),
    meminfo_path: Path = Path("/proc/meminfo"),
    system: str | None = None,
) -> ProviderResult:
    del runner  # common provider interface; this provider only reads documented files
    operating_system = system or platform.system()
    if operating_system != "Linux":
        return unsupported(f"requires Linux (found {operating_system})")
    release, warnings = _key_values(os_release_path)
    memory_kib, memory_warnings = _memory_kib(meminfo_path)
    warnings.extend(memory_warnings)
    data = {
        "architecture": platform.machine(),
        "kernel": platform.release(),
        "memory_kib": memory_kib,
        "os": {
            key.lower(): release[key]
            for key in ("ID", "ID_LIKE", "NAME", "PRETTY_NAME", "VERSION_ID")
            if key in release
        },
    }
    return ok(data, warnings)
