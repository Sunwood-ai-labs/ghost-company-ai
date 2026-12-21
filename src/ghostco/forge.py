"""On-demand, read-only repository lookups for one private case thread."""

import hashlib
import json
import re
import sqlite3
from pathlib import Path

from . import forge_client, forge_config, forge_links
from .briefs import Brief
from .forge_config import Repository
from .forge_links import Link, Reference
from .ledger import Scope

_LINK = re.compile(
    r"!repo link ([a-z][a-z0-9-]{0,23}) (?:issue ([1-9][0-9]{0,9})(?: pr ([1-9][0-9]{0,9}))?|pr ([1-9][0-9]{0,9}))"
)
_HELP = Brief(
    "**対象を確認してください**\n`!repo list` で登録名を確認し、NAME と番号を置き換えます。\n"
    "- `!repo link NAME issue 12`\n- `!repo link NAME pr 15`\n- `!repo link NAME issue 12 pr 15`",
    "**Check the command**\nFind a name with `!repo list`. Replace NAME and the numbers.\n"
    "- `!repo link NAME issue 12`\n- `!repo link NAME pr 15`\n- `!repo link NAME issue 12 pr 15`",
    "warning",
)
_CHANGED = Brief(
    "**以前の接続先を確認できません**\n別の接続先には切り替えていません。登録を確認してください。"
    "紐づけを変更するときは `!repo unlink` で解除します。",
    "**Cannot verify the original repository**\nCheck the registration. To switch to another repository, first send `!repo unlink`.",
    "warning",
)
BUSY = Brief(
    "**照会中です**\n返信を待ってからもう一度お試しください。",
    "**A lookup is in progress**\nWait for the reply and try again.",
    "warning",
)
_CHECKS = {
    "failure": ("失敗", "Failed"),
    "success": ("取得した検査は合格", "Reported checks passed"),
    "pending": ("実行待ち・実行中", "Queued or running"),
    "none": ("検査なし", "No checks reported"),
    "unknown": ("不明・取得に失敗", "Unknown or incomplete"),
}
_STATES = {"open": "オープン", "closed": "クローズ", "merged": "マージ済み"}
_PROVIDERS = {"github": "GitHub", "gitea": "Gitea"}


def _directory(repos):
    if not repos:
        return Brief(
            "**リポジトリ未登録**\n運用 PC で `ghostco repo add --help` を確認してください。",
            "**No repositories registered**\nOn the host, run `ghostco repo add --help`.",
            "help",
        )
    rows = "\n".join(f"- `{name}` · {_PROVIDERS[r.provider]}" for name, r in repos.items())
    return Brief(
        f"**登録先と参照方法**\n{rows}\n\n"
        "NAME と番号を置き換えて、この案件の返信欄に送ります。\n"
        "`!repo link NAME issue 12 pr 15`\nIssue と PR は片方だけでも指定できます。",
        f"**Registered repositories**\n{rows}\n\n"
        "Replace NAME and the numbers. Reply in the case thread.\n"
        "`!repo link NAME issue 12 pr 15`\nYou can omit either the issue or the PR.",
        "help",
    )


def _identity(repo):
    data = [repo.provider, repo.base_url, repo.repo, repo.token_env]
    return hashlib.sha256(json.dumps(data).encode()).hexdigest()


