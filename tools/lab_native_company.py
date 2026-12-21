"""架空の灯台レンタル。空の隔離ホームで一度だけ実行する。

Ghost、Commons、Identity は純正。発話者の選択、照合、承認者の操作は
この例の決定的な処理であり、モデル推論や人の承認操作を伴わない。
"""

import os
from pathlib import Path

TEAMS = {
    "総合受付": {"desk": "アオ"},
    "営業": {"sales": "サナ", "sales2": "イオ", "sales3": "ユウ", "sales4": "ミナ"},
    "倉庫": {"stock": "リク", "stock2": "ルイ", "stock3": "マイ", "stock4": "ソラ"},
    "調達": {"buyer": "カイ", "buyer2": "レン", "buyer3": "セナ", "buyer4": "ヒナ"},
    "品質": {"check": "ナギ", "check2": "モモ", "check3": "タク", "check4": "エマ"},
}
RULE = "入荷予定を確保済みに含めず、必要台数から検品済み台数を引き、不足と入荷予定時刻を伝える。"
KEY = "rental-check"
PRIVATE = "個人用の棚メモ・青い引き出し"


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def exercise() -> dict:
    from harness.sdk import Ghost
    from harness_agent.memory.state import Identity
    from harness_agent.places.commons import CommonsSpace

    require(not os.environ["PATH"] and not Ghost.list(), "isolated empty lab required")
    staff = {
        uid: Ghost.new(uid, name=f"{team}・{name}")
        for team, members in TEAMS.items()
        for uid, name in members.items()
    }
    require(len(TEAMS) == 5 and len(staff) == 17, "roster size")
    require(
        {row["id"]: row["name"] for row in Ghost.list()}
        == {uid: bot.name for uid, bot in staff.items()},
        "identity readback",
    )
    folder = Path(os.environ["HARNESS_DATA"]) / "rental-commons"
    space = CommonsSpace(folder)
    space.ensure_room("orders", title="機材の貸し出し")
    owner = Identity("desk", create=False)
    owner.remember("drawer", PRIVATE, source="owner", scope="private")
    require(owner.memory_entry("drawer")["text"] == PRIVATE, "private note")
    log = []

    def post(who, text, reply=None):
        bot = staff.get(who)
        require(bot is not None or who == "customer", "unknown sender")
        row = space.post_message(
            "orders",
            text,
            sender_id=who,
            sender_name=bot.name if bot else "利用者",
            reply_to=reply,
        )
        log.append((row["id"], who, text, reply))
        return row["id"]

    def approved():
        memory = Identity("desk", create=False).memory_entry(KEY)
        if memory is None:
            return False
        require(
            memory["approved_by"] == "lab-owner"
            and memory["approved_at"] > 0
            and memory["text"] == RULE,
            "unexpected procedure",
        )
        return True

    def process(ticket, order, inspected, shipment):
        request = post("customer", f"{ticket}のプロジェクターは全台そろっていますか？")
        incoming = space.get_message(request, room="orders")
        require(not incoming["mentions"] and "プロジェクター" in incoming["text"], "routing")
        handoff = post(
            "desk",
            f"{ticket} @sales 注文書、@stock 検品表、@buyer 入荷票を確認してください。",
            request,
        )
        for actor, field, value, label in (
            ("sales", "needed", order, f"注文書は{order}台です。"),
            ("stock", "ready", inspected, f"検品表では{inspected}台が確認済みです。"),
            (
                "buyer",
                "arrival",
                shipment,
                f"入荷票では{shipment[0]}台が{shipment[1]}に到着予定です。",
            ),
        ):
            post(actor, label, handoff)
            space.update_board(ticket, actor_id=actor, updates={field: value})
        facts = space.read_board(ticket)["entries"]
        needed, ready = facts["needed"], facts["ready"]
        planned, eta = facts["arrival"]
        gap = max(0, needed - ready)
        reused = approved()
        if not reused:
            # 初回の誤報を意図的に注入。予定分まで足した申告を検査する。
            claimed = ready + planned
            report = post("sales", f"{claimed}台を確保済みです。", handoff)
            require(claimed > ready and claimed >= needed, "bad-report fixture")
            handoff = post(
                "check",
                f"差し戻し。検品済みは{ready}台です。予定分を除いてください。",
                report,
            )
        result = (
            f"{ticket}は必要{needed}台、確認済み{ready}台、不足{gap}台。次の入荷予定は{eta}です。"
        )
        post("desk", result, handoff)
        space.update_board(ticket, actor_id="desk", updates={"shortfall": gap, "reused": reused})
        return gap, reused

    require(process("order-a", 12, 8, [4, "15:30"]) == (4, False), "correction")
    owner.propose_memory(KEY, RULE, source="check", source_message_id=log[-2][0])
    require(not approved(), "pending rule active")
    owner.promote_proposed_memory(KEY, approved_by="lab-owner")
    require(process("order-b", 19, 13, [7, "16:45"]) == (6, True), "reuse")
    owner.archive_memory(KEY, reason="lab withdrawal")
    require(not approved(), "withdrawal")
    fresh = CommonsSpace(folder)
    messages = fresh.read_room("orders")["messages"]
    require(
        [(m["id"], m["sender"], m["text"], m.get("reply_to")) for m in messages] == log,
        "conversation readback",
    )
    boards = [fresh.read_board(ticket)["entries"] for ticket in ("order-a", "order-b")]
    require(
        [(b["shortfall"], b["reused"]) for b in boards] == [(4, False), (6, True)],
        "boards",
    )
    require(
        PRIVATE not in str((messages, boards)) and RULE not in str((messages, boards)),
        "private memory shared",
    )
    return {
        "departments": len(TEAMS),
        "bots": len(staff),
        "messages": len(messages),
        "boards": len(boards),
        "shortfalls": [b["shortfall"] for b in boards],
        "returns": sum("差し戻し" in m["text"] for m in messages),
        "approved_reuses": sum(b["reused"] for b in boards),
        "archived": True,
        "private_note_shared": False,
    }
