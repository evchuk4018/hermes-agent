"""Create or validate a private server-owned Stalker SQLite database path."""
import os
from pathlib import Path
import stat


def private_sqlite_path(path):
    path = Path(path).absolute()
    parent = path.parent
    # Do not create state through an existing symlink, even one in the path
    # to the private directory. The profile root is operator-controlled.
    if path.resolve(strict=False) != path:
        raise PermissionError("private Stalker database may not use symlinks")
    parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    info = parent.lstat()
    if not stat.S_ISDIR(info.st_mode):
        raise PermissionError("private Stalker database parent is not a directory")
    if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise PermissionError("private Stalker database directory must be owner-only")
    # Atomic creation, with non-following open; never chmod or truncate an
    # existing file, and never adopt a symlink or multi-link target.
    nofollow = getattr(os, "O_NOFOLLOW", 0)
    # Nonblocking open prevents blocking on an invalid FIFO.
    nonblock = getattr(os, "O_NONBLOCK", 0)
    flags = os.O_RDONLY | nofollow | nonblock
    try:
        fd = os.open(path, flags | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode):
            raise PermissionError("private Stalker database must be a regular file")
        fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise PermissionError("private Stalker database must be a single-link regular file")
        if os.name == "posix" and (info.st_uid != os.getuid() or info.st_mode & 0o077):
            raise PermissionError("private Stalker database must be owner-only")
        if path.is_symlink() or path.resolve(strict=False) != path:
            raise PermissionError("private Stalker database may not use symlinks")
    finally:
        os.close(fd)
    return path
