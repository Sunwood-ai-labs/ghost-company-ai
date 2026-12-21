"""Ghost Company console entry point. Network services are always opt-in."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from contextlib import AsyncExitStack, contextmanager
from importlib.metadata import version
from pathlib import Path

from . import forge_cli, forge_client, forge_config
from .browser import panel
from .config import Settings, home_dir, instance_lock, legacy_ids, migrate, restore
from .harnesses import Registry
from .host import IMAGE, PYTEST_IMAGE, Host
from .ledger import Ledger
from .mattermost import Mattermost
from .model import Model, ModelConfig
from .names import DEFAULT_NAMES, Names
from .office import Office
from .router import Router
from .speakers import STAGES, Speakers


@contextmanager
def transport_tokens():
    """Only the receiving CLI process owns these values, never its child tools."""
    roles = {role: f"GHOSTCO_{role.upper()}_BOT_TOKEN" for role in STAGES}
    names = ("MM_BOT_TOKEN", "GHOSTCO_MM_BOT_TOKEN", "NEKOSHIFT_MM_BOT_TOKEN", *roles.values())
    saved = {key: os.environ.pop(key) for key in names if key in os.environ}
    try:
        yield {role: saved.get(key, "") for role, key in roles.items()}
    finally:
        os.environ.update(saved)


async def serve(
    settings: Settings,
    team: tuple[Path, Path] | None,
    image: str = IMAGE,
    office_path: Path | None = None,
    *,
    speaker_tokens: dict[str, str] | None = None,
    names: Names = DEFAULT_NAMES,
):
    with (
        instance_lock(settings.home, settings.workspace),
        forge_client.credentials(forge_config.optional(settings.home).values()) as repository_keys,
    ):
        if team:
            from .team import Roster, RosterError
            from .workflow import _load_checks

            if team[0].resolve().is_relative_to(settings.workspace):
                raise ValueError("名簿は作業先の外に置いてください。")
            try:
                Roster.load(team[0])
            except RosterError as error:
                # Keep recovery/status available. TeamCase rechecks before any assignment.
                print(f"担当の割り当てを保留します。{error}", file=sys.stderr)
            _load_checks(team[1], settings.workspace)
        harnesses = Registry.optional(settings.home)
        model = harnesses.parent if harnesses else Model(ModelConfig.load(settings.home))
        received = legacy_ids(settings.home, settings.site, settings.owner)
        ledger = Ledger(settings.ledger)
        ledger.import_posts(settings.site, settings.owner, received)
        ledger.recover()
        office = None
        if office_path is not None:
            if not team or office_path.resolve(strict=True).is_relative_to(settings.workspace):
                raise ValueError("部屋の設定は3人構成で、作業先の外に置いてください。")
            office = Office.load(office_path, ledger, settings.site, settings.owner)
        transport = Mattermost(
            settings.site, settings.owner, settings.token, rooms=office.rooms if office else None
        )
        async with AsyncExitStack() as cleanup:
            cleanup.push_async_callback(transport.close)
            host = Host(settings.home / "host", image=image)
            cleanup.callback(host.close)
            speakers = None
            if office and office.speaker_ids:
                speakers = Speakers(
                    settings.site,
                    settings.owner,
                    office.rooms,
                    office.speaker_ids,
                    speaker_tokens or {},
                    names=names,
                )
                cleanup.push_async_callback(speakers.close)
                await speakers.start(await transport.identify())
                if transport.bot_name.lower() in {*speakers.aliases, "research", "dev", "qa"}:
                    raise ValueError("受付 Bot には担当と異なるユーザー名を指定してください。")
            router = Router(
                settings,
                ledger,
                host,
                model,
                transport,
                team=team,
                harnesses=harnesses,
                repository_keys=repository_keys,
                office=office,
                speakers=speakers,
                names=names,
            )
            cleanup.push_async_callback(router.close)
            print("Ghost Company　専用Botで接続を開始します。", flush=True)
            await transport.serve(router.handle)


async def room_template(settings: Settings, channel: str, output: Path | None):
    if output and (
        output.is_symlink()
        or output.resolve().is_relative_to(settings.workspace)
        or output.exists()
    ):
        raise ValueError("作業先の外に新しい設定ファイル名を指定してください。")
    transport = Mattermost(settings.site, settings.owner, settings.token)
    try:
        room = await transport.describe_room(channel)
    finally:
        await transport.close()
    text = json.dumps({"rooms": [room]}, ensure_ascii=False, indent=2)
    if not output:
        print(text)
        return
    with output.open("x", encoding="utf-8") as stream:
        stream.write(text + "\n")
    print("部屋設定の候補を保存しました。全員の ID を確認してから --office に指定してください。")


def parser():
    cli = argparse.ArgumentParser(
        description="Ghost Company | Mattermost から依頼し、本人 DM で実行を承認"
    )
    cli.add_argument(
        "--version", action="version", version="Ghost Company " + version("ghost-company-ai")
    )
    cmd = cli.add_subparsers(dest="command", required=True)
    forge_cli.configure(cmd)
    cmd.add_parser("native", help="純正 Ghost Bot の導入・確認・CLI と SDK の実行")
    cmd.add_parser("ghost", aliases=["agent"], help="専用環境で Ghost Bot を管理")
    demo = cmd.add_parser("demo", help="外部接続なしで承認とファイル作成を試す")
    demo.add_argument("--output", type=Path, help="新規作業フォルダ。省略時は終了後に削除")
    setup = cmd.add_parser("setup", help="モデル接続先を保存")
    setup.add_argument("--base-url", help="Chat Completions のベースURL（/v1 まで）")
    setup.add_argument("--model")
    setup.add_argument("--key-env", default="", help="APIキーを格納する環境変数の名前")
    harness = cmd.add_parser("harness", help="社員ごとの実行先を管理 / Manage employee runtimes")
    ops = harness.add_subparsers(dest="action", required=True)
    register = ops.add_parser("install", help="Register named connections from a local JSON file")
    register.add_argument("file", type=Path)
    register.add_argument(
        "--replace",
        action="store_true",
        help="Replace an existing configuration while the receiver is stopped",
    )
    ops.add_parser("show", help="Show assignments without making a request")
    ops.add_parser("free", help="Refresh the OpenCode catalog and list zero-priced entries")
    choose = ops.add_parser("set", help="Assign an enrolled connection to a role")
    choose.add_argument("role", choices=("single", "research", "dev", "qa"))
    choose.add_argument("alias")
    probe = ops.add_parser("check", help="Send one synthetic question to the selected employee")
    probe.add_argument("role", choices=("single", "research", "dev", "qa"))
    service = cmd.add_parser("serve", help="本人DMで依頼を受け付ける")
    service.add_argument(
        "--runtime",
        choices=("python", "pytest"),
        default="python",
        help="起動前に用意したDocker実行環境",
    )
    service.add_argument(
        "--names", type=Path, help="4人の呼び名の JSON。作業先の外に置いてください"
    )
    roster_names = cmd.add_parser("names", help="呼び名の初期値を表示、または指定した設定を検査")
    roster_names.add_argument("--names", type=Path, help="確認する設定のパス")
    service.add_argument("--roster", type=Path)
    service.add_argument("--checks", type=Path)
    service.add_argument(
        "--office", type=Path, metavar="ROOMS", help="CEO が依頼できる部屋の設定。3人構成でのみ有効"
    )
    avatars = cmd.add_parser("avatars", help="社長、受付、社員3人のアイコンを端末に保存")
    avatars.add_argument("output", type=Path, help="新規ディレクトリ")
    room = cmd.add_parser("room", help="投稿せずに部屋の設定候補を取得")
    room.add_argument("channel_id")
    room.add_argument("--output", type=Path, help="新規 JSON ファイル。省略時は端末に表示")
    review_cmd = cmd.add_parser("review", help="提出された修正案とQA結果をローカルで確認")
    review_cmd.add_argument("job")
    review_cmd.add_argument("patch")
    deliver = cmd.add_parser("prepare-delivery", help="採用済みの版と作業先を照合する")
    deliver.add_argument("job")
    deliver.add_argument("patch")
    deliver.add_argument("--workspace", type=Path, required=True)
    deliver.add_argument("--destination", type=Path, help="指定時のみ別の新規 Git worktree に反映")
    verify_pr = cmd.add_parser("verify-pr", help="公開 PR と検査を手元の HEAD と照合する")
    verify_pr.add_argument("workspace", type=Path)
    verify_pr.add_argument("url")
    control = cmd.add_parser("panel", help="この端末でブラウザ共有設定を開く")
    control.add_argument("--port", type=int, default=8765)
    control.add_argument("--research-uid", type=int)
    control.add_argument("--plain", action="store_true", help="背景の柄を表示しない")
    plugin = cmd.add_parser(
        "plugin", help="Mattermost Web 全体に背景と案内を追加するプラグインを書き出す"
    )
    plugin.add_argument(
        "--server",
        type=Path,
        metavar="PATH",
        help="共有ドライブ用の Linux amd64 実行ファイルを同梱します。省略時はブラウザ版のみ",
    )
    plugin.add_argument("--output", required=True, type=Path, help="新しい .tar.gz ファイル")
    plugin.add_argument("--brand-dir", type=Path, help="system.png と channel.png を含むフォルダ")
    theme = cmd.add_parser(
        "theme", help="Mattermost Web 用の背景を Chromium 拡張機能として書き出す"
    )
    theme.add_argument("--site", required=True, help="対象サイトの HTTPS URL")
    theme.add_argument("--output", required=True, type=Path, help="新しい保存先ディレクトリ")
    theme.add_argument("--image", type=Path, help="独自の PNG。省略時は同梱の Ghost 柄")
    receipt = cmd.add_parser("export-receipts", help="停止済みのSQLiteコピーから受信IDだけを抽出")
    receipt.add_argument("source", type=Path)
    receipt.add_argument("target", type=Path)
    receipt.add_argument("--table", required=True)
    receipt.add_argument("--site-column", default="site")
    receipt.add_argument("--owner-column", default="owner")
    receipt.add_argument("--post-column", default="post_id")
    for name in ("migrate", "restore"):
        sub = cmd.add_parser(name, help="停止中の旧設定を移行・復元")
        sub.add_argument("source", type=Path)
        sub.add_argument("target", type=Path)
    return cli


def main():
    if os.name == "posix":
        os.umask(0o077)
    if sys.argv[1:2] == ["native"]:
        from .native import main as native

        return native(sys.argv[2:])
    if sys.argv[1:2] in (["ghost"], ["agent"]):
        from .upstream import main as manage

        return manage(sys.argv[2:])
    args = parser().parse_args()
    try:
        if args.command == "demo":
            from .demo import demo

            asyncio.run(demo(args.output))
        elif args.command == "repo":
            forge_cli.manage(args, home_dir())
        elif args.command == "harness":
            from .harnesses import manage

            asyncio.run(manage(args))
        elif args.command == "setup":
            endpoint = (
                args.base_url
                or input("API ベース URL [http://127.0.0.1:11434/v1] ").strip()
                or "http://127.0.0.1:11434/v1"
            )
            model = args.model or input("モデル名 ").strip()
            config = ModelConfig(endpoint, model, args.key_env)
            config.save(home_dir())
            print(
                "接続設定を保存しました。依頼、実行結果、共有を許可した資料が選択したモデルに送信されます。接続は未確認です。"
            )
        elif args.command == "serve":
            if bool(args.roster) != bool(args.checks):
                raise ValueError("3人構成では --roster と --checks の両方を指定してください。")
            if args.office and not args.roster:
                raise ValueError("--office には --roster と --checks が必要です。")
            team = (args.roster, args.checks) if args.roster else None
            image = PYTEST_IMAGE if args.runtime == "pytest" else IMAGE
            settings = Settings.environment()
            if args.names and args.names.resolve(strict=True).is_relative_to(settings.workspace):
                raise ValueError("呼び名の設定は作業先の外に置いてください。")
            names = Names.load(args.names) if args.names else Names()
            with transport_tokens() as tokens:
                asyncio.run(
                    serve(settings, team, image, args.office, speaker_tokens=tokens, names=names)
                )
        elif args.command == "names":
            names = Names.load(args.names) if args.names else Names()
            print(json.dumps(names.mapping, ensure_ascii=False, indent=2))
        elif args.command == "avatars":
            from .avatars import export

            with transport_tokens():
                asyncio.run(export(args.output))
            print("社長、受付、社員のアイコン5点を保存しました。アップロードはしていません。")
        elif args.command == "room":
            asyncio.run(room_template(Settings.environment(), args.channel_id, args.output))
        elif args.command == "review":
            from .review import review

            home = home_dir()
            job = args.job.removeprefix("J-")
            print(review(home, job, args.patch, require_submitted=True))
        elif args.command == "prepare-delivery":
            from .delivery import prepare

            print(
                prepare(
                    home_dir(),
                    args.workspace,
                    args.job.removeprefix("J-"),
                    args.patch,
                    args.destination,
                )
            )
        elif args.command == "verify-pr":
            from .pull_evidence import verify

            print(verify(args.workspace, args.url))
        elif args.command == "panel":
            with transport_tokens():
                panel(home_dir(), args.port, args.research_uid, plain=args.plain)
        elif args.command == "plugin":
            from .plugin import export

            export(args.output, brand_dir=args.brand_dir, server=args.server)
            print("プラグインを書き出しました", args.output)
        elif args.command == "theme":
            from .theme import create

            create(args.site, args.output, args.image)
            print(
                "背景の拡張機能を保存しました。ブラウザの拡張機能画面でこのフォルダーを読み込んでください。"
            )
        elif args.command == "export-receipts":
            from .receipts import export_receipts

            count = export_receipts(
                args.source,
                args.target,
                table=args.table,
                site=args.site_column,
                owner=args.owner_column,
                post=args.post_column,
            )
            print(f"受信済み投稿 {count} 件を書き出しました。旧台帳と照合してください。")
        elif args.command == "migrate":
            print("退避先", migrate(args.source, args.target))
        elif args.command == "restore":
            print("復元先", restore(args.source, args.target))
    except KeyboardInterrupt:
        return 130
    except (ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
        return 2
    except (EOFError, OSError):
        print("接続先、入力またはファイルの権限を確認してください。", file=sys.stderr)
        return 2
    return 0
