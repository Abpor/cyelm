from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path, PurePosixPath

from cyelm.providers.common import ProviderResult, ok
from cyelm.text import safe_error

DEFAULT_PATHS = (Path("/var/lib/cyelm/receipts"), Path("/usr/local/share/cyelm/receipts"))
SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
MAX_RECEIPT_SIZE = 32 * 1024 * 1024


def _read_receipt(path: Path) -> str:
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    descriptor = os.open(path, flags)
    try:
        metadata = os.fstat(descriptor)
        if not stat.S_ISREG(metadata.st_mode):
            raise ValueError("receipt is not a regular file")
        if metadata.st_size > MAX_RECEIPT_SIZE:
            raise ValueError("receipt exceeds 32 MiB size limit")
        chunks = []
        remaining = MAX_RECEIPT_SIZE + 1
        while remaining:
            chunk = os.read(descriptor, min(64 * 1024, remaining))
            if not chunk:
                break
            chunks.append(chunk)
            remaining -= len(chunk)
        content = b"".join(chunks)
        if len(content) > MAX_RECEIPT_SIZE:
            raise ValueError("receipt exceeds 32 MiB size limit")
        return content.decode("utf-8")
    finally:
        os.close(descriptor)


def collect(runner=None, *, paths: tuple[Path, ...] = DEFAULT_PATHS) -> ProviderResult:
    del runner  # common provider interface; this provider only reads documented files
    receipts = []
    warnings = []
    for directory in paths:
        if directory.is_symlink():
            warnings.append(f"{directory}: symlink directory not read")
            continue
        if not directory.is_dir():
            continue
        try:
            candidates = sorted(directory.glob("*.json"))
        except OSError as exc:
            warnings.append(f"{directory}: could not list: {safe_error(exc)}")
            continue
        for path in candidates:
            try:
                value = json.loads(_read_receipt(path))
                required = ("name", "version", "path", "sha256")
                if not isinstance(value, dict) or not all(key in value for key in required):
                    raise ValueError("missing receipt fields")
                if not all(isinstance(value[key], str) and value[key] for key in required):
                    raise ValueError("receipt fields must be non-empty strings")
                receipt_path = PurePosixPath(value["path"])
                if value.get("schema_version") != 1:
                    raise ValueError("schema_version must be 1")
                if receipt_path.is_absolute() or ".." in receipt_path.parts:
                    raise ValueError("path must be relative and confined")
                if "\0" in value["path"]:
                    raise ValueError("path must not contain NUL")
                try:
                    value["path"].encode("utf-8")
                except UnicodeEncodeError as exc:
                    raise ValueError("path must be valid UTF-8") from exc
                if not isinstance(value["sha256"], str) or not SHA256.fullmatch(value["sha256"]):
                    raise ValueError("invalid sha256")
                receipts.append({key: value[key] for key in ("name", "path", "sha256", "version")})
            except (OSError, ValueError, json.JSONDecodeError, RecursionError) as exc:
                warnings.append(f"{path.name}: skipped malformed receipt: {safe_error(exc)}")
    receipts.sort(key=lambda item: (str(item["name"]), str(item["version"]), str(item["path"])))
    return ok({"receipts": receipts}, warnings)
