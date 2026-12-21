"""Short Markdown replies authored by the service, never by a model or user."""

import re
from dataclasses import dataclass

from .forge_links import Reference

_OPEN = (
    "モデルIDと設定の詳細は下の本人用資料にあります。",
    "Model IDs and setup are in the private file.",
)
_UNSAVED = (
    "詳細を保存できませんでした。接続と空き容量を確認してください。",
    "Details could not be saved. Check storage.",
)


@dataclass(frozen=True)
class Brief:
    ja: str
    en: str
    layout: str
    document: str = ""
    repository: Reference | None = None

    def __post_init__(self):
        if self.layout == "repository":
            if not isinstance(self.repository, Reference) or self.document:
                raise ValueError("Invalid repository notice")
        elif self.repository is not None or self.layout not in {
            "saved",
            "directory",
            "help",
            "warning",
            "menu",
        }:
            raise ValueError("Unknown reply layout")
        for body in (self.ja, self.en):
            if (
                not body.startswith("**")
                or len(body) > 600
                or re.search(
                    r"@|<|https?:|www\.|\]\(|``|!(?:approve|reject)\b", body, re.IGNORECASE
                )
            ):
                raise ValueError("Unsafe control reply")

    def without_details(self):
        if self.layout != "directory" or not self.document:
            raise ValueError("No directory details")
        return Brief(
            self.ja.replace(_OPEN[0], _UNSAVED[0]),
            self.en.replace(_OPEN[1], _UNSAVED[1]),
            self.layout,
        )

    def localize(self, language: str):
        return (self.en, self.ja) if language == "en" else (self.ja, self.en)


def display(name, lang):
    en = {"リン": "Rin", "シオリ": "Shiori", "タクミ": "Takumi", "ミオ": "Mio"}
    return en.get(name, name) if lang == "en" else name


def model_id(value):
    # The general setup accepts arbitrary printable IDs, including Markdown.
    # This slot is strictly one inert code span, never a link or a command.
    if re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_./:+-]{0,191}", value) and not re.search(
        r"(?i)://|www\.|https?:|[a-f0-9]{24}", value
    ):
        return value
    return ""


def _identifier(value, english):
    return f"`{value}`" if value else ("ID hidden" if english else "ID非表示")


def native_receipt(name, role, call):
    """Describe the last reservation in this conversation, never current settings."""
    ja, en = {
        "single": ("受付", "Coordinator"),
        "research": ("調査", "Research"),
        "dev": ("開発", "Development"),
        "qa": ("検査", "QA"),
    }[role]
    head_ja = f"**{name}（{ja}）の直近のモデル呼び出し**\n"
    head_en = f"**Last model call for {display(name, 'en')} ({en})**\n"
    if call is None:
        return Brief(
            head_ja + "この会話には呼び出し記録がありません。",
            head_en + "There is no model call on record in this thread.",
            "help",
        )
    status_ja, status_en = {
        "success": ("成功", "Succeeded"),
        "failed": ("失敗", "Failed"),
        "cancelled": ("取消", "Canceled"),
    }.get(call["outcome"], ("結果は未確定です", "Outcome not confirmed"))
    model = model_id(call["model"])
    if model == "unknown" or re.search(r"(?i)^(sk-|gh[pousr]_|github_pat_|xox[a-z]-)", model):
        model = ""
    prompt, completion = call["input_tokens"], call["output_tokens"]

    def tokens(value, fallback):
        return str(value) if type(value) is int and value >= 0 else fallback

    return Brief(
        head_ja
        + f"- 呼び出し結果　{status_ja}\n- 指定モデル　{_identifier(model, False)}\n"
        + f"- トークン数　入力 {tokens(prompt, '未報告')}／出力 {tokens(completion, '未報告')}",
        head_en
        + f"- Result　{status_en}\n- Requested model　{_identifier(model, True)}\n"
        + f"- Tokens　Input {tokens(prompt, 'unreported')} · Output {tokens(completion, 'unreported')}",
        "help",
    )


def models_help(problem):
    title_ja, title_en = {
        "role": ("担当を確認してください", "Unknown role"),
        "alias": ("接続名が未登録です", "Unknown connection"),
        "syntax": ("指定方法を確認してください", "Check the command format"),
    }[problem]
    return Brief(
        f"**{title_ja}**\n設定は変更していません。\n\n"
        "1. `!models` で登録済みの接続名を確認します。\n"
        "2. 担当を `single`、`research`、`dev`、`qa` から選びます。\n\n"
        "例　`!models set dev 登録名` の「登録名」を置き換えてください。",
        f"**{title_en}**\nSettings are unchanged.\n\n"
        "1. Use `!models` to find a registered connection.\n"
        "2. Choose `single`, `research`, `dev` or `qa`.\n\n"
        "Replace NAME in `!models set dev NAME` with the connection name.",
        "warning",
    )


