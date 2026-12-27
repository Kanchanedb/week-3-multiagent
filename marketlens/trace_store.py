"""Optional local archive for completed, sanitized Trajectory snapshots."""

import json
import os
import re
import stat
from contextlib import ExitStack, suppress
from pathlib import Path
from uuid import uuid4

TRACE_DIR = Path(__file__).resolve().parents[1] / ".marketlens" / "traces"


class TraceStoreError(Exception):
    """A display-safe error that excludes paths and trace content."""


def save_trace(snapshot: dict) -> Path:
    """Publish once without following links or replacing an existing run."""
    run = snapshot.get("run_id")
    if (
        type(snapshot.get("schema")) is not int
        or snapshot["schema"] != 1
        or snapshot.get("status") not in ("complete", "partial", "failed")
        or not isinstance(run, str)
        or not re.fullmatch("[0-9a-f]{32}", run)
    ):
        raise TraceStoreError("Only completed MarketLens traces can be archived.")
    name = f"{run}.json"
    try:
        payload = (
            json.dumps(snapshot, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False) + "\n"
        ).encode()
        with ExitStack() as stack:
            # Open both private directories by descriptor, including on duplicate saves.
            flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
            TRACE_DIR.parent.mkdir(mode=0o700, exist_ok=True)
            parent = os.open(TRACE_DIR.parent, flags)
            stack.callback(os.close, parent)
            with suppress(FileExistsError):
                os.mkdir(TRACE_DIR.name, 0o700, dir_fd=parent)
            folder = os.open(TRACE_DIR.name, flags, dir_fd=parent)
            stack.callback(os.close, folder)
            if os.fstat(folder).st_mode & 0o077:
                raise TraceStoreError("Restrict the trace folder to the current user.")
            tmp = f".{uuid4().hex}.tmp"
            fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600, dir_fd=folder)
            stack.callback(os.unlink, tmp, dir_fd=folder)
            with os.fdopen(fd, "wb") as output:
                output.write(payload)
            try:
                os.link(tmp, name, src_dir_fd=folder, dst_dir_fd=folder, follow_symlinks=False)
            except FileExistsError:
                # Rejoining a Streamlit run can submit the same snapshot twice.
                fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=folder)
                with os.fdopen(fd, "rb") as saved:
                    mode = os.fstat(fd).st_mode
                    if not stat.S_ISREG(mode) or mode & 0o077 or saved.read(len(payload) + 1) != payload:
                        raise TraceStoreError("A different or unsafe trace exists for this run.") from None
    except (AttributeError, NotImplementedError, OSError, TypeError, ValueError):
        raise TraceStoreError(
            "Could not archive the trace privately. Check local file permissions."
        ) from None
    return TRACE_DIR / name
