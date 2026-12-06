from __future__ import annotations

import os
import re


def escape_controls(value: object) -> str:
    """Render text without terminal control characters."""
    text = str(value).encode("utf-8", errors="backslashreplace").decode("utf-8")
    return "".join(f"\\x{ord(char):02x}" if ord(char) < 0x20 or 0x7F <= ord(char) <= 0x9F else char for char in text)


def redact_home(value: object) -> str:
    """Redact an absolute HOME prefix wherever it occurs in an error string."""
    text = str(value)
    home = os.environ.get("HOME")
    if not home or not os.path.isabs(home) or home == os.sep:
        return text
    return re.sub(re.escape(home.rstrip(os.sep)) + r"(?=$|[/\\])", "~", text)


def safe_error(value: object) -> str:
    return escape_controls(redact_home(value))
