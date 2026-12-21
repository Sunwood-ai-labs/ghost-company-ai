"""Compare the wheel payload with the package committed at HEAD."""

import argparse
import hashlib
import lzma
import stat
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from zipfile import BadZipFile, ZipFile


def _committed(root: Path) -> dict[str, tuple[int, str]]:
    # Git may report a clean tree when the working copy contains CRLF.
    tree = subprocess.check_output(
        ["git", "ls-tree", "-rzl", "--full-tree", "HEAD", "--", "src/ghostco/"],
        cwd=root,
        stderr=subprocess.PIPE,
        timeout=15,
    )
    files = {}
    for row in tree.decode("utf-8").split("\0"):
        if not row:
            continue
        meta, path = row.split("\t", 1)
        mode, kind, oid, size = meta.split()
        if (
            mode not in {"100644", "100755"}
            or kind != "blob"
            or not path.startswith("src/ghostco/")
            or len(oid) not in {40, 64}
        ):
            raise ValueError(f"Unexpected package entry: {path!r}")
        files[path.removeprefix("src/")] = int(size), oid
    return files


def _matches_blob(data: bytes, oid: str) -> bool:
    # Use the repository's object format, including Git's type and size prefix.
    algorithm = "sha1" if len(oid) == 40 else "sha256"
    blob = hashlib.new(algorithm, usedforsecurity=False)
    blob.update(f"blob {len(data)}\0".encode("ascii"))
    blob.update(data)
    return blob.hexdigest() == oid


def check(root: Path, wheel: Path) -> list[str]:
    try:
        expected = _committed(root)
    except (OSError, subprocess.SubprocessError, ValueError) as exc:
        return [f"Cannot read package at HEAD: {exc}"]
    if not expected:
        return ["No tracked files under src/ghostco/"]

    errors = []
    seen = set()
    try:
        with ZipFile(wheel) as archive:
            for member in archive.infolist():
                name = member.orig_filename
                parts = name.removesuffix("/").split("/")
                if (
                    name != member.filename
                    or "\\" in name
                    or ":" in name
                    or any(part in {"", ".", ".."} for part in parts)
                    or stat.S_ISLNK(member.external_attr >> 16)
                ):
                    errors.append(f"Unsafe wheel entry: {name!r}")
                    continue
                if name in seen:
                    errors.append(f"Duplicate wheel entry: {name}")
                    continue
                seen.add(name)
                metadata = parts[0].endswith(".dist-info") and parts[0] != ".dist-info"
                if member.is_dir():
                    if member.file_size or not (
                        metadata or any(path.startswith(name) for path in expected)
                    ):
                        errors.append(f"Unexpected directory: {name}")
                    else:
                        archive.read(member)
                    continue
                if metadata and len(parts) > 1:
                    # Consume metadata for CRC validation without retaining it in memory.
                    with archive.open(member) as stream:
                        for _ in iter(lambda: stream.read(65536), b""):
                            pass
                    continue
                if name not in expected:
                    errors.append(f"Unexpected file: {name}")
                    continue
                if not (root / "src" / name).is_file():
                    errors.append(f"Missing source: src/{name}")
                    continue
                size, oid = expected[name]
                if member.file_size != size or not _matches_blob(archive.read(member), oid):
                    errors.append(f"Content mismatch: {name}")
    except (
        BadZipFile,
        OSError,
        EOFError,
        RuntimeError,
        ValueError,
        struct.error,
        zlib.error,
        lzma.LZMAError,
    ) as exc:
        return [f"Invalid wheel {wheel}: {exc}"]
    errors.extend(f"Missing file: {name}" for name in sorted(expected.keys() - seen))
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("wheel", type=Path)
    args = parser.parse_args()
    errors = check(Path(__file__).resolve().parents[1], args.wheel)
    for error in errors:
        print(error, file=sys.stderr)
    return int(bool(errors))


if __name__ == "__main__":
    raise SystemExit(main())
