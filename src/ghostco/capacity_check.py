"""Check a claimed warning count against a trusted snapshot and the report it produced."""

import hashlib
import json
import os
import re
import stat
import sys
from datetime import datetime

from . import native_capacity as capacity

_LIMIT = 16_384


def _unique(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError
    return result


def _measurement(packet: bytes) -> tuple[dict, bytes]:
    if not 0 < len(packet) <= _LIMIT:
        raise ValueError
    original = json.loads(packet.decode("utf-8"), object_pairs_hook=_unique)
    if not isinstance(original, dict):
        raise TypeError
    threshold = original["min_free_percent"]
    rows = original["volumes"]
    if type(threshold) is not int or not 1 <= threshold <= 99:
        raise ValueError
    if not isinstance(rows, list) or not 1 <= len(rows) <= 16:
        raise ValueError

    # Volume order is the order of first occurrence. A repeated path uses
    # another input number in the same row, never a second capacity reading.
    inputs = []
    volumes = []
    for row in rows:
        if not isinstance(row, dict):
            raise TypeError
        refs = row["inputs"]
        if not isinstance(refs, list) or not 1 <= len(refs) <= 16:
            raise ValueError
        if any(type(i) is not int or not 1 <= i <= 16 for i in refs):
            raise ValueError
        if refs != sorted(refs) or (volumes and refs[0] <= volumes[-1]["inputs"][0]):
            raise ValueError
        inputs.extend(refs)
        volumes.append(capacity.volume_row(refs, row["total_bytes"], row["free_bytes"], threshold))
    if len(inputs) > 16 or sorted(inputs) != list(range(1, len(inputs) + 1)):
        raise ValueError

    data = capacity.summarize(volumes, threshold)
    stamp = original["report_utc"]
    if not isinstance(stamp, str) or len(stamp) != 23:
        raise ValueError
    if datetime.strptime(stamp, capacity.REPORT_TIME).strftime(capacity.REPORT_TIME) != stamp:
        raise ValueError
    expected = capacity.render_report(data, stamp)
    data.update(report_utc=stamp, report_sha256=hashlib.sha256(expected).hexdigest())
    # Python considers True, 1 and 1.0 equal. Compare JSON scalar types as well.
    if json.dumps(data, sort_keys=True) != json.dumps(original, sort_keys=True):
        raise ValueError
    return data, expected


def _check_file(name: str, expected: bytes) -> None:
    path = capacity.report_path(name)
    saved = path.lstat()
    if (
        not stat.S_ISREG(saved.st_mode)
        or saved.st_nlink != 1
        or saved.st_size != len(expected)
        or getattr(saved, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise ValueError
    flags = os.O_RDONLY | getattr(os, "O_BINARY", 0) | getattr(os, "O_NONBLOCK", 0)
    flags |= getattr(os, "O_NOFOLLOW", 0)
    with os.fdopen(os.open(path, flags), "rb") as stream:
        actual = os.fstat(stream.fileno())
        if not os.path.samestat(saved, actual) or actual.st_nlink != 1:
            raise ValueError
        if stream.read(len(expected) + 1) != expected or not os.path.samestat(actual, path.lstat()):
            raise ValueError


def main(argv: list[str]) -> int:
    parser = capacity._Parser(
        prog="ghostco native capacity-check",
        description="標準入力に元の点検 JSON を渡します。測定や外部送信は行いません。",
        allow_abbrev=False,
    )
    parser.add_argument("report", metavar="NAME.md", help="現在のフォルダにある点検表")
    parser.add_argument(
        "--warnings", action="append", required=True, metavar="N", help="報告された警告件数"
    )
    parser.add_argument("--json", action="store_true")
    try:
        args = parser.parse_args(argv)
        (claim,) = args.warnings
        if not re.fullmatch(r"[0-9]{1,9}", claim) or sys.stdin is None or sys.stdin.isatty():
            raise ValueError
        claimed = int(claim)
        data, expected = _measurement(sys.stdin.buffer.read(_LIMIT + 1))
        _check_file(args.report, expected)
    except SystemExit as exc:
        return int(exc.code)
    except (ValueError, TypeError, KeyError, OSError, OverflowError, RecursionError):
        print(
            "照合できません。元の測定 JSON、点検表、報告件数を確認してください。",
            file=sys.stderr,
        )
        return 2
    computed = data["warning_count"]
    match = claimed == computed
    if args.json:
        print(
            json.dumps(
                {
                    "match": match,
                    "computed": computed,
                    "claimed": claimed,
                    "report_sha256": data["report_sha256"],
                    "report_utc": data["report_utc"],
                }
            )
        )
    elif match:
        print(f"一致しました。点検時の警告は{computed}件です。")
    else:
        print(f"件数が不一致です。点検時の警告は{computed}件、報告は{claimed}件です。")
    return 0 if match else 1
