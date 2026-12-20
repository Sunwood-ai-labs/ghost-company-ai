"""Compare the wheel payload with tracked files in the source checkout."""

import argparse
import lzma
import stat
import struct
import subprocess
import sys
import zlib
from pathlib import Path
from zipfile import BadZipFile, ZipFile


def check(root: Path, wheel: Path) -> list[str]:
    try:
        tracked = subprocess.check_output(
            ["git", "ls-files", "-z", "--", "src/ghostco/"],
            cwd=root,
            stderr=subprocess.PIPE,
            timeout=15,
        )
        expected = {
            path.removeprefix("src/")
            for path in tracked.decode("utf-8").split("\0")
            if path.startswith("src/ghostco/")
        }
    except (OSError, subprocess.SubprocessError, UnicodeError) as exc:
        return [f"git ls-files failed: {exc}"]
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
                try:
                    source = (root / "src" / name).read_bytes()
                except OSError as exc:
                    errors.append(f"Cannot read src/{name}: {exc}")
                    continue
                if member.file_size != len(source) or archive.read(member) != source:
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
    errors.extend(f"Missing file: {name}" for name in sorted(expected - seen))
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
