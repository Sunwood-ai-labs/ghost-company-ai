"""Read-only guide for authenticated owner DMs."""

import re
from typing import NamedTuple


class _Integration(NamedTuple):
    target: str
    location: str
    scope: str
    revoke: str


_CATALOG = {
    "mattermost": _Integration(
        "受付 Bot",
        "指定の Mattermost サーバー",
        "本人 DM と登録した部屋で依頼を受け、結果を返信",
        "Mattermost 管理者が受付 Bot のトークンを失効させる",
    ),
    "model": _Integration(
        "推論 API",
        "設定した推論サーバー",
        "依頼や許可した資料から回答と実行案を生成",
        "運用担当が Bot を停止し、API 管理者が利用キーまたは接続許可を取り消す",
    ),
    "host": _Integration(
        "作業の実行環境",
        "実行ホストの専用環境",
        "本人が承認した作業を指定の作業領域で実行",
        "本人が元スレッドで !stop を要求し、運用担当が実行環境を停止する",
    ),
    "browser": _Integration(
        "ブラウザ共有",
        "Linux のブラウザ担当環境",
        "共有を許可したプロファイルで登録ページを読み取る",
        "ブラウザ担当が管理画面で共有のチェックを外して保存する",
    ),
    "repo": _Integration(
        "GitHub・Gitea",
        "運用 PC の受信プロセス",
        "本人 DM で登録済みリポジトリの Issue・PR と検査結果を読み取る",
        "本人は !repo unlink で案件から解除。運用担当は ghostco repo remove NAME で接続先を削除する",
    ),
    "team": _Integration(
        "調査・開発・品質の名簿",
        "各担当の専用環境",
        "登録資料の調査、作業コピーの編集、読み取り専用の検査",
        "運用担当が Bot を停止し、--roster と --checks、併用中の --office を外す",
    ),
    "speakers": _Integration(
        "社員 Bot",
        "Mattermost の登録部屋",
        "担当ごとに作業の進捗を投稿",
        "運用担当が部屋設定の speakers を外して再起動し、管理者が各トークンを失効させる",
    ),
    "office": _Integration(
        "グループ受付",
        "Mattermost の登録部屋",
        "本人の依頼を受け、部屋に進捗を共有。承認は本人 DM のみ",
        "本人が部屋で !pause を送り新規受付を停止。運用担当が --office を外して再起動する",
    ),
}
_HELP = "本人 DM で !tools を送ると一覧、!tools 名前 で詳細を表示します。例：!tools browser"
_OUTSIDE = "製品の管理対象外：上流 CLI、パッケージの導入、MCP、Git の push・PR 作成。"


def describe(text: str, *, owner: str, requester: str, available: set[str]) -> str:
    """Receive the configured owner and trusted sender ID from the DM router."""
    if (
        not owner
        or owner != requester
        or owner == "unknown"
        or not re.fullmatch(r"[a-z0-9]{1,26}", owner)
    ):
        return "登録本人の DM でのみ確認できます。"

    parts = text.split()
    if parts == ["!tools", "help"]:
        return f"{_HELP}\n{_OUTSIDE}"
    if parts == ["!tools"]:
        names = list(_CATALOG)
    elif len(parts) == 2 and parts[0] == "!tools" and parts[1] in _CATALOG:
        names = [parts[1]]
    else:
        return f"指定を確認してください。{_HELP}\n{_OUTSIDE}"

    lines = ["連携設定（疎通未確認）", _HELP]
    for name in names:
        item = _CATALOG[name]
        state = "設定済み" if name in available else "未設定"
        lines.append(f"- {name}（{state}）{item.target}")
        if len(parts) == 2:
            lines.extend(
                [
                    f"動作場所：{item.location}",
                    f"許可範囲：{item.scope}",
                    f"取消担当と方法：{item.revoke}",
                    "この表示では実行や取消は行いません。送信済みの情報や変更は残る場合があります。",
                ]
            )
    return "\n".join([*lines, _OUTSIDE])
