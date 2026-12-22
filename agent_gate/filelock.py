"""An exclusive lock on an open file, across threads and processes."""

import contextlib
import os
import time

try:
    import msvcrt
except ImportError:
    import fcntl
    msvcrt = None

_TIMEOUT = 10  # seconds
# Windows locks are mandatory, so lock one byte far away from the file's content.
_OFFSET = 2**31 - 2


def _try_lock(fd):
    if msvcrt:
        os.lseek(fd, _OFFSET, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(fd):
    if msvcrt:
        os.lseek(fd, _OFFSET, os.SEEK_SET)
        msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
    else:
        fcntl.flock(fd, fcntl.LOCK_UN)


@contextlib.contextmanager
def locked(f):
    """Lock an unbuffered file; OSError after the timeout."""
    deadline = time.monotonic() + _TIMEOUT
    while True:
        try:
            _try_lock(f.fileno())
            break
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.01)
    try:
        yield
    finally:
        _unlock(f.fileno())
