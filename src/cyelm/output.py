from __future__ import annotations

import errno
import os
import secrets
import stat
from contextlib import suppress
from pathlib import Path

from cyelm.text import safe_error


class OutputError(OSError):
    pass


_LINK_FALLBACK_ERRNOS = {
    getattr(errno, name)
    for name in ("EPERM", "ENOTSUP", "EOPNOTSUPP", "EXDEV", "ENOSYS", "EMLINK")
    if hasattr(errno, name)
}


def write_private(path: str | os.PathLike[str], content: bytes, *, force: bool = False) -> None:
    target = Path(path)
    try:
        target_stat = target.lstat()
    except FileNotFoundError:
        target_stat = None
    except OSError as exc:
        raise OutputError(f"cannot inspect output {safe_error(target)}: {safe_error(exc)}") from exc
    if target_stat is not None:
        if not force:
            raise OutputError(f"output exists (use --force to replace): {safe_error(target)}")
        if not stat.S_ISREG(target_stat.st_mode):
            raise OutputError(f"refusing to replace non-regular output: {safe_error(target)}")

    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    if hasattr(os, "O_NOFOLLOW"):
        flags |= os.O_NOFOLLOW
    descriptor = -1
    temporary: Path | None = None
    try:
        for _ in range(100):
            temporary = target.with_name(f".{target.name}.tmp-{secrets.token_hex(8)}")
            try:
                descriptor = os.open(temporary, flags, 0o600)
                break
            except FileExistsError:
                continue
        else:
            raise OutputError(f"cannot create temporary output for {safe_error(target)}")
        os.fchmod(descriptor, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            descriptor = -1
            handle.write(content)
            handle.flush()
            os.fsync(handle.fileno())

        if force:
            try:
                current = target.lstat()
            except FileNotFoundError:
                current = None
            if current is not None and not stat.S_ISREG(current.st_mode):
                raise OutputError(f"refusing to replace non-regular output: {safe_error(target)}")
            os.replace(temporary, target)
            temporary = None
        else:
            try:
                os.link(temporary, target)
            except FileExistsError as exc:
                raise OutputError(f"output exists (use --force to replace): {safe_error(target)}") from exc
            except OSError as exc:
                if exc.errno not in _LINK_FALLBACK_ERRNOS:
                    raise

                target_descriptor = -1
                target_created = False
                target_complete = False
                try:
                    target_descriptor = os.open(target, flags, 0o600)
                    target_created = True
                    os.fchmod(target_descriptor, 0o600)
                    with os.fdopen(target_descriptor, "wb") as handle:
                        target_descriptor = -1
                        handle.write(content)
                        handle.flush()
                        os.fsync(handle.fileno())
                    target_complete = True
                except FileExistsError as fallback_exc:
                    raise OutputError(f"output exists (use --force to replace): {safe_error(target)}") from fallback_exc
                finally:
                    try:
                        if target_descriptor >= 0:
                            os.close(target_descriptor)
                    finally:
                        if target_created and not target_complete:
                            with suppress(FileNotFoundError):
                                target.unlink()
            else:
                temporary.unlink()
                temporary = None
    except OutputError:
        raise
    except OSError as exc:
        raise OutputError(f"cannot write output {safe_error(target)}: {safe_error(exc)}") from exc
    finally:
        try:
            if descriptor >= 0:
                os.close(descriptor)
        finally:
            if temporary is not None:
                with suppress(FileNotFoundError):
                    temporary.unlink()
