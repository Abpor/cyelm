from __future__ import annotations

import json
import socket
from collections.abc import Iterable
from datetime import UTC, datetime
from typing import Any

from cyelm import SCHEMA_VERSION, __version__
from cyelm.providers import PROVIDERS
from cyelm.providers.common import failed
from cyelm.text import escape_controls, safe_error

MAX_INPUT_SIZE = 32 * 1024 * 1024


class ManifestError(ValueError):
    """A manifest is not schema version 1."""


def collect_inventory(
    names: Iterable[str] | None = None,
    *,
    include_hostname: bool = False,
    timestamp: bool = False,
    providers=None,
) -> dict[str, Any]:
    registry = PROVIDERS if providers is None else providers
    selected = sorted(set(names if names is not None else registry))
    results = {}
    for name in selected:
        if name not in registry:
            raise ManifestError(f"unknown provider: {name}")
        try:
            results[name] = registry[name]()
        except Exception as exc:  # providers must not prevent a partial inventory
            results[name] = failed(f"unexpected provider error: {type(exc).__name__}: {safe_error(exc)}")
    manifest: dict[str, Any] = {
        "cyelm_version": __version__,
        "providers": results,
        "schema_version": SCHEMA_VERSION,
    }
    if include_hostname:
        manifest["hostname"] = socket.gethostname()
    if timestamp:
        manifest["generated_at"] = datetime.now(UTC).isoformat().replace("+00:00", "Z")
    return manifest


def _object(value: Any, prefix: str, fields: set[str]) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ManifestError(f"{prefix} must be an object")
    if set(value) != fields:
        raise ManifestError(f"{prefix} has invalid fields")
    return value


def _string_list(value: Any, prefix: str) -> None:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ManifestError(f"{prefix} must be an array of strings")


def _validate_pacman(data: Any, prefix: str) -> None:
    value = _object(data, prefix, {"native", "foreign"})
    for kind in ("native", "foreign"):
        if not isinstance(value[kind], list):
            raise ManifestError(f"{prefix}.{kind} must be an array")
        for item in value[kind]:
            package = _object(item, f"{prefix}.{kind} entry", {"name", "version"})
            if not isinstance(package["name"], str) or not package["name"]:
                raise ManifestError(f"{prefix}.{kind} package name must be a non-empty string")
            if package["version"] is not None and not isinstance(package["version"], str):
                raise ManifestError(f"{prefix}.{kind} package version must be a string or null")


def _validate_flatpak(data: Any, prefix: str) -> None:
    value = _object(data, prefix, {"system", "user"})
    for scope in ("system", "user"):
        if not isinstance(value[scope], list):
            raise ManifestError(f"{prefix}.{scope} must be an array")
        for item in value[scope]:
            app = _object(item, f"{prefix}.{scope} entry", {"application", "origin", "ref"})
            if not all(isinstance(app[field], str) for field in ("application", "origin", "ref")):
                raise ManifestError(f"{prefix}.{scope} fields must be strings")


def _validate_systemd(data: Any, prefix: str) -> None:
    value = _object(data, prefix, {"system", "user"})
    for scope in ("system", "user"):
        scoped = _object(value[scope], f"{prefix}.{scope}", {"enabled_units", "timers"})
        for kind in ("enabled_units", "timers"):
            _string_list(scoped[kind], f"{prefix}.{scope}.{kind}")


def _validate_os(data: Any, prefix: str) -> None:
    value = _object(data, prefix, {"architecture", "kernel", "memory_kib", "os"})
    if not isinstance(value["architecture"], str) or not isinstance(value["kernel"], str):
        raise ManifestError(f"{prefix} architecture and kernel must be strings")
    memory = value["memory_kib"]
    if memory is not None and (not isinstance(memory, int) or isinstance(memory, bool)):
        raise ManifestError(f"{prefix}.memory_kib must be an integer or null")
    if not isinstance(value["os"], dict) or not all(
        isinstance(key, str) and isinstance(item, str) for key, item in value["os"].items()
    ):
        raise ManifestError(f"{prefix}.os must be an object of strings")


