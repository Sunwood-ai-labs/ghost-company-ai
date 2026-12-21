"""Install and launch the upstream checkout only on an explicit operator command."""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import io
import os
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time
import zipfile
from contextlib import nullcontext
from pathlib import Path, PurePosixPath

import httpx

from .config import _locks, _path, _private, home_dir
from .native_lock import ARCHIVE, ARCHIVE_HASH, REVISION, TREE_HASH, WHEELS

MISSING = "専用環境がありません。運用PCで ghostco native install を実行してください。"
INFO = f"The Harness 0.93.0 / agent 0.7.0 / {REVISION}"
LIMIT = 48 * 1024**2


def _link(item: os.stat_result) -> bool:
    return stat.S_ISLNK(item.st_mode) or bool(getattr(item, "st_file_attributes", 0) & 1024)


def digest(root: Path) -> str:
    """Hash the full installed payload, including surprise files, without following links."""
    hashes = {}

    def visit(path: Path):
        for entry in path.iterdir():
            s = entry.lstat()
            if _link(s):
                raise ValueError("実行環境にリンクがあります。")
            if stat.S_ISDIR(s.st_mode):
                visit(entry)
            elif stat.S_ISREG(s.st_mode) and s.st_size <= LIMIT:
                with entry.open("rb") as src:
                    hashes[entry.relative_to(root).as_posix()] = hashlib.file_digest(
                        src, "sha256"
                    ).digest()
            else:
                raise ValueError("実行環境に不明なファイルがあります。")

    visit(_path(root))
    tree = hashlib.sha256()
    for name in sorted(hashes):
        tree.update(name.encode() + b"\0" + hashes[name])
    return tree.hexdigest()


def checked(home: Path) -> Path:
    root = _path(home / "native" / "runtime")
    if not root.is_dir():
        raise ValueError(MISSING)
    _private(root.parent)
    if digest(root) != TREE_HASH:
        raise ValueError("純正 Bot の配布物と一致しません。起動を中止しました。")
    return root


def _fetch(url: str, expected: str, path: Path | None) -> bytes:
    if path is None:
        end = time.monotonic() + 75
        with httpx.stream(
            "GET",
            url,
            headers={"Accept-Encoding": "identity"},
            trust_env=False,
            timeout=30,
            follow_redirects=False,
        ) as response:
            response.raise_for_status()
            stream = io.BytesIO()
            for part in response.iter_bytes(65536):
                if stream.tell() + len(part) > LIMIT or time.monotonic() > end:
                    raise ValueError("配布物の取得上限を超えました。")
                stream.write(part)
            data = stream.getvalue()
    else:
        if not path.is_file() or path.stat().st_size > LIMIT:
            raise ValueError("配布物を開けません。")
        with path.open("rb") as f:
            data = f.read(LIMIT + 1)
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("配布物の SHA-256 が一致しません。")
    return data


def _write(root: Path, relative: str, source, executable=False):
    key = PurePosixPath(relative)
    if (
        not key.parts
        or key.is_absolute()
        or ".." in key.parts
        or ":" in relative
        or "\\" in relative
    ):
        raise ValueError("配布物のファイル名が不正です。")
    target = root.joinpath(*key.parts)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("xb") as out:
        shutil.copyfileobj(source, out)
    if executable:
        target.chmod(0o700)


