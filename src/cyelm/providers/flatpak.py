from __future__ import annotations

from cyelm.providers.common import ProviderResult, error_text, failed, ok, unavailable
from cyelm.runner import run_command


def _parse(text: str, scope: str, warnings: list[str]) -> list[dict[str, str]]:
    apps = []
    for number, line in enumerate(text.splitlines(), 1):
        parts = line.split("\t")
        if len(parts) != 3 or not parts[0]:
            warnings.append(f"{scope}: skipped malformed line {number}")
            continue
        application, ref, origin = parts
        apps.append({"application": application, "origin": origin, "ref": ref})
    return sorted(apps, key=lambda item: (item["application"], item["ref"], item["origin"]))


def collect(runner=run_command) -> ProviderResult:
    common = ["flatpak", "list", "--app", "--columns=application,ref,origin"]
    results = {
        "system": runner([*common, "--system"]),
        "user": runner([*common, "--user"]),
    }
    if any(result.missing for result in results.values()):
        return unavailable("flatpak executable not found")
    bad = next((result for result in results.values() if not result.ok), None)
    if bad:
        return failed(error_text(bad.stderr, bad.returncode))
    warnings: list[str] = []
    data = {scope: _parse(result.stdout, scope, warnings) for scope, result in results.items()}
    return ok(data, warnings)
