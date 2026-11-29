"""Read-only verification of a pristine extracted review packet, including extras."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
from pathlib import Path, PurePosixPath


def unique(pairs: list) -> dict:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate manifest key")
        result[key] = value
    return result


def ordinary(path: Path, *, directory: bool = False):
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & getattr(
        stat, "FILE_ATTRIBUTE_REPARSE_POINT", 1024
    ):
        raise ValueError("Refused symlink or reparse path")
    if not (stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)):
        raise ValueError("Expected ordinary file/directory")
    return info


def verify(directory: Path) -> int:
    root = directory.absolute()
    for parent in (root, *root.parents):
        ordinary(parent, directory=True)
    manifest = root / "REVIEW_MANIFEST.json"
    ordinary(manifest)
    data = json.loads(manifest.read_text(encoding="utf8"), object_pairs_hook=unique)
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict) or not data["files"]:
        raise ValueError("Missing manifest file inventory")
    entries = data["files"]
    expected_files = {"REVIEW_MANIFEST.json"}
    expected_dirs = set()
    folded = set()
    for name, entry in entries.items():
        if not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9_.\-/]+", name):
            raise ValueError("Unsafe manifest path")
        path = PurePosixPath(name)
        if (
            path.is_absolute()
            or str(path) != name
            or any(part in (".", "..") or part.endswith(".") for part in path.parts)
            or name == "REVIEW_MANIFEST.json"
        ):
            raise ValueError("Unsafe or self-referential manifest path")
        if name.casefold() in folded:
            raise ValueError("Case-colliding manifest paths")
        folded.add(name.casefold())
        if (
            not isinstance(entry, dict)
            or type(entry.get("bytes")) is not int
            or entry["bytes"] < 0
            or not isinstance(entry.get("sha256"), str)
            or not re.fullmatch(r"[0-9a-f]{64}", entry["sha256"])
        ):
            raise ValueError("Invalid manifest size/hash")
        expected_files.add(name)
        expected_dirs.update(str(parent) for parent in path.parents if str(parent) != ".")

    actual_files = set()
    actual_dirs = set()

    def scan(folder: Path) -> None:
        with os.scandir(folder) as children:
            for child in children:
                path = Path(child.path)
                name = path.relative_to(root).as_posix()
                info = path.lstat()
                is_directory = stat.S_ISDIR(info.st_mode)
                ordinary(path, directory=is_directory)
                if is_directory:
                    if name not in expected_dirs:
                        raise ValueError("Unlisted directory: " + name)
                    actual_dirs.add(name)
                    scan(path)
                else:
                    if name not in expected_files:
                        raise ValueError("Unlisted file: " + name)
                    actual_files.add(name)

    scan(root)
    if actual_files != expected_files or actual_dirs != expected_dirs:
        raise ValueError("Missing manifest file/directory")
    for name, entry in entries.items():
        path = root.joinpath(*PurePosixPath(name).parts)
        if ordinary(path).st_size != entry["bytes"]:
            raise ValueError("Size mismatch: " + name)
        digest = hashlib.sha256()
        with path.open("rb") as stream:
            for chunk in iter(lambda: stream.read(65536), b""):
                digest.update(chunk)
        if digest.hexdigest() != entry["sha256"]:
            raise ValueError("Hash mismatch: " + name)
    return len(entries)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", nargs="?", type=Path, default=Path.cwd())
    args = parser.parse_args()
    try:
        count = verify(args.directory)
    except (OSError, ValueError, UnicodeError, RecursionError) as error:
        parser.exit(1, "Packet verification refused: " + str(error) + "\n")
    print(
        f"Verified {count} listed files and exact directory inventory. This is not an independent review or freeze attestation."
    )


if __name__ == "__main__":
    main()
