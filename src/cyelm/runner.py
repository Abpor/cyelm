"""The only gateway for external commands."""

from __future__ import annotations

import os
import subprocess
from collections.abc import Sequence
from dataclasses import dataclass

from cyelm.text import safe_error


@dataclass(frozen=True)
class CommandResult:
    argv: tuple[str, ...]
    returncode: int | None
    stdout: str = ""
    stderr: str = ""
    error: str | None = None

    @property
    def missing(self) -> bool:
        return self.error == "not found"

    @property
    def ok(self) -> bool:
        return self.returncode == 0 and self.error is None


def run_command(argv: Sequence[str], *, timeout: float = 30.0) -> CommandResult:
    """Run a read-only command with deterministic locale and a minimal user environment."""
    args = tuple(str(item) for item in argv)
    environment = {"LC_ALL": "C", "PATH": "/bin:/usr/bin"}
    environment.update({name: os.environ[name] for name in ("HOME", "XDG_RUNTIME_DIR") if name in os.environ})

    def decode(value: bytes | str | None) -> str:
        if value is None:
            return ""
        if isinstance(value, bytes):
            return value.decode("utf-8", errors="replace")
        return value

    try:
        completed = subprocess.run(
            args,
            shell=False,
            capture_output=True,
            text=False,
            timeout=timeout,
            check=False,
            env=environment,
            stdin=subprocess.DEVNULL,
        )
    except FileNotFoundError:
        return CommandResult(args, None, error="not found")
    except subprocess.TimeoutExpired as exc:
        return CommandResult(
            args,
            None,
            stdout=decode(exc.stdout),
            stderr=decode(exc.stderr),
            error=f"timed out after {timeout:g}s",
        )
    except OSError as exc:
        return CommandResult(args, None, error=f"could not execute: {safe_error(exc)}")
    return CommandResult(args, completed.returncode, decode(completed.stdout), decode(completed.stderr))
