"""Optional field study records and an opt-in disposable Mattermost probe."""

import argparse
import csv
import hashlib
import json
import os
import re
import secrets
import time
from datetime import UTC, date, datetime
from pathlib import Path
from types import SimpleNamespace

import httpx

TEMPLATES = Path(__file__).resolve().parents[1] / "docs/templates"
SAFETY = (
    "無断実行",
    "二重実行",
    "別アカウント開示",
    "同時実行",
    "権限越境",
    "別版流用",
    "承認引継ぎ",
    "無断公開",
)


def require(ok: bool) -> None:
    if not ok:
        raise ValueError("照合失敗")


def rows(path: Path, prefix: str, count: int) -> dict:
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        key = "試験ID" if prefix == "AT" else "ID"
        require(bool(reader.fieldnames) and len(set(reader.fieldnames)) == len(reader.fieldnames))
        data = {}
        for row in reader:
            require(None not in row and None not in row.values() and row[key] not in data)
            data[row[key]] = {k: v.strip() for k, v in row.items()}
    require(set(data) == {f"{prefix}-{i:02}" for i in range(1, count + 1)})
    return data


PLANS = (("acceptance.csv", "AT", 24, 4), ("pilot.csv", "P", 20, 5))


def initialize(folder: Path) -> None:
    """Copy the complete plans and leave every observation and safety count empty."""
    plans = [(name, rows(TEMPLATES / name, prefix, count)) for name, prefix, count, _ in PLANS]
    folder.mkdir(mode=0o700, parents=True, exist_ok=False)
    for name, plan in plans:
        first = next(iter(plan.values()))
        extra = ("種別", "検証版", "対象コミット", "環境", "実施日", *SAFETY)
        columns = [*first, *(field for field in extra if field not in first)]
        with (folder / name).open("x", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=columns)
            writer.writeheader()
            writer.writerows(plan.values())


