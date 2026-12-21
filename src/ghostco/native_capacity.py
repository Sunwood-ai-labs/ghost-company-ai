"""Read capacity for operator-selected local paths without loading runtime state."""

import argparse
import hashlib
import json
import os
import re
import shutil
import stat
import sys
import tempfile
from datetime import UTC, datetime
from pathlib import Path, PureWindowsPath


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse diagnostics can include private input paths.
        raise ValueError


def _local_drive(drive: str) -> str:
    import ctypes

    device = ctypes.create_unicode_buffer(1024)
    kernel = ctypes.windll.kernel32
    if not kernel.QueryDosDeviceW(drive, device, len(device)):
        raise OSError
    # Exclude redirectors and SUBST aliases before accessing the drive root.
    if not re.fullmatch(r"\\Device\\HarddiskVolume[0-9]+", device.value, re.IGNORECASE):
        raise OSError
    if kernel.GetDriveTypeW(drive + "\\") not in (2, 3, 6):
        raise OSError
    return device.value.casefold()


def _volume(raw: str) -> tuple[Path, int | str]:
    if not raw or "\0" in raw:
        raise ValueError
    path = Path(raw)
    drive_id = None
    if os.name == "nt":
        if raw.replace("/", "\\").startswith("\\\\") or (path.drive and not path.root):
            raise ValueError
        if PureWindowsPath(raw).is_reserved():
            raise ValueError
    if not path.is_absolute():
        path = Path.cwd() / path
    if os.name == "nt":
        if not re.fullmatch("[A-Za-z]:", path.drive):
            raise ValueError
        drive_id = _local_drive(path.drive)

    current = Path(path.anchor)
    info = os.lstat(current)
    for part in path.parts[1:]:
        if not stat.S_ISDIR(info.st_mode):
            raise ValueError
        if part == "..":
            current = current.parent
        else:
            if os.name == "nt" and (
                ":" in part or part.endswith((" ", ".")) or PureWindowsPath(part).is_reserved()
            ):
                raise ValueError
            current /= part
        if os.name == "nt":
            # lstat may resolve reparse tags other than name surrogates.
            import ctypes

            attributes = ctypes.windll.kernel32.GetFileAttributesW(str(current))
            if attributes == -1 or attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise ValueError
        info = os.lstat(current)
        if stat.S_ISLNK(info.st_mode) or (
            getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
        ):
            raise ValueError
    # Windows disk_usage expects a directory. POSIX files may be bind mounts.
    if os.name == "nt" and not stat.S_ISDIR(info.st_mode):
        current = current.parent
    return current, drive_id if drive_id is not None else info.st_dev


REPORT_TIME = "%Y-%m-%d %H:%M:%S UTC"


def volume_row(inputs: list[int], total: int, free: int, threshold: int) -> dict:
    if (
        type(total) is not int
        or type(free) is not int
        or not 0 <= free <= total < 2**64
        or not total
    ):
        raise ValueError
    return {
        "inputs": inputs,
        "total_bytes": total,
        "free_bytes": free,
        "warning": free * 100 < threshold * total,
    }


def _report(paths: list[str], threshold: int) -> dict:
    groups = {}
    for index, raw in enumerate(paths, 1):
        path, key = _volume(raw)
        groups.setdefault(key, (path, []))[1].append(index)

    volumes = []
    for path, inputs in groups.values():
        usage = shutil.disk_usage(path)
        volumes.append(volume_row(inputs, usage.total, usage.free, threshold))
    return summarize(volumes, threshold)


def summarize(volumes: list[dict], threshold: int) -> dict:
    return {
        "version": 1,
        "min_free_percent": threshold,
        "volumes": volumes,
        "total_bytes": sum(row["total_bytes"] for row in volumes),
        "free_bytes": sum(row["free_bytes"] for row in volumes),
        "warning_count": sum(row["warning"] for row in volumes),
    }


def _markdown(data: dict) -> str:
    lines = [
        "| 入力番号 | 総容量 (GiB) | 空き (GiB) | 空き率 | 状態 |",
        "|---|---:|---:|---:|---|",
    ]
    for row in data["volumes"]:
        refs = ", ".join(map(str, row["inputs"]))
        total, free = row["total_bytes"], row["free_bytes"]
        status = "警告" if row["warning"] else "正常"
        lines.append(
            f"| {refs} | {total / 2**30:.2f} | {free / 2**30:.2f} | {free / total:.2%} | {status} |"
        )
    lines.append(
        f"\n合計 {data['total_bytes'] / 2**30:.2f} GiB、"
        f"空き {data['free_bytes'] / 2**30:.2f} GiB、"
        f"警告 {data['warning_count']} 件（空き率 {data['min_free_percent']}% 未満）"
    )
    return "\n".join(lines)


def report_path(name: str) -> Path:
    if not re.fullmatch(r"[\w-]{1,80}\.md", name) or PureWindowsPath(name).is_reserved():
        raise ValueError
    folder, _ = _volume(".")
    return folder / name


def render_report(data: dict, timestamp: str) -> bytes:
    return f"# 容量点検\n\n確認日時　{timestamp}\n\n{_markdown(data)}\n".encode()


def _write_report(name: str, data: dict) -> dict:
    destination = report_path(name)
    timestamp = datetime.now(UTC).strftime(REPORT_TIME)
    content = render_report(data, timestamp)
    # Publish only complete reports, with exclusive creation even across concurrent calls.
    with tempfile.TemporaryDirectory(dir=destination.parent) as stage:
        with tempfile.NamedTemporaryFile(dir=stage, delete=False) as file:
            file.write(content)
        if os.name == "nt":
            Path(file.name).rename(destination)
        else:
            os.link(file.name, destination)
    return {"report_utc": timestamp, "report_sha256": hashlib.sha256(content).hexdigest()}


def main(argv: list[str]) -> int:
    parser = _Parser(prog="ghostco native capacity", allow_abbrev=False)
    parser.add_argument("paths", nargs="*", metavar="PATH")
    parser.add_argument("--min-free-percent", type=int, default=15)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--report", metavar="NAME.md", help="現在のフォルダに新しい点検表を保存")
    try:
        args = parser.parse_intermixed_args(argv)
        if len(args.paths) > 16 or not 1 <= args.min_free_percent <= 99:
            raise ValueError
        data = _report(args.paths or ["."], args.min_free_percent)
        if args.report is not None:
            data.update(_write_report(args.report, data))
    except SystemExit as exc:
        return int(exc.code)
    except (OSError, ValueError, OverflowError):
        print(
            "引数と保存先を確認してください。点検表には新しい名前を指定してください。",
            file=sys.stderr,
        )
        return 2
    print(json.dumps(data) if args.json else _markdown(data))
    return 0
