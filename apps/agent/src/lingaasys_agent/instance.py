"""One heartbeat owner per state directory; no PID files or credential access."""

import errno
import os
from contextlib import contextmanager
from pathlib import Path


class AgentInstanceError(RuntimeError):
    pass


def _lock(handle):
    handle.seek(0)
    if os.name == "nt":
        import msvcrt

        msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
    else:
        import fcntl

        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


@contextmanager
def heartbeat_instance(state_dir: Path):
    """Hold the same persistent file for console, service and foreground service.

    Closing the handle (including process death) releases the OS lock. Never
    unlink on exit: doing so can split ownership across different file objects.
    This is concurrency control, not protection against privileged tampering.
    """
    handle = None
    try:
        path = state_dir / "heartbeat.lock"
        if path.is_symlink() or path.is_junction():
            raise OSError("Unsafe lock path")
        handle = path.open("a+b")
        handle.seek(0, 2)
        if handle.tell() == 0:
            handle.write(b"\0")
            handle.flush()
        try:
            _lock(handle)
        except OSError as exc:
            if exc.errno in {errno.EACCES, errno.EAGAIN, errno.EDEADLK}:
                raise AgentInstanceError(
                    "[AGENT_ALREADY_RUNNING] Another heartbeat owner holds this state directory; no second loop was started."
                ) from None
            raise
    except OSError:
        if handle is not None:
            handle.close()
        raise AgentInstanceError(
            "[AGENT_LOCK_UNAVAILABLE] Cannot obtain the heartbeat lock; verify the approved state directory and ACLs."
        ) from None
    except BaseException:
        if handle is not None:
            handle.close()
        raise
    try:
        yield
    finally:
        handle.close()