def saved(name, role, alias, model, missing):
    ja_role, en_role = {
        "single": ("単独依頼", "solo requests"),
        "research": ("調査", "research requests"),
        "dev": ("開発", "development requests"),
        "qa": ("検査", "QA requests"),
    }[role]
    ja_tip, en_tip = (
        (
            f"このDMで「{name}、」から新しい質問を始めてください。受付だけが答えます。",
            f"Start a new DM post with “{display(name, 'en')}, ” to ask only the coordinator.",
        )
        if role == "single" and not missing[0]
        else (
            f"運用PCで `ghostco harness check {role}` を実行してください。",
            f"On the host, run `ghostco harness check {role}`.",
        )
    )
    if role == "qa":
        ja_tip += " 合否は登録検査で決まります。"
        en_tip += " Registered checks still decide the verdict."
    warning_ja = missing[0] + "。" if missing[0] else ""
    warning_en = missing[1] + ". " if missing[1] else ""
    return Brief(
        f"**{name}のモデル設定を保存しました**\n"
        f"新規の{ja_role}から適用します。ほかの担当と進行中の依頼は変わりません。\n\n"
        f"- 接続先　`{alias}`\n- モデル　{_identifier(model, False)}\n\n"
        f"**接続は未確認です**\n{warning_ja}{ja_tip}\n\n"
        "全員の設定を見る　`!models`",
        f"**Saved model settings for {display(name, 'en')}**\n"
        f"Applies to new {en_role}. Other roles and ongoing work stay unchanged.\n\n"
        f"- Connection　`{alias}`\n- Model　{_identifier(model, True)}\n\n"
        f"**Connection not tested**\n{warning_en}{en_tip}\n\n"
        "View all roles　`!models`",
        "saved",
    )


def directory(roles, connections, document):
    def build(en, short):
        language = "en" if en else "ja"
        lines = ["**Employee models**" if en else "**社員のモデル設定**"]
        for role, name, alias in roles:
            warning = connections[alias][1][en]
            hint = (" · " if en else "　") + warning if warning else ""
            lines.append(f"- **{display(name, language)}** ({role})　`{alias}`{hint}")
        if not short:
            lines.append("\n**Connections**" if en else "\n**登録済みの接続先**")
            for alias, (model, warning) in connections.items():
                hint = "　" + warning[en] if warning[en] else ""
                lines.append(f"- `{alias}`　{_identifier(model, en)}{hint}")
        else:
            lines.append("\n" + _OPEN[en])
        lines.append("\n**Connections not tested**" if en else "\n**接続は未確認です**")
        lines.append(
            "New requests and allowed files go to that service. QA uses registered checks."
            if en
            else "新しい依頼と許可した資料は選択先に送られます。QAの合否は登録検査で決まります。"
        )
        lines.append(
            "\nUse a listed name　`!models set dev NAME`"
            if en
            else "\n変更例　`!models set dev 登録名`"
        )
        return "\n".join(lines)

    ja, en = build(False, False), build(True, False)
    if max(len(ja), len(en)) > 600:
        return Brief(build(False, True), build(True, True), "directory", document)
    return Brief(ja, en, "directory")


def owner_menu(name):
    return Brief(
        "**本人用メニュー**\n"
        "- `!models`　社員のモデルを選ぶ\n- `!usage`　この案件の利用量と費用\n"
        "- `!repo`　案件の Issue・PR と検査結果\n"
        "- `!ghost single`　純正Botと相談（新しいDM投稿で質問を追記）\n"
        "- `!consult 質問`　新しいDM投稿で並列相談\n\n"
        "**設定と権限**\n- `!tools`　連携先と権限\n- `!identity show`　担当と人格\n"
        "- `!memory`　記憶の許可・取消\n- `!skill`　指示の審査と復元\n- `!rule`　予定の判断を試す\n\n"
        f"部屋の案件は{name}との該当DMで管理します。実行には別途承認が必要です。",
        "**Owner tools**\n"
        "- `!models`　Choose employee models\n- `!usage`　Usage and cost for this case\n"
        "- `!repo`　Issue, PR and checks for this case\n"
        "- `!ghost single`　Ask Ghost Bot in a new DM post\n"
        "- `!consult QUESTION`　Ask several roles in a new DM post\n\n"
        "**Settings and permissions**\n- `!tools`　Connections and permissions\n- `!identity show`　Employee identities\n"
        "- `!memory`　Allow or revoke memory\n- `!skill`　Review or restore instructions\n- `!rule`　Try a schedule rule\n\n"
        f"Manage room requests in the matching DM thread with {display(name, 'en')}. Execution needs separate approval.",
        "menu",
    )