def _report(repo, link, now, creating):
    source = f"{_PROVIDERS[repo.provider]} · `{repo.repo}`"
    ja = ["**この案件に紐づけました**" if creating else "**この案件の状況**", source]
    en = ["**Linked to this case**" if creating else "**Case update**", source]
    if link.issue:
        ja.append(f"- Issue `#{link.issue}`　{_STATES[now.issue]}")
        en.append(f"- Issue `#{link.issue}` · {now.issue}")
    if link.pr:
        ja.extend([f"- PR `#{link.pr}`　{_STATES[now.pr]}", f"- 現在　`{now.head[:12]}`"])
        en.extend([f"- PR `#{link.pr}` · {now.pr}", f"- Current　`{now.head[:12]}`"])
        if link.head != now.head:
            ja.extend([f"- 紐づけ時　`{link.head[:12]}`", "", "**提出版が変わりました**"])
            en.extend([f"- Original　`{link.head[:12]}`", "", "**The PR has changed**"])
        check_ja, check_en = _CHECKS[now.checks]
        ja.append(f"現在の版の検査　{check_ja}")
        en.append(f"Checks on the current commit · {check_en}")
    ja.append("\n再確認　`!repo`　解除　`!repo unlink`")
    en.append("\nRefresh　`!repo`　Unlink　`!repo unlink`")
    return Brief(
        "\n".join(ja), "\n".join(en), "repository", repository=Reference(repo, link, now.head)
    )


def _problem(reason):
    ja, en = {
        "moved": (
            "照会中に PR が更新されました。もう一度照会してください。",
            "The PR changed during this lookup. Try again.",
        ),
        "credential": (
            "運用 PC で認証設定を確認してください。",
            "Check the credentials on the host.",
        ),
        "access": (
            "番号、アクセス権と利用制限を確認してください。",
            "Check the numbers, access and rate limits.",
        ),
        "connection": (
            "接続先と通信状態を確認してください。",
            "Check the connection to the repository.",
        ),
    }.get(
        reason,
        (
            "登録先と Issue・PR の番号を確認してください。",
            "Check the registration and issue or PR numbers.",
        ),
    )
    return Brief(
        f"**状況を確認できません**\n{ja}", f"**Could not verify the status**\n{en}", "warning"
    )


async def respond(home: Path, scope: Scope, text: str, keys: dict[Repository, str]) -> Brief:
    try:
        return await _respond(home, scope, text, keys)
    except forge_client.Unavailable as exc:
        return _problem(str(exc))
    except (OSError, sqlite3.Error, ValueError):
        return _problem("data")


async def _respond(home, scope, text, keys):
    existing = forge_links.read(home, scope)
    if text == "!repo unlink":
        if not existing:
            return Brief(
                "**この案件に紐づけはありません**", "**Nothing is linked to this case**", "help"
            )
        forge_links.unbind(home, scope, existing)
        return Brief(
            "**この案件の紐づけを解除しました**\nリポジトリと資料はそのままです。",
            "**Case link removed**\nThe repository and shared files are unchanged.",
            "help",
        )
    repos = forge_config.load(home)
    if text == "!repo list" or (text == "!repo" and not existing):
        return _directory(repos)
    if text == "!repo":
        name, issue, pr = existing.alias, existing.issue, existing.pr
    else:
        match = _LINK.fullmatch(text)
        if not match:
            return _HELP
        name, one, two, only = match.groups()
        issue = int(one) if one else None
        pr = int(two or only) if two or only else None
        if issue == pr or max(issue or 0, pr or 0) > 2147483647:
            return _HELP
        if existing:
            return Brief(
                "**この案件にはすでに紐づけがあります**\n`!repo` で確認できます。変更するには先に `!repo unlink` で解除してください。",
                "**This case already has a link**\nSend `!repo` to view it or `!repo unlink` to remove it before changing it.",
                "warning",
            )
    repo = repos.get(name)
    if existing and (not repo or _identity(repo) != existing.identity):
        return _CHANGED
    if not repo:
        return Brief(
            "**未登録の接続先です**\n`!repo list` で登録名を確認してください。",
            "**Unknown repository**\nUse `!repo list` to check the name.",
            "warning",
        )
    now = await forge_client.fetch(repo, issue, pr, keys.get(repo, ""))
    if (
        forge_config.load(home).get(name) != repo
        or forge_links.read(home, scope) != existing
        or (existing and existing.repo_id != now.repo_id)
    ):
        return _CHANGED
    link = existing or Link(name, _identity(repo), issue, pr, now.head, now.repo_id)
    answer = _report(repo, link, now, not existing)
    if not existing:
        forge_links.bind(home, scope, link)
    return answer
