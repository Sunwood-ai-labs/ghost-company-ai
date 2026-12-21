"""Manage local GitHub and Gitea registrations and check remote identity."""

import argparse
import asyncio
from pathlib import Path

from . import forge_client, forge_config

_ERRORS = {
    "access": "アクセス権と登録先を確認してください。 / Check access and repository.",
    "credential": "トークンを確認してください。 / Check token.",
    "data": "リポジトリを特定できません。 / Cannot verify repository identity.",
    "connection": "接続できません。 / Connection failed.",
}


def configure(cmd):
    repo = cmd.add_parser("repo", help="リポジトリ管理 / Manage repositories")
    ops = repo.add_subparsers(dest="action", required=True)
    add = ops.add_parser("add", help="登録 / Register locally")
    add.add_argument("name", metavar="NAME")
    add.add_argument("provider", choices=("github", "gitea"))
    add.add_argument("repo", metavar="OWNER/REPO")
    add.add_argument("--base-url", help="Gitea のみ / Required for Gitea only")
    add.add_argument("--token-env", default="", metavar="GHOSTCO_FORGE_NAME")
    ops.add_parser("list", help="登録一覧 / List registrations")
    check = ops.add_parser("check", help="登録先を照合 / Check repository identity")
    check.add_argument("name", metavar="NAME")
    remove = ops.add_parser("remove", help="登録解除 / Remove registration")
    remove.add_argument("name", metavar="NAME")


def manage(args: argparse.Namespace, home: Path) -> None:
    if args.action == "add":
        base = args.base_url
        if args.provider == "github":
            if base is not None:
                raise ValueError(
                    "GitHub では --base-url を省略してください。 / Omit --base-url for GitHub."
                )
            base = "https://github.com"
        elif not base:
            raise ValueError("Gitea には --base-url が必要です。 / Gitea requires --base-url.")
        repo = forge_config.Repository(args.name, args.provider, base, args.repo, args.token_env)
        forge_config.add(home, repo)
        print(f"登録しました / Registered {repo.alias}")
    elif args.action == "list":
        entries = forge_config.load(home)
        if not entries:
            print("登録なし / No repositories registered.")
        for repo in entries.values():
            print(f"{repo.alias}  {repo.provider}  {repo.base_url}/{repo.repo}")
    elif args.action == "remove":
        forge_config.remove(home, args.name)
        print(f"登録を解除しました / Unregistered {args.name}")
    elif args.action == "check":
        repo = forge_config.load(home).get(args.name)
        if repo is None:
            raise ValueError("登録名が見つかりません。 / Unknown repository.")
        try:
            with forge_client.credentials([repo]) as tokens:
                asyncio.run(forge_client.check(repo, tokens.get(repo, "")))
        except forge_client.Unavailable as exc:
            raise ValueError(_ERRORS.get(str(exc), _ERRORS["data"])) from None
        print(f"登録先が一致しました / Repository identity verified: {repo.alias}")
