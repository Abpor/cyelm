from __future__ import annotations

import re
from typing import Any

from cyelm.text import escape_controls, safe_error

SAFE_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9@._+:-]*$")


class RecoveryError(ValueError):
    pass


def _safe(value: Any, label: str) -> str:
    if not isinstance(value, str) or not SAFE_NAME.fullmatch(value):
        raise RecoveryError(f"unsafe {label}: {value!r}")
    return value


def _safe_or_skip(value: Any, label: str, skipped: list[str]) -> str | None:
    try:
        return _safe(value, label)
    except RecoveryError:
        skipped.append(f"{label}: {safe_error(value)}")
        return None


def _package_names(manifest: dict[str, Any]) -> set[str]:
    data = manifest.get("providers", {}).get("pacman", {}).get("data", {})
    names = set()
    for kind in ("native", "foreign"):
        for item in data.get(kind, []):
            names.add(item["name"] if isinstance(item, dict) else item)
    return names


def _flatpaks(manifest: dict[str, Any]) -> dict[str, dict[str, str]]:
    data = manifest.get("providers", {}).get("flatpak", {}).get("data", {})
    result: dict[str, dict[str, str]] = {"system": {}, "user": {}}
    for scope in ("system", "user"):
        for item in data.get(scope, []):
            if isinstance(item, dict):
                result[scope][item.get("application", "")] = item.get("origin", "")
    return result


def _units(manifest: dict[str, Any]) -> dict[str, set[str]]:
    data = manifest.get("providers", {}).get("systemd", {}).get("data", {})
    return {scope: set(data.get(scope, {}).get("enabled_units", [])) for scope in ("system", "user")}


def _provider_section_skipped(expected: dict[str, Any], current: dict[str, Any], name: str) -> bool:
    expected_result = expected.get("providers", {}).get(name, {})
    current_result = current.get("providers", {}).get(name, {})
    return bool(expected_result.get("data")) and current_result.get("status") != "ok"


def recovery_plan(expected: dict[str, Any], current: dict[str, Any]) -> str:
    skipped_sections = [
        name for name in ("pacman", "flatpak", "systemd") if _provider_section_skipped(expected, current, name)
    ]
    lines = ["PLAN ONLY - nothing executed"]
    if skipped_sections:
        lines.append(f"Sections skipped (provider not ok on target): {', '.join(skipped_sections)}")
    lines.append("")
    warnings = []
    skipped = []
    warnings.extend(f"provider {name} not ok on target; section skipped" for name in skipped_sections)
    if "pacman" not in skipped_sections:
        missing_packages = sorted(_package_names(expected) - _package_names(current))
        if missing_packages:
            safe_packages = [
                safe for name in missing_packages if (safe := _safe_or_skip(name, "package name", skipped)) is not None
            ]
            if safe_packages:
                lines.extend(["Missing pacman packages:", "  pacman -S -- " + " ".join(safe_packages), ""])
    if "flatpak" not in skipped_sections:
        expected_flatpaks = _flatpaks(expected)
        current_flatpaks = _flatpaks(current)
        missing_apps = {
            scope: sorted(set(expected_flatpaks[scope]) - set(current_flatpaks[scope])) for scope in ("system", "user")
        }
        flatpak_commands = []
        if any(missing_apps.values()):
            for scope in ("system", "user"):
                for app in missing_apps[scope]:
                    safe_app = _safe_or_skip(app, "Flatpak application", skipped)
                    if safe_app is None:
                        continue
                    origin_value = expected_flatpaks[scope][app]
                    if origin_value == "":
                        warnings.append(f"skipped Flatpak application {safe_app}: empty origin")
                        continue
                    origin = _safe_or_skip(origin_value, "Flatpak origin", skipped)
                    if origin is not None:
                        flatpak_commands.append(f"  flatpak install --{scope} {origin} {safe_app}")
        if flatpak_commands:
            lines.extend(["Missing Flatpak applications:", *flatpak_commands, ""])
    if "systemd" not in skipped_sections:
        expected_units = _units(expected)
        current_units = _units(current)
        missing_units = {scope: sorted(expected_units[scope] - current_units[scope]) for scope in ("system", "user")}
        unit_commands = []
        if any(missing_units.values()):
            for scope in ("system", "user"):
                for unit in missing_units[scope]:
                    flag = " --user" if scope == "user" else ""
                    safe_unit = _safe_or_skip(unit, "unit name", skipped)
                    if safe_unit is not None:
                        unit_commands.append(f"  systemctl{flag} enable {safe_unit}")
        if unit_commands:
            lines.extend(["Missing enabled systemd units:", *unit_commands, ""])
    if skipped:
        lines.extend(["Skipped (unsafe name):", *(f"  {item}" for item in skipped), ""])
    if warnings:
        lines.extend(["Warnings:", *(f"  {escape_controls(item)}" for item in warnings), ""])
    if len(lines) == 2:
        lines.append("No recovery actions identified.")
    return "\n".join(lines).rstrip() + "\n"
