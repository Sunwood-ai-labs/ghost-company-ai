"""Reconcile usage against the private result and metering documents."""

import asyncio
import sqlite3
from contextlib import closing
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from tools.lab_inference import MODEL, Failure, consult_and_meter


@pytest.mark.parametrize("changed", [False, True])
def test_model_punctuation_and_each_role_total(tmp_path, changed):
    ledger = tmp_path / "receipts.sqlite3"
    with closing(sqlite3.connect(ledger)) as db, db:
        db.execute("CREATE TABLE jobs(state,calls)")
        db.executemany("INSERT INTO jobs VALUES('DONE',?)", [(3,), (3,)])
        db.execute("CREATE TABLE model_calls(role,model,outcome,input_tokens,output_tokens)")
        db.executemany(
            "INSERT INTO model_calls VALUES(?,?,'success',?,?)",
            [
                (role, MODEL, n, n)
                for n, role in enumerate(["single"] * 3 + ["research", "dev", "qa"], 1)
            ],
        )
    result = "DONE　J-" + "a" * 32 + "\n" + ("モデル=" + MODEL + " 出力参照=abc\n") * 3
    usage = "モデル呼び出し 合計3回\n" + "".join(
        f"{role} 1回（成功1）\n実測（API報告） 入力{n} token / 出力{n} token\n推定費用 1回分不明\n"
        for n, role in enumerate(["research", "dev", "qa"], 4)
    )
    if changed:
        usage = usage.replace("入力4 token", "入力5 token")
    rows = [
        {
            "user_id": "bot",
            "root_id": "root",
            "message": caption,
            "props": {"ghostco_kind": kind, "ghostco_drive": "stored"},
        }
        for kind, caption in (("result", "作業が完了しました。"), ("usage", "利用量と費用"))
    ]
    mm = SimpleNamespace(
        post=AsyncMock(return_value={"id": "root"}), posts=AsyncMock(return_value=rows), bot="bot"
    )

    async def stored(instance, post):
        assert instance is mm
        return {"result": result, "usage": usage}[post["props"]["ghostco_kind"]]

    with patch("tools.lab_inference.record", side_effect=stored):
        if changed:
            with pytest.raises(Failure, match="usage mismatch"):
                asyncio.run(consult_and_meter(mm, ledger))
        else:
            asyncio.run(consult_and_meter(mm, ledger))
