"""Read posted Drive evidence as the owner of the disposable lab DM."""

import json
import re

from ghostco.drive import Drive, DriveError, Revision


def _check(ok: object) -> None:
    if not ok:
        raise DriveError("Invalid owner DM evidence")


def _unique(pairs):
    obj = dict(pairs)
    _check(len(obj) == len(pairs))
    return obj


def _envelope(mm, post):
    _check(isinstance(post, dict) and mm.owner and mm.bot and mm.owner != mm.bot)
    _check(mm.dm and post.get("user_id") == mm.bot and post.get("channel_id") == mm.dm)
    _check(not any(post.get(k) for k in ("type", "edit_at", "delete_at", "file_ids", "filenames")))
    props = post.get("props")
    _check(
        isinstance(props, dict) and not props.get("attachments") and not props.get("from_webhook")
    )
    _check(all(props.get(k, mm.owner) == mm.owner for k in ("ghostco_reader", "ghostco_owner")))
    metadata = post.get("metadata") or {}
    _check(isinstance(metadata, dict) and not metadata.get("files"))
    message = post.get("message")
    _check(isinstance(message, str) and message.strip())
    return props


def _references(mm, post):
    props = _envelope(mm, post)
    raw = props.get("ghostco_drive")
    _check(isinstance(raw, str))
    try:
        refs = json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise DriveError("Invalid Drive references") from None
    _check(isinstance(refs, list) and 1 <= len(refs) <= 4)
    for ref in refs:
        _check(isinstance(ref, dict) and ref.keys() == {"id", "name", "version"})
        _check(isinstance(ref["id"], str) and re.fullmatch("[0-9a-f]{32}", ref["id"]))
        _check(isinstance(ref["name"], str) and ref["name"].strip())
        _check(type(ref["version"]) is int and 1 <= ref["version"] <= 300)
    _check(len({r["id"] for r in refs}) == len(refs))
    return refs


async def _resolve(mm, refs):
    drive = Drive(mm.client, mm.site, mm.admin, mm.owner)
    rows = {row.id: row for row in await drive.list(mm.dm)}
    items = []
    for ref in refs:
        item = rows.get(ref["id"])
        _check(item and item.author == mm.bot and item.channel == mm.dm)
        _check(item.name == ref["name"] and item.version == ref["version"])
        items.append(item)
    return drive, items


async def document(mm, post, index=0) -> tuple[Revision, bytes]:
    """Read the precise posted revision, even if a document later changed."""
    refs = _references(mm, post)
    _check(type(index) is int and 0 <= index < len(refs))
    drive, items = await _resolve(mm, refs)
    item = items[index]
    return item, await drive.read(item)


async def approval_files(mm, post) -> tuple[str, str]:
    """Return unmodified UTF-8 source and conditions. Callers check the vote ticket."""
    refs = _references(mm, post)
    _check(len(refs) == 2)
    message = post["message"]
    _check(len(message) <= 1000 and "Python 全文" not in message)
    drive, (source, terms) = await _resolve(mm, refs)
    _check(source.case == terms.case and source.name.endswith(".py"))
    _check(terms.name == source.name[:-3] + "-実行条件.txt")
    if post["props"].get("ghostco_kind") == "approval":
        role = source.name.removesuffix(".py")
        _check(role in ("Dev", "QA") and message.startswith(f"承認待ち　{role} "))
    try:
        code = (await drive.read(source)).decode("utf-8")
        conditions = (await drive.read(terms)).decode("utf-8")
    except UnicodeDecodeError:
        raise DriveError("Invalid approval text") from None
    _check(code.strip() and conditions.strip())
    visible = [message]
    for literal in re.findall(r'"(?:[^"\\\n]|\\.)*"', message):
        try:
            value = json.loads(literal)
        except ValueError:
            continue
        visible.append(value)
    for text in visible:
        _check(code.strip() not in text and conditions.strip() not in text)
        _check(
            not any(line.strip() in text for line in code.splitlines() if len(line.strip()) >= 8)
        )
    return code, conditions


async def record(mm, post) -> str:
    """Read the first precise private document, or a genuinely short response."""
    props = _envelope(mm, post)
    kind = props.get("ghostco_kind")
    _check(kind != "approval")
    if not props.get("ghostco_drive"):
        _check(kind in (None, "answer") and "ghostco_drive" not in props)
        _check(len(post["message"]) <= 600)
        _check(not re.search(r"!(?:approve|reject)\b", post["message"], re.IGNORECASE))
        return post["message"]
    _check(kind in {"result", "progress", "status", "review", "decision", "usage", "details"})
    _, content = await document(mm, post)
    text = content.decode("utf-8")
    _check(text.strip() and text != post["message"] and "```" not in post["message"])
    _check(not re.search(r"J-[a-f0-9]{32}|[a-f0-9]{32,}|^│ ", post["message"], re.MULTILINE))
    return text


async def checked_vote(mm, post, source: str) -> str:
    """Check private source bytes before trusting the one-use token in chat."""
    code, terms = await approval_files(mm, post)
    text = post["message"]
    _check(post["props"].get("ghostco_kind") == "approval" and code == source and terms.strip())
    _check(text.startswith(("承認待ち　Dev ", "承認待ち　QA ")) and "```" not in text)
    tokens = re.findall(r"(?m)^!approve ([0-9a-f]{8})$", text)
    _check(len(tokens) == 1 and text.count("!approve") == text.count("!reject") == 1)
    _check(text.endswith(f"!approve {tokens[0]}\n!reject {tokens[0]}"))
    _check(tokens[0] not in terms)
    return tokens[0]


def review_choice(text: str, patch: str) -> str:
    """Require one unquoted choice group bound to the exact displayed submission."""
    _check(bool(re.fullmatch(r"P[0-9a-f]{63}", patch)))
    tickets = re.findall(
        rf"(?m)^提出版 {re.escape(patch)}\n採用　!adopt (R-[0-9A-F]{{4}}-[0-9A-F]{{4}})\n見送り　!decline \1\n再修正　!revise \1$",
        text,
    )
    _check(len(tickets) == 1 and "!adopt " + patch not in text)
    return tickets[0]