def install(home: Path, archive: Path | None = None, wheels: Path | None = None) -> Path:
    """Only promote a complete tree. A failed install can't touch the user's identities."""
    native = _path(home / "native")
    native.mkdir(mode=0o700, parents=True, exist_ok=True)
    _private(native)
    dest = _path(native / "runtime")
    with _locks(dest):
        if dest.exists():
            return checked(home)
        with tempfile.TemporaryDirectory(dir=native, prefix="install-") as tmp:
            staging = Path(tmp) / "runtime"
            raw = _fetch(ARCHIVE, ARCHIVE_HASH, archive)
            with tarfile.open(mode="r:gz", fileobj=io.BytesIO(raw)) as tar:
                for item in tar:
                    if item.isdir():
                        continue
                    name, sep, rest = item.name.partition("/")
                    if not item.isfile() or name != "the-harness-" + REVISION or not sep:
                        raise ValueError("純正 Bot のアーカイブを確認できません。")
                    with tar.extractfile(item) as file:
                        _write(staging, rest, file, item.mode & 0o111)
            # Carry only pure-Python dependencies. Child hosts inherit the checkout's
            # src directory through upstream's import_roots(), with no pip on lookup.
            for url, sha in WHEELS:
                wheel = wheels / url.rsplit("/", 1)[1] if wheels else None
                with zipfile.ZipFile(io.BytesIO(_fetch(url, sha, wheel))) as bundle:
                    for part in bundle.infolist():
                        if not part.is_dir():
                            with bundle.open(part) as file:
                                _write(staging / "src", part.filename, file)
            if digest(staging) != TREE_HASH:
                raise ValueError("展開後の構成が配布物と一致しません。")
            staging.rename(dest)
    return dest


def _grok_home(folder: Path) -> Path:
    """Grok's npm installer writes the CLI and config outside the npm prefix."""
    base = _path(folder / ".grok")
    for path in (base, _path(base / "bin")):
        if path.exists() and not path.is_dir():
            raise ValueError("Grok の保存先を確認してください。")
    config = _path(base / "config.toml")
    try:
        info = config.lstat()
    except FileNotFoundError:
        return base
    if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        raise ValueError("Grok の設定ファイルを確認してください。")
    return base


def environment(folder: Path) -> dict[str, str]:
    """The operator and DM bridge have distinct homes, caches, config and temp paths."""
    env = {
        k: os.environ[k]
        for k in (
            "PATH",
            "SystemRoot",
            "WINDIR",
            "COMSPEC",
            "PATHEXT",
            "LANG",
            "LC_ALL",
            "TERM",
            "COLORTERM",
            "TERM_PROGRAM",
            "DISPLAY",
            "WAYLAND_DISPLAY",
            "XAUTHORITY",
            "SYSTEMDRIVE",
        )
        if os.environ.get(k)
    }
    folder = _path(folder)
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    _private(folder)
    for key, suffix in {
        "HOME": "",
        "USERPROFILE": "",
        "LOCALAPPDATA": "local",
        "APPDATA": "roaming",
        "XDG_CACHE_HOME": "cache",
        "XDG_CONFIG_HOME": "config",
        "XDG_DATA_HOME": "data",
        "HARNESS_HOME": "packages",
        "HARNESS_DATA": "harness",
        "TMPDIR": "tmp",
        "TMP": "tmp",
        "TEMP": "tmp",
    }.items():
        path = _path(folder / suffix)
        path.mkdir(mode=0o700, exist_ok=True)
        env[key] = str(path)
    env.update(
        PYTHONUTF8="1",
        PYTHONNOUSERSITE="1",
        PYTHONDONTWRITEBYTECODE="1",
        PYTHONSAFEPATH="1",
        GIT_TERMINAL_PROMPT="0",
        GIT_CONFIG_NOSYSTEM="1",
        GIT_CONFIG_GLOBAL=os.devnull,
    )
    return env


# The bootstrap is constant. User text is passed only as argv or data, never interpolated.
_BOOT = """import sys,runpy
sys.path.insert(0,sys.argv.pop(1))
import harness
"""
_RUN = (
    _BOOT
    + """sys.argv[0]='harness'
runpy.run_module('harness',run_name='__main__',alter_sys=True)
"""
)
_RUN_SCRIPT = """sys.argv=sys.argv[1:]
runpy.run_path(sys.argv[0],run_name='__main__')
"""
_SCRIPT = _BOOT + _RUN_SCRIPT
# Only operator scripts need this helper. Expose one packaged file, without
# putting site-packages, the caller's script directory or the cwd on sys.path.
_OPERATOR_SCRIPT = (
    _BOOT
    + """import importlib.util
spec=importlib.util.spec_from_file_location("ghostco_review",sys.argv.pop(1))
module=importlib.util.module_from_spec(spec)
sys.modules[spec.name]=module
spec.loader.exec_module(module)
"""
    + _RUN_SCRIPT
)


