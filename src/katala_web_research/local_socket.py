"""Unix listener lifecycle for the optional local model server."""

import os
import socket
import stat
from contextlib import contextmanager, suppress
from pathlib import Path


@contextmanager
def listener(path: Path):
    import fcntl

    # Serialize competing restarts in the worker's private directory.
    with socket.socket(socket.AF_UNIX) as server:
        directory = os.open(path.parent, os.O_RDONLY)
        try:
            fcntl.flock(directory, fcntl.LOCK_EX | fcntl.LOCK_NB)
            try:
                old = path.lstat()
            except FileNotFoundError:
                pass
            else:
                if not stat.S_ISSOCK(old.st_mode) or old.st_uid != os.getuid():
                    raise FileExistsError(path)
                with socket.socket(socket.AF_UNIX) as probe:
                    probe.settimeout(0.2)
                    try:
                        probe.connect(str(path))
                    except ConnectionRefusedError:
                        if os.path.samestat(old, path.lstat()):
                            path.unlink()
                    else:
                        raise FileExistsError(path)
            server.bind(str(path))
            owned = path.lstat()
            os.chmod(path, 0o600)
            server.listen(16)
        finally:
            os.close(directory)
        try:
            yield server
        finally:
            with suppress(FileNotFoundError):
                if os.path.samestat(owned, path.lstat()):
                    path.unlink()
