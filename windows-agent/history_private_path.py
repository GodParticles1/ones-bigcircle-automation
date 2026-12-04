"""Bounded local history file reads, independent of transport and Spool."""
from pathlib import Path
import stat


def require(test, reason):
    if not test:
        raise ValueError(reason)


def local_root(path):
    path = Path(path).absolute()
    require(".." not in path.parts and not path.drive.startswith(("\\\\", "//")), "LOCAL_DIRECTORY_REQUIRED")
    for directory in (path, *path.parents):
        if directory.exists():
            info = directory.lstat()
            require(stat.S_ISDIR(info.st_mode) and not getattr(info, "st_file_attributes", 0)
                    & stat.FILE_ATTRIBUTE_REPARSE_POINT, "PRIVATE_DIRECTORY_REQUIRED")
    return path


def read_leaf(directory, name, limit):
    # The caller selects the private directory; only fixed single-component names are used.
    path = directory / name
    info = path.lstat()
    require(stat.S_ISREG(info.st_mode) and not getattr(info, "st_file_attributes", 0)
            & stat.FILE_ATTRIBUTE_REPARSE_POINT, "FILE_NOT_REGULAR")
    require(info.st_size <= limit, "FILE_TOO_LARGE")
    with path.open("rb") as stream:
        data = stream.read(limit + 1)
    require(len(data) <= limit, "FILE_TOO_LARGE")
    return data
