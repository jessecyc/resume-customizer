"""Files that another program holds for a moment. A virus scanner, an indexer or a synchronising program opens a new or changed
file, and Windows then lets nobody read, rename or replace it: a second later it does. Tried again here before it is given up."""
from __future__ import annotations

import hashlib
import os
import time
from pathlib import Path

READ = (0.2, 0.6)                   # seconds between the tries: reading (a page may be waiting for it) …
MOVE = (0.1, 0.3, 1.0, 3.0)         # … and renaming or replacing what was paid for
_sha: dict[str, tuple] = {}         # path -> (its time and size, its fingerprint)


def patiently(do, waits: tuple = MOVE, on: type[OSError] = PermissionError):
    for wait in (*waits, None):
        try:
            return do()
        except FileNotFoundError:
            raise
        except on:
            if wait is None:
                raise
            time.sleep(wait)


def read(path: Path) -> bytes:
    return patiently(path.read_bytes, READ, OSError)


def move(a: Path, b: Path) -> None:
    """A file or a folder renamed; a file that is there already is replaced as a whole."""
    patiently(lambda: os.replace(a, b))


def sha(path: Path) -> str:
    """The SHA-256 of a file, computed once for each state of it."""
    st = path.stat()
    state = (st.st_mtime_ns, st.st_size)
    if _sha.get(str(path), (None,))[0] != state:
        _sha[str(path)] = (state, hashlib.sha256(read(path)).hexdigest())
    return _sha[str(path)][1]
