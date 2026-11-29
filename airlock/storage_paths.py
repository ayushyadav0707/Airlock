"""Refuse shared/unsafe storage targets before creating files or changing modes."""

import stat
from pathlib import Path

from airlock.config import ROOT

DATA_FILES = {
    "airlock.sqlite3",
    "airlock.sqlite3-wal",
    "airlock.sqlite3-shm",
    "airlock.sqlite3-journal",
    ".airlock-demo.json",
    ".airlock-maintenance",
}


def canonical_temporary_directory(path: Path) -> Path:
    """Expand benign Windows short names without silently following reparse paths."""
    absolute = path.absolute()
    for candidate in (absolute, *absolute.parents):
        if candidate.exists() or candidate.is_symlink():
            info = candidate.lstat()
            if candidate.is_symlink() or getattr(info, "st_file_attributes", 0) & getattr(
                stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024
            ):
                raise ValueError("Refused symlink/junction/reparse temporary directory")
    canonical = absolute.resolve(strict=True)
    if not canonical.is_dir():
        raise ValueError("Temporary demo path is not a directory")
    return canonical


def validate_data_directory(path: Path) -> None:
    absolute = path.absolute()
    if absolute in (Path(absolute.anchor), Path.home(), ROOT, ROOT.parent):
        raise ValueError("Refused unsafe data directory root")
    for candidate in (absolute, *absolute.parents):
        if candidate.exists() or candidate.is_symlink():
            info = candidate.lstat()
            if candidate.is_symlink() or getattr(info, "st_file_attributes", 0) & getattr(
                stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024
            ):
                raise ValueError("Refused symlink/junction/reparse data directory")
    if absolute.resolve() != absolute:
        raise ValueError("Data directory must be canonical")
    if absolute.exists():
        if not absolute.is_dir():
            raise ValueError("Data directory is not a directory")
        for entry in absolute.iterdir():
            try:
                info = entry.lstat()
            except FileNotFoundError:
                # SQLite may remove its own transient journals during another
                # legitimate constructor's startup. Unknown names still refuse.
                if entry.name in {
                    "airlock.sqlite3-wal",
                    "airlock.sqlite3-shm",
                    "airlock.sqlite3-journal",
                }:
                    continue
                raise
            if (
                entry.name not in DATA_FILES
                or not stat.S_ISREG(info.st_mode)
                or entry.is_symlink()
                or getattr(info, "st_file_attributes", 0)
                & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024)
            ):
                raise ValueError("Refused populated/shared data directory")
