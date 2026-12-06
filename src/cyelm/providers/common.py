from __future__ import annotations

from typing import Any

from cyelm.text import safe_error

ProviderResult = dict[str, Any]


def ok(data: Any, warnings: list[str] | None = None) -> ProviderResult:
    result: ProviderResult = {"status": "ok", "data": data}
    if warnings:
        result["warnings"] = sorted(warnings)
    return result


def unavailable(reason: str, data: Any = None) -> ProviderResult:
    return {"status": "unavailable", "data": {} if data is None else data, "error": safe_error(reason)}


def failed(reason: str, data: Any = None) -> ProviderResult:
    return {"status": "failed", "data": {} if data is None else data, "error": safe_error(reason)}


def unsupported(reason: str) -> ProviderResult:
    return {"status": "unsupported", "data": {}, "error": safe_error(reason)}


def error_text(stderr: str, returncode: int | None) -> str:
    detail = stderr.strip()
    return safe_error(detail) if detail else f"command exited with status {returncode}"