def fault(error, name, role, alias):
    ja, en = error.notice.split("/ ", 1)
    title = ja.strip().rstrip("。")
    detail_ja, detail_en = {
        "limited": (
            "時間を置いてから、新しい依頼を送ってください。",
            "Wait before sending a new request.",
        ),
        "authentication": (
            "運用PCで認証設定と権限を確認してください。",
            "Check credentials and permissions on the host.",
        ),
        "timeout": (
            "運用PCでモデルの応答時間を確認してください。",
            "Check model latency on the host.",
        ),
        "network": (
            "運用PCで接続先の起動とネットワークを確認してください。",
            "Check the service and network on the host.",
        ),
        "permission": (
            "ツールの使用を求めない内容で依頼してください。",
            "Try a request that needs no tools.",
        ),
        "unavailable": (
            "運用PCでモデルの稼働状況を確認してください。",
            "Check model availability on the host.",
        ),
    }[error.reason]
    connection = f"　`{alias}`" if alias else ""
    if alias and error.reason not in {"limited", "permission"}:
        detail_ja += f" 接続の確認は `ghostco harness check {role}` で行えます。"
        detail_en += f" To test the connection, run `ghostco harness check {role}`."
    return Brief(
        f"**{title}**\n{name} ({role}){connection}\n\n"
        f"{detail_ja}\n別のモデルでの自動再試行はしていません。\n\n"
        "設定は `!models` で確認できます。変更は新しい依頼から適用されます。",
        f"**{en.rstrip('.')}**\n{display(name, 'en')} ({role}){connection}\n\n"
        f"{detail_en}\nNo fallback model was used.\n\n"
        "Check settings with `!models`. Changes apply to new requests.",
        "warning",
    )


def page_links(alias: str, paths: dict[int, str]) -> Brief:
    """Keep the catalog's link numbers stable even when the page omits a link."""
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,23}", alias):
        raise ValueError("Unknown page")
    rows = []
    width = 60 if len(paths) <= 6 else 29
    for index, path in sorted(paths.items()):
        if not 1 <= index <= 12 or not re.fullmatch(r"/[A-Za-z0-9._~/-]*", path):
            raise ValueError("Invalid registered link")
        label = path if len(path) <= width else "…" + path[1 - width :]
        # Keep page names inside literal spans, never as automatic links.
        if "www." in label.lower():
            label = label.replace(".", "．")
        rows.append(f"- [{index}] `{label}`")
    body = "\n".join(rows)
    action = f"`!ask [{min(paths)}]`" if paths else "`!ask`"
    ja = "開けるリンク" if paths else "先頭ページのみ"
    en = "Available links" if paths else "Start page only"
    return Brief(
        f"**{alias}　{ja}**\n{body}\n\n{action} の後に質問を書いて、この返信欄に送ってください。",
        f"**{alias} · {en}**\n{body}\n\nReply here with {action} followed by your question.",
        "help",
    )


def public_page(alias: str) -> Brief:
    if not re.fullmatch(r"[a-z][a-z0-9-]{0,23}", alias):
        raise ValueError("Unknown page")
    return Brief(
        f"**公開ページ　{alias}**\n調査用のブラウザで開きます。閲覧専用です。\n\n"
        "この返信欄に `!check` を送ると、開けるリンクの番号が分かります。"
        "最初のページについては `!ask` に続けて質問を書いてください。",
        f"**Public page · {alias}**\nThe research browser can read this page.\n\n"
        "Reply with `!check` to list available links. To ask about the first page, "
        "type `!ask` followed by your question.",
        "help",
    )


HELP = Brief(
    "**新しい依頼**\nこのDMに依頼を書きます。続きは同じ投稿の「返信」から送ってください。\n\n"
    "- `!members`　担当と名前\n- `!models`　モデルの設定\n- `!desk`　本人用メニュー\n\n"
    "**作業中の確認**\n- `!status`　進み具合\n- `!stop`　作業を停止\n- `!review`　修正案と検査結果を確認\n\n"
    "実行の許可は原文と条件を確認した後、該当する依頼の返信欄で行います。採否は別に記録します。\n\n"
    "**資料を読む**\n新規DMで `!profile public`、`!profile work`、`!profile personal` のどれかを送ります。"
    "登録サイトを開くときは `!profile public NAME` の NAME を登録名に置き換えます。\n同じ返信欄で `!check` を送り、"
    "`!ask` に続けて質問を書きます。リンク先は `!ask [1]` に続けて質問します。",
    "**Start a request**\nWrite to me in this DM. Reply in the same thread to follow up.\n\n"
    "- `!members`　Names and roles\n- `!models`　Model settings\n- `!desk`　Owner tools\n\n"
    "**Work in progress**\n- `!status`　Check progress\n- `!stop`　Stop work\n- `!review`　Review changes and QA\n\n"
    "Read the source and terms before authorizing one run in its thread. Record adoption separately.\n\n"
    "**Read documents**\nStart a DM with `!profile public`, `!profile work`, `!profile personal` "
    "or `!profile public NAME`. Reply with `!check`, then `!ask` and a question. "
    "For the first link, type `!ask [1]` and a question.",
    "help",
)
