"""Check vendored Mermaid 13.0.0 against the npm tarball, offline.

Run python tools/vendor_mermaid.py mermaid-13.0.0.tgz [--write].
Only missing files may be created. Existing files must match byte for byte.
"""

import argparse
import base64
import gzip
import hashlib
import io
import sys
import tarfile
from pathlib import Path

SRI = (
    "sha512-0Uk8PJOpT+swi1Pl+tuja0rpeBFNpC8KXNQwFqyBvggxR3ywmM6fA4JJDSJCTjFv"
    "PHSjlly7dsuedjHZR4GGIQ=="
)
VENDOR = Path("src/ghostco/browser/vendor")
JS = "package/dist/mermaid.min.js"
LICENSE = "package/LICENSE"
LIMITS = {JS: 16 << 20, LICENSE: 128 << 10}


def artifacts(tarball: Path) -> dict[str, bytes]:
    with tarball.open("rb") as source:
        data = source.read((16 << 20) + 1)
    digest = base64.b64encode(hashlib.sha512(data).digest()).decode("ascii")
    if len(data) > 16 << 20 or "sha512-" + digest != SRI:
        raise ValueError("Mermaid 13.0.0 npm tarball SRI mismatch")

    files = {}
    with tarfile.open(fileobj=io.BytesIO(data), mode="r|gz") as archive:
        for member in archive:
            name = member.name
            if name not in LIMITS:
                continue
            if name in files or not member.isfile() or not 0 < member.size <= LIMITS[name]:
                raise ValueError(f"Invalid or duplicate member: {name}")
            with archive.extractfile(member) as stream:
                files[name] = stream.read(member.size)
    if missing := LIMITS.keys() - files.keys():
        raise ValueError(f"Missing members: {sorted(missing)}")

    # GzipFile writes OS=255 even on Python 3.11. Do not strip upstream notices.
    output = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=output, mtime=0, compresslevel=9) as gz:
        gz.write(files[JS])
    return {"mermaid.min.js.gz": output.getvalue(), "MERMAID-LICENSE.txt": files[LICENSE]}


def install(tarball: Path, root: Path, write: bool = False) -> None:
    expected = artifacts(tarball)
    directory = root / VENDOR
    missing = []
    for name, content in expected.items():
        path = directory / name
        if path.is_symlink():
            raise ValueError(f"Refusing symbolic link: {path}")
        if not path.exists():
            missing.append(path)
        elif path.read_bytes() != content:
            raise ValueError(f"Content mismatch: {path}")
    if missing and not write:
        raise ValueError(f"Missing {missing[0]} (use --write to install)")
    if missing:
        directory.mkdir(parents=True, exist_ok=True)
        for path in missing:
            with path.open("xb") as target:
                target.write(expected[path.name])
    for name, content in expected.items():
        path = directory / name
        actual = path.read_bytes()
        if actual != content:
            raise ValueError(f"Verification failed: {path}")
        print(f"{hashlib.sha256(actual).hexdigest()}  {path}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    parser.add_argument("tarball", type=Path)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--write", action="store_true", help="create missing vendor files")
    args = parser.parse_args(argv)
    try:
        install(args.tarball, args.root, args.write)
    except (OSError, ValueError, tarfile.TarError, EOFError) as exc:
        print(f"vendor_mermaid: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
