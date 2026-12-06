from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath
from typing import Any

from cyelm.text import escape_controls, safe_error

SHA256 = re.compile(r"^[0-9a-fA-F]{64}$")
MAX_INPUT_SIZE = 32 * 1024 * 1024


class VerifyError(ValueError):
    pass


def _entry(path: str, expected: str) -> dict[str, str]:
    if not isinstance(path, str) or not path:
        raise VerifyError("entry path must be a non-empty string")
    if "\0" in path:
        raise VerifyError("entry path must not contain NUL")
    try:
        path.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise VerifyError("entry path must be valid UTF-8") from exc
    pure = PurePosixPath(path)
    if pure.is_absolute():
        raise VerifyError(f"absolute paths are not allowed: {path}")
    if ".." in pure.parts:
        raise VerifyError(f"parent traversal is not allowed: {path}")
    if not isinstance(expected, str) or not SHA256.fullmatch(expected):
        raise VerifyError(f"invalid sha256 for {escape_controls(path)}")
    return {"path": path, "sha256": expected.lower()}


def load_entries(path: str | os.PathLike[str]) -> list[dict[str, str]]:
    try:
        with Path(path).open("rb") as handle:
            content = handle.read(MAX_INPUT_SIZE + 1)
        if len(content) > MAX_INPUT_SIZE:
            raise VerifyError("verification input exceeds 32 MiB size limit")
        text = content.decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise VerifyError(f"cannot read verification input: {safe_error(exc)}") from exc
    try:
        value = json.loads(text)
    except RecursionError as exc:
        raise VerifyError("invalid JSON: nesting is too deep") from exc
    except json.JSONDecodeError:
        value = None
    if value is not None:
        if not isinstance(value, dict):
            raise VerifyError("receipt must be a JSON object")
        if value.get("schema_version") != 1:
            raise VerifyError("receipt schema_version must be 1")
        for field in ("name", "version", "path", "sha256"):
            if field not in value:
                raise VerifyError(f"receipt is missing {field}")
        return [_entry(value["path"], value["sha256"])]
    entries = []
    for number, line in enumerate(text.split("\n"), 1):
        line = line.removesuffix("\r")
        if not line.strip():
            continue
        if line.startswith("\\"):
            raise VerifyError(f"escaped checksum line {number} is not supported")
        match = re.fullmatch(r"([0-9a-fA-F]{64})[ \t]+[* ]?(.+)", line)
        if not match:
            raise VerifyError(f"invalid checksum line {number}")
        entries.append(_entry(match.group(2), match.group(1)))
    if not entries:
        raise VerifyError("checksum file contains no entries")
    return entries


def _symlink_status(root: Path, opened_parts: list[str], part: str, directory_fd: int) -> str | None:
    try:
        metadata = os.stat(part, dir_fd=directory_fd, follow_symlinks=False)
    except (OSError, ValueError):
        return None
    if not stat.S_ISLNK(metadata.st_mode):
        return None
    try:
        destination = os.readlink(part, dir_fd=directory_fd)
        candidate = Path(destination) if os.path.isabs(destination) else root.joinpath(*opened_parts, destination)
        candidate.resolve(strict=False).relative_to(root)
    except (OSError, ValueError):
        return "symlink_escape"
    return "unexpected_symlink"


def _result_for_entry(root: Path, root_fd: int, entry: dict[str, str]) -> dict[str, str]:
    path = entry["path"]
    parts = PurePosixPath(path).parts
    if not parts:
        return {"path": path, "status": "not_a_file"}

    directory_fd = os.dup(root_fd)
    opened_parts: list[str] = []
    try:
        directory_flags = os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0)
        for part in parts[:-1]:
            try:
                next_fd = os.open(part, directory_flags, dir_fd=directory_fd)
            except FileNotFoundError:
                return {"path": path, "status": "missing"}
            except (OSError, ValueError) as exc:
                finding = _symlink_status(root, opened_parts, part, directory_fd)
                if finding:
                    return {"path": path, "status": finding}
                if isinstance(exc, OSError) and exc.errno in (getattr(os, "ENOTDIR", 20),):
                    return {"path": path, "status": "not_a_file"}
                return {"error": safe_error(exc), "path": path, "status": "unreadable"}
            os.close(directory_fd)
            directory_fd = next_fd
            opened_parts.append(part)

        leaf = parts[-1]
        leaf_flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        try:
            descriptor = os.open(leaf, leaf_flags, dir_fd=directory_fd)
        except FileNotFoundError:
            return {"path": path, "status": "missing"}
        except (OSError, ValueError) as exc:
            finding = _symlink_status(root, opened_parts, leaf, directory_fd)
            if finding:
                return {"path": path, "status": finding}
            return {"error": safe_error(exc), "path": path, "status": "unreadable"}
        try:
            if not stat.S_ISREG(os.fstat(descriptor).st_mode):
                return {"path": path, "status": "not_a_file"}
            digest = hashlib.sha256()
            while chunk := os.read(descriptor, 1024 * 1024):
                digest.update(chunk)
        except (OSError, ValueError) as exc:
            return {"error": safe_error(exc), "path": path, "status": "unreadable"}
        finally:
            os.close(descriptor)
    finally:
        os.close(directory_fd)

    actual = digest.hexdigest()
    if actual == entry["sha256"]:
        return {"path": path, "status": "ok"}
    return {"actual": actual, "expected": entry["sha256"], "path": path, "status": "mismatch"}


def verify_entries(entries: list[dict[str, str]], root_path: str | os.PathLike[str]) -> dict[str, Any]:
    root = Path(root_path)
    try:
        root = root.resolve(strict=True)
    except OSError as exc:
        raise VerifyError(f"invalid root: {exc}") from exc
    try:
        root_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | getattr(os, "O_NOFOLLOW", 0))
    except OSError as exc:
        raise VerifyError(f"invalid root: {safe_error(exc)}") from exc
    try:
        results = [_result_for_entry(root, root_fd, entry) for entry in sorted(entries, key=lambda item: item["path"])]
    finally:
        os.close(root_fd)
    return {"findings": sum(item["status"] != "ok" for item in results), "results": results}


def verification_text(result: dict[str, Any]) -> str:
    return "".join(f"{item['status']}: {escape_controls(item['path'])}\n" for item in result["results"])
