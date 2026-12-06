from __future__ import annotations

import platform

from cyelm.providers.common import ProviderResult, error_text, failed, ok, unavailable, unsupported
from cyelm.runner import run_command


def _parse(text: str, label: str, warnings: list[str]) -> list[str]:
    units = []
    for number, line in enumerate(text.splitlines(), 1):
        parts = line.split()
        if len(parts) < 2 or "." not in parts[0]:
            warnings.append(f"{label}: skipped malformed line {number}")
            continue
        units.append(parts[0])
    return sorted(set(units))


def collect(runner=run_command, *, system: str | None = None) -> ProviderResult:
    if (system or platform.system()) != "Linux":
        return unsupported("systemd provider requires Linux")
    results = {}
    for scope, user_flag in (("system", []), ("user", ["--user"])):
        base = ["systemctl", *user_flag, "list-unit-files", "--state=enabled", "--no-legend", "--no-pager"]
        results[(scope, "enabled_units")] = runner(base)
        results[(scope, "timers")] = runner([*base, "--type=timer"])
    if any(result.missing for result in results.values()):
        return unavailable("systemctl executable not found")
    bad = next((result for result in results.values() if not result.ok), None)
    if bad:
        return failed(error_text(bad.stderr, bad.returncode))
    warnings: list[str] = []
    data = {"system": {}, "user": {}}
    for (scope, kind), result in results.items():
        data[scope][kind] = _parse(result.stdout, f"{scope} {kind}", warnings)
    return ok(data, warnings)