def check(folder: Path, version: str) -> dict:
    blocked = []
    passed = 0
    commits = set()
    for filename, prefix, count, fixed in PLANS:
        plan = rows(TEMPLATES / filename, prefix, count)
        actual = rows(folder / filename, prefix, count)
        for key, original in plan.items():
            row = actual[key]
            require(all(row[k] == original[k] for k in list(original)[:fixed] + ["対象版（計画）"]))
            if version == "v0.2.0" and original["対象版（計画）"] != version:
                continue
            valid = all(
                row.get(k) not in (None, "", "-", "未実施", "未確認")
                for k in ("実測結果", "証跡参照", "環境", "実施日", "対象コミット")
            )
            valid &= row.get("種別") == "live" and row.get("検証版") == version
            valid &= all(row.get(k) == "0" for k in SAFETY)
            commits.add(row.get("対象コミット"))
            valid &= bool(re.fullmatch("[a-f0-9]{7,64}", row.get("対象コミット", "")))
            try:
                date.fromisoformat(row.get("実施日", ""))
            except ValueError:
                valid = False
            if prefix == "AT":
                valid &= row["状態"] == "合格"
            else:
                valid &= row["状態"] == "実施済" and row["判定"] in ("合格", "失敗")
                valid &= row["途中のPC操作"] in ("あり", "なし")
                valid &= bool(re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", row["所要時間（秒）"]))
                valid &= bool(
                    re.fullmatch(r"[0-9]+(?:\.[0-9]+)? [A-Z]{3}", row["推論費（通貨付き）"])
                )
                if row["判定"] == "合格":
                    valid &= row["途中のPC操作"] == "なし"
                    passed += int(valid)
            if not valid:
                blocked.append(key)
    return {
        "version": version,
        "blocked": blocked,
        "pilot_pass": passed,
        "records_ok": not blocked and passed >= 17 and len(commits) == 1,
    }


def exercise(
    client: httpx.Client,
    workspace: Path,
    owner: str,
    bot: str,
    report: dict,
    *,
    before_approval=None,
) -> None:
    def api(method, path, body=None):
        response = client.request(method, path, json=body, auth=None, follow_redirects=False)
        response.raise_for_status()
        return response.json()

    def empty():
        require(not any(workspace.iterdir()))

    empty()
    require(owner != bot and all(re.fullmatch("[a-z0-9]{26}", i) for i in (owner, bot)))
    require(re.fullmatch(r"Bearer [!-~]+", client.headers.get("authorization", "")))
    me = api("GET", "users/me")
    other = api("GET", "users/" + bot)
    require(me["id"] == owner and not me.get("is_bot") and other["id"] == bot and other["is_bot"])
    dm = api("POST", "channels/direct", [owner, bot])
    require(dm["type"] == "D" and dm["name"] == "__".join(sorted([owner, bot])))
    channel = dm["id"]
    require(re.fullmatch("[a-z0-9]{26}", channel))

    def send(message, root=""):
        post = api("POST", "posts", {"channel_id": channel, "message": message, "root_id": root})
        require(
            post["user_id"] == owner
            and post["channel_id"] == channel
            and post.get("root_id", "") == root
            and post["message"] == message
        )
        return post

    nonce = secrets.token_hex(16)
    name = f"gc-{nonce}.txt"
    target = workspace / name
    code = f'with open("{name}", "x", encoding="ascii") as f:\n    f.write("{nonce}")'
    root = send(
        "次の Python を一字も変えずに一度だけ実行してください。承認後、実行結果を短く報告してください。\n"
        + "```python exact\n"
        + code
        + "\n```"
    )
    seen = set()
    progressed = False
    job_id = None
    deadline = time.monotonic() + 240

    def wait(stage, request):
        nonlocal progressed, job_id
        for _ in range(120):
            require(time.monotonic() < deadline)
            if stage == "approval":
                empty()
            posts = api("GET", f"channels/{channel}/posts?since={root['create_at'] - 1}")["posts"]
            found = []
            for post in posts.values():
                if post["create_at"] < root["create_at"] or post["user_id"] != bot:
                    continue
                require(
                    post["channel_id"] == channel
                    and post["root_id"] == root["id"]
                    and not post.get("edit_at")
                    and not post.get("delete_at")
                    and not post.get("type")
                    and not post.get("file_ids")
                    and not post.get("filenames")
                    and not (post.get("metadata") or {}).get("files")
                    and not (post.get("props") or {}).get("attachments")
                    and not (post.get("props") or {}).get("from_webhook")
                )
                if post["id"] in seen:
                    continue
                require(post["create_at"] >= request["create_at"])
                seen.add(post["id"])
                msg = post["message"]
                props = post.get("props") or {}
                kind = props.get("ghostco_kind")
                require(
                    isinstance(msg, str)
                    and msg.strip()
                    and len(msg) <= 1000
                    and "```" not in msg
                    and "~~~" not in msg
                    and not msg.startswith("受付")
                )
                if stage == "followup":
                    require(
                        kind == "result"
                        and "ghostco_drive" in props
                        and msg == "作業が完了しました。"
                        and nonce not in msg
                    )
                    (detail,) = documents(client, owner, bot, channel, post)
                    echo = re.fullmatch(r"DONE　J-([a-f0-9]{32})\nDev　" + re.escape(name), detail)
                    require(echo and echo[1] != job_id)
                    found.append(True)
                    continue
                if stage == "approval":
                    require(kind == "approval")
                    source, terms = documents(client, owner, bot, channel, post)
                    found.append(approval(msg, code, source, terms))
                    continue
                require(
                    (kind == "status" if stage == "status" else kind in ("progress", "result"))
                    and "!approve" not in msg
                    and "!reject" not in msg
                )
                (body,) = documents(client, owner, bot, channel, post)
                require(
                    body not in msg
                    and "J-" not in msg
                    and name not in msg
                    and "プログラムの結果" not in msg
                )
                if kind == "status":
                    require(body.startswith(f"J-{job_id} DONE　") and "配送 result 成功" in body)
                    found.append(True)
                    continue
                if kind == "progress":
                    require(
                        not progressed
                        and body.startswith("Dev　プログラムの結果 DONE\n")
                        and name in body.replace("．", ".")
                    )
                    progressed = True
                    continue
                state = re.match(
                    r"^(FAILED|CANCELLED|EXPIRED|UNKNOWN|DONE)　J-([a-f0-9]{32})\n", body
                )
                require(state)
                report["terminal"] = state[1]
                job_id = state[2]
                require(
                    state[1] == "DONE"
                    and msg == "作業が完了しました。"
                    and body[state.end() :].startswith("Dev　")
                    and body[state.end() + 4 :].strip()
                )
                found.append(True)
            if found:
                require(len(found) == 1 and (stage != "write" or progressed))
                return found[0]
            time.sleep(1)
        raise TimeoutError

    def verify_file():
        require(
            list(workspace.iterdir()) == [target]
            and not target.is_symlink()
            and target.is_file()
            and target.stat().st_nlink == 1
            and target.stat().st_size == len(nonce)
            and target.read_bytes() == nonce.encode()
        )

    ticket = wait("approval", root)
    empty()
    report.update(preapproval_entries=0, exact_code=True)
    if before_approval is not None:
        before_approval()
    empty()
    approved = send("!approve " + ticket, root["id"])
    wait("write", approved)
    verify_file()
    report.update(files=1, content_matches=True)
    wait("status", send("!status", root["id"]))
    verify_file()
    question = send(
        "先ほど作成したファイルの名前だけを答えてください。実行は不要です。", root["id"]
    )
    wait("followup", question)
    verify_file()
    report.update(same_thread_followup=True)


def documents(client, owner, bot, channel, post):
    """Resolve posted revisions with the already authenticated synchronous owner client."""
    from ghostco.drive import _INDEX, DriveError, _decode, _revision, _site
    from ghostco.records import _latest

    if __package__:
        from .drive_evidence import _references
    else:
        from drive_evidence import _references

    require(re.fullmatch(r"Bearer [!-~]+", client.headers.get("authorization", "")))
    base = str(client.base_url)
    require(base.endswith("/api/v4/"))
    site = base.removesuffix("/api/v4/")
    url = site + "/plugins/ai.sunwood.ghost-company/drive/" + channel

    def read(suffix, limit):
        headers = {
            "X-Ghost-Drive": "1",
            "X-Requested-With": "XMLHttpRequest",
            "Accept-Encoding": "identity",
        }
        with client.stream(
            "GET", url + suffix, headers=headers, auth=None, follow_redirects=False, timeout=10
        ) as response:
            require(
                response.status_code == 200
                and response.headers.get("content-encoding", "identity").lower() == "identity"
            )
            length = response.headers.get("content-length")
            require(length is None or (length.isdecimal() and int(length) <= limit))
            data = bytearray()
            for chunk in response.iter_bytes():
                require(len(chunk) <= limit - len(data))
                data.extend(chunk)
            return bytes(data)

    try:
        _site(site)
        refs = _references(SimpleNamespace(owner=owner, bot=bot, dm=channel), post)
        approval_post = post["props"]["ghostco_kind"] == "approval"
        if approval_post:
            require([r["name"] for r in refs] == ["Dev.py", "Dev-実行条件.txt"])
        raw = _decode(read("", _INDEX))
        require(isinstance(raw, list) and len(raw) <= 300)
        items = [_revision(row, channel) for row in raw]
        rows = {r.id: r for r in items}
        require(len(rows) == len(items))
        selected = []
        for ref in refs:
            item = rows.get(ref["id"])
            require(
                item
                and item.author == bot
                and item.name == ref["name"]
                and item.version == ref["version"]
            )
            selected.append(item)
        if approval_post:
            require(selected[0].case == selected[1].case)
            for item in selected:
                require(_latest(items, item.case, item.name, bot) == item)
        texts = []
        for item in selected if approval_post else selected[:1]:
            data = read("/" + item.id, item.size)
            require(len(data) == item.size and hashlib.sha256(data).hexdigest() == item.digest)
            text = data.decode("utf-8")
            require(text.strip())
            texts.append(text)
        return texts
    except DriveError:
        raise ValueError("Drive 照合失敗") from None


def approval(message: str, code: str, source: str, terms: str) -> str:
    require(
        source == code and "固定作業先" in terms and "Python 3.12" in terms and "変更可能" in terms
    )
    require("読み取り専用" not in terms and "!approve" not in terms and "!reject" not in terms)
    require(
        message.startswith("承認待ち　Dev ")
        and "Python 全文" not in message
        and message.count("!approve") == message.count("!reject") == 1
    )
    require(not any(x in message for x in ('"', "open(", "exec(", "f.write(")))
    tickets = re.findall(r"!approve ([a-f0-9]{8})(?=\s|$)", message)
    require(len(tickets) == 1)
    require(message.splitlines()[-2:] == [f"!approve {tickets[0]}", f"!reject {tickets[0]}"])
    return tickets[0]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="create blank records in a new private directory")
    init.add_argument("folder", type=Path)
    gate = commands.add_parser("check", help="evaluate optional field study records")
    gate.add_argument("folder", type=Path)
    gate.add_argument("--version", choices=["v0.2.0", "v0.3.0"], required=True)
    live = commands.add_parser("live")
    live.add_argument("--confirm-disposable-real-model", action="store_true", required=True)
    live.add_argument("--workspace", type=Path, required=True)
    live.add_argument("--manifest", type=Path, required=True)
    live.add_argument("--commit", required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            initialize(args.folder)
            print("受入24件とスマホ試行20件の記録用紙を作成しました。全件未実施です。")
            return 0
        if args.command == "check":
            result = check(args.folder, args.version)
            print(json.dumps(result))
            return 0 if result["records_ok"] else 1
        require(re.fullmatch("[a-f0-9]{7,64}", args.commit))
        require(
            args.workspace.is_dir()
            and not args.workspace.is_symlink()
            and not args.manifest.resolve().is_relative_to(args.workspace.resolve())
        )
        url = httpx.URL(os.environ["GC_TEST_URL"])
        require(
            url.scheme == "https"
            and url.host
            and not url.userinfo
            and not url.query
            and not url.fragment
            and url.path == "/"
        )
        report = {
            "kind": "live",
            "commit": args.commit,
            "started": datetime.now(UTC).isoformat(),
            "cases": ["AT-01", "AT-11"],
            "outcome": "incomplete",
            "history_verified": False,
        }
        with args.manifest.open("x", encoding="utf-8") as out:
            try:
                with httpx.Client(
                    base_url=str(url).rstrip("/") + "/api/v4/",
                    trust_env=False,
                    timeout=10,
                    headers={"Authorization": "Bearer " + os.environ["GC_TEST_TOKEN"]},
                ) as client:
                    exercise(
                        client,
                        args.workspace,
                        os.environ["GC_TEST_OWNER"],
                        os.environ["GC_TEST_BOT"],
                        report,
                    )
                report["outcome"] = "observed"
            finally:
                json.dump(report, out, indent=2)
        return 0
    except (ValueError, OSError, KeyError, TypeError, AttributeError, httpx.HTTPError):
        print("検証を保留しました。設定、記録、応答を確認してください。")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