def _validate_receipts(data: Any, prefix: str) -> None:
    value = _object(data, prefix, {"receipts"})
    if not isinstance(value["receipts"], list):
        raise ManifestError(f"{prefix}.receipts must be an array")
    for item in value["receipts"]:
        receipt = _object(item, f"{prefix}.receipts entry", {"name", "path", "sha256", "version"})
        if not all(isinstance(receipt[field], str) for field in receipt):
            raise ManifestError(f"{prefix}.receipts fields must be strings")


DATA_VALIDATORS = {
    "flatpak": _validate_flatpak,
    "os": _validate_os,
    "pacman": _validate_pacman,
    "receipts": _validate_receipts,
    "systemd": _validate_systemd,
}


def validate_manifest(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ManifestError("manifest must be a JSON object")
    version = value.get("schema_version")
    if not isinstance(version, int) or isinstance(version, bool) or version != SCHEMA_VERSION:
        if version is None:
            raise ManifestError("missing schema_version")
        raise ManifestError(f"unknown schema version {version!r}; supported version is {SCHEMA_VERSION}")
    providers = value.get("providers")
    if not isinstance(providers, dict):
        raise ManifestError("providers must be an object")
    allowed_top_level = {"cyelm_version", "generated_at", "hostname", "providers", "schema_version"}
    unknown = sorted(value.keys() - allowed_top_level)
    if unknown:
        raise ManifestError(f"unknown manifest field: {unknown[0]}")
    if not isinstance(value.get("cyelm_version"), str) or not value["cyelm_version"]:
        raise ManifestError("cyelm_version must be a non-empty string")
    allowed_statuses = {"ok", "unavailable", "failed", "unsupported"}
    for name, result in providers.items():
        prefix = f"provider {name!r}"
        if not isinstance(name, str) or not name:
            raise ManifestError("provider names must be non-empty strings")
        if not isinstance(result, dict):
            raise ManifestError(f"{prefix} must be an object")
        unknown_result = sorted(result.keys() - {"status", "data", "error", "warnings"})
        if unknown_result:
            raise ManifestError(f"{prefix} has unknown field {unknown_result[0]!r}")
        if result.get("status") not in allowed_statuses:
            raise ManifestError(f"{prefix} has an invalid status")
        if "data" not in result:
            raise ManifestError(f"{prefix} is missing data")
        if "error" in result and not isinstance(result["error"], str):
            raise ManifestError(f"{prefix} error must be a string")
        warnings = result.get("warnings", [])
        if not isinstance(warnings, list) or not all(isinstance(item, str) for item in warnings):
            raise ManifestError(f"{prefix} warnings must be an array of strings")
        validator = DATA_VALIDATORS.get(name)
        if validator is not None and not (result["status"] != "ok" and result["data"] == {}):
            validator(result["data"], f"{prefix} data")
    if "hostname" in value and not isinstance(value["hostname"], str):
        raise ManifestError("hostname must be a string")
    if "generated_at" in value and not isinstance(value["generated_at"], str):
        raise ManifestError("generated_at must be a string")
    return value


def load_manifest(path) -> dict[str, Any]:
    try:
        with open(path, "rb") as handle:
            content = handle.read(MAX_INPUT_SIZE + 1)
        if len(content) > MAX_INPUT_SIZE:
            raise ManifestError("manifest exceeds 32 MiB size limit")
        text = content.decode("utf-8")
        value = json.loads(
            text,
            parse_constant=lambda token: (_ for _ in ()).throw(ValueError(token)),
        )
    except OSError as exc:
        raise ManifestError(f"cannot read manifest: {exc}") from exc
    except ManifestError:
        raise
    except RecursionError as exc:
        raise ManifestError("invalid JSON: nesting is too deep") from exc
    except (json.JSONDecodeError, UnicodeError, ValueError) as exc:
        raise ManifestError(f"invalid JSON: {safe_error(exc)}") from exc
    return validate_manifest(value)


def json_bytes(value: Any) -> bytes:
    return (json.dumps(value, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False) + "\n").encode()


def inventory_text(manifest: dict[str, Any]) -> str:
    lines = [f"Cyelm spore schema {manifest['schema_version']}"]
    for name, result in sorted(manifest["providers"].items()):
        detail = f": {escape_controls(result['error'])}" if result.get("error") else ""
        lines.append(f"{escape_controls(name)}: {result['status']}{detail}")
        if result.get("warnings"):
            lines.append(f"  warnings: {len(result['warnings'])}")
    return "\n".join(lines) + "\n"