def command(
    root: Path, *words: str, script: Path | None = None, operator_sdk: bool = False
) -> list[str]:
    if operator_sdk and script is None:
        raise ValueError("運用者用のスクリプトを指定してください。")
    if script is None and words[:1] == ("chat",):
        script = Path(__file__).with_name("native_terminal.py")
    # Windows venv launchers spawn another Python. The receiver must be able to
    # reap the interpreter itself on cancellation, and -S needs no venv packages.
    executable = getattr(sys, "_base_executable", None) if os.name == "nt" else None
    args = [
        executable or sys.executable,
        "-I",
        "-S",
        "-B",
        "-X",
        "utf8",
        "-c",
        _OPERATOR_SCRIPT if operator_sdk else _SCRIPT if script else _RUN,
        str(root / "src"),
    ]
    if operator_sdk:
        args.append(str(Path(__file__).with_name("source_review.py").resolve(strict=True)))
    if script:
        args.append(str(script.resolve(strict=True)))
    return [*args, *words]


def main(argv: list[str]) -> int:
    # These reports neither load the upstream runtime nor select an identity.
    # Let their own parsers handle paths and evidence without echoing them on errors.
    if argv[:1] == ["capacity"]:
        from . import native_capacity

        return native_capacity.main(argv[1:])
    if argv[:1] == ["capacity-check"]:
        from . import capacity_check

        return capacity_check.main(argv[1:])
    if argv[:1] == ["lessons"]:
        from . import native_lessons

        return native_lessons.main(argv[1:])
    parser = argparse.ArgumentParser(
        prog="ghostco native",
        allow_abbrev=False,
        description="運用PC専用。純正 Ghost Bot での作業には運用者のOS権限が使われます。",
    )
    parser.add_argument(
        "--profile",
        action="append",
        default=[],
        metavar="NAME",
        help="運用者用の保存先を分けます（例 sales）。同じ個体は別セッションの経験も参照します。",
    )
    commands = parser.add_subparsers(dest="action", required=True)
    commands.add_parser("capacity", help="指定した保存先の容量を点検。パス名は報告しません")
    commands.add_parser("capacity-check", help="元の測定値から点検表と警告の報告件数を照合")
    commands.add_parser("lessons", help="原文を含まない指摘の一覧から再発防止の候補を抽出")
    setup = commands.add_parser(
        "install", help="指定版を取得して検証し、専用の保存先に導入", allow_abbrev=False
    )
    setup.add_argument("--archive", type=Path, help="固定コミットのtar.gz")
    setup.add_argument("--wheels", type=Path, help="固定した7個のwheelがあるフォルダ")
    commands.add_parser("check", help="インストールもホスト起動も行わず、保存済みの版を検証")
    console = commands.add_parser(
        "console", help="運用者専用の純正画面をローカルで使う", allow_abbrev=False
    )
    console.add_argument("mode", choices=("serve", "status", "open", "stop"))
    console.add_argument(
        "--idle-seconds", type=int, default=7200, help="操作がないときの終了秒数（10〜86400）"
    )
    for action, hint in (
        ("local", "導入済みの Ollama モデルを運用者用の選択肢に追加"),
        ("probe", "登録済みの Ollama モデルに検査用の短い質問を1回送る"),
        ("acp-check", "このPCの OpenCode を一時起動し、純正 ACP からローカルモデルへ疎通確認"),
    ):
        local = commands.add_parser(action, help=hint, allow_abbrev=False)
        local.add_argument("model", help="タグ付きのモデル名")
        local.add_argument(
            "--origin", default="http://127.0.0.1:11434", help="このPCの Ollama の接続先"
        )
    clone = commands.add_parser(
        "clone", help="運用者の個体を記憶と接続設定を除いて複製。追加の反応は無効"
    )
    clone.add_argument("source")
    clone.add_argument("target")
    run = commands.add_parser("run", help="純正CLIを実行。例  ghostco native run ghost list")
    run.add_argument("args", nargs=argparse.REMAINDER)
    python = commands.add_parser("script", help="信頼する運用者の Python ファイルを純正SDKで実行")
    python.add_argument("file", type=Path)
    python.add_argument("args", nargs=argparse.REMAINDER)
    # Reject unsupported profile combinations before argparse echoes private file names.
    args, extra = parser.parse_known_args(argv)
    if args.profile and (
        len(args.profile) != 1
        or args.action in {"install", "check", "capacity", "capacity-check", "lessons", "acp-check"}
        or not re.fullmatch(r"[a-z][a-z0-9-]{0,31}", args.profile[0])
    ):
        parser.error(
            "--profile は個体を扱う操作で1回だけ指定できます。英小文字で始まる英小文字・数字・ハイフンの32文字以内です。"
        )
    if extra:
        parser.error("使用できない引数があります。ヘルプで指定方法を確認してください。")
    profile = f"operator-{args.profile[0]}" if args.profile else "operator"
    try:
        home = home_dir(create=args.action == "install")
        if args.action == "install":
            install(home, args.archive, args.wheels)
        root = checked(home)
        if args.action in ("install", "check"):
            print(INFO)
            return 0
        if args.action == "acp-check":
            from .native_acp import check

            try:
                check(root, args.model, args.origin)
            except subprocess.TimeoutExpired:
                raise ValueError(
                    "ACP の接続試験が制限時間を超えました。OpenCode と Ollama の応答を確認してください。"
                ) from None
            print(
                f"OpenCode の ACP から {args.model} の応答を確認しました。社員の設定は変わりません。"
            )
            return 0
        folder = _path(home / "native" / profile)
        if (
            args.action == "console"
            and args.mode != "serve"
            and not _path(folder / "harness" / "host" / "host.json").is_file()
        ):
            if args.mode == "status":
                print("stopped")
                return 0
            raise ValueError("管理画面を起動していません。")
        if args.action in {"local", "probe"}:
            from . import ollama_identity

            try:
                digest = asyncio.run(ollama_identity.fingerprint(args.model, base=args.origin))
            except ValueError:
                raise ValueError(
                    "このPCの Ollama で指定のモデルを確認できません。接続先とタグを確認してください。"
                ) from None
            args.file = Path(__file__).with_name("native_local.py")
            args.args = [args.action, args.model, args.origin + "/v1"]
        env = environment(folder)
        if args.action in {"run", "script"} or (args.action == "console" and args.mode == "serve"):
            env["GROK_HOME"] = str(_grok_home(folder))
        if args.action in {"local", "probe"}:
            env["PATH"] = env["TEMP"]
        if args.action == "console":
            args.file = Path(__file__).with_name("native_console.py")
            args.args = [args.mode, str(args.idle_seconds)]
        if args.action == "clone":
            args.file = Path(__file__).with_name("native_clone.py")
            args.args = [args.source, args.target]
            env["PATH"] = env["TEMP"]
        words = args.args
        if words[:1] == ["--"]:
            words = words[1:]
        if args.action == "run" and not words:
            words = ["--help"]
        exclusive = args.action in {"local", "clone"} or (
            args.action == "console" and args.mode == "serve"
        )
        with _locks(folder) if exclusive else nullcontext():
            status = subprocess.run(
                command(
                    root,
                    *words,
                    script=getattr(args, "file", None),
                    operator_sdk=args.action == "script",
                ),
                cwd=folder,
                env=env,
                timeout={"local": 18, "probe": 90}.get(args.action),
                check=False,
            ).returncode
        if args.action == "probe":
            if status or digest != asyncio.run(
                ollama_identity.fingerprint(args.model, base=args.origin)
            ):
                raise ValueError("接続試験に失敗しました。登録名、接続先、応答を確認してください。")
            print(f"運用者用の {args.model} への接続を確認しました。社員の設定は変わりません。")
        return status
    except (
        OSError,
        ValueError,
        RuntimeError,
        httpx.HTTPError,
        subprocess.TimeoutExpired,
        tarfile.TarError,
        zipfile.BadZipFile,
    ) as err:
        print(
            str(err)
            if isinstance(err, (ValueError, RuntimeError))
            else "純正 Bot の導入先、配布物、通信を確認してください。",
            file=sys.stderr,
        )
        return 1
