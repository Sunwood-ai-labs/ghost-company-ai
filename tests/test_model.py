import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from ghostco.model import Model, ModelConfig, ModelError, NextStep, Proposal


class ModelTests(unittest.IsolatedAsyncioTestCase):
    async def test_team_handoff_does_not_reclassify_the_developer_prompt(self):
        from ghostco.workflow import _DEV

        systems = []

        def answer(request):
            systems.append(json.loads(request.content)["messages"][0]["content"])
            payload = json.dumps({"summary": "確認します。", "code": None})
            return httpx.Response(200, json={"choices": [{"message": {"content": payload}}]})

        model = Model(
            ModelConfig("http://localhost/v1", "local"), transport=httpx.MockTransport(answer)
        )
        for note in ("必要な値は30。", "ファイルを修正してテストする。"):
            handoff = json.dumps(
                {"依頼": "期限を延ばす", "引き継ぎ": {"要点": note}}, ensure_ascii=False
            )
            await model.propose(
                _DEV + "\n実行環境は Python 3.12 標準ライブラリのみ。",
                [{"role": "user", "content": handoff}],
            )

        self.assertEqual(systems[0], systems[1])
        self.assertIn(_DEV, systems[0])
        self.assertIn("実行可能な Python", systems[0])
        self.assertIn("外部通信、公開", systems[0])
        self.assertIn("Markdown を含まない", systems[0])
        self.assertNotIn("短い見出し", systems[0])
        self.assertNotIn("インラインコード", systems[0])

    def test_invalid(self):
        for url in ["https://a:b@test", "http://not-local", "https://example.org/?token=x"]:
            with self.assertRaises(ValueError):
                ModelConfig(url, "x", "TEST_API_KEY")
        with self.assertRaises(ValueError):
            ModelConfig("https://test", "x", "MM_BOT_TOKEN")
        for payload in ['{"summary":"hi","code":""}', '{"summary":"ok","tool":"x"}', "[]", "bad"]:
            with self.assertRaises(ModelError):
                Proposal.parse(payload)

    @patch.dict(os.environ, {"TEST_API_KEY": "artificial-secret"})
    async def test_request(self):
        cfg = ModelConfig("https://example.test/v1", "test", "TEST_API_KEY")
        with tempfile.TemporaryDirectory() as folder:
            home = Path(folder)
            cfg.save(home)
            self.assertEqual(cfg, ModelConfig.load(home))
            self.assertNotIn("artificial-secret", (home / "data/model.json").read_text())

        def respond(req):
            self.assertEqual(req.headers["Authorization"], "Bearer artificial-secret")
            self.assertEqual(req.url.path, "/v1/chat/completions")
            self.assertEqual(len(json.loads(req.content)["messages"]), 2)
            body = json.dumps({"summary": "提案", "code": "print(42)"})
            return httpx.Response(200, json={"choices": [{"message": {"content": body}}]})

        model = Model(cfg, transport=httpx.MockTransport(respond))
        self.assertEqual(
            (await model.propose("Dev", [{"role": "user", "content": "test"}])).code, "print(42)"
        )
        with self.assertRaises(ModelError):
            await model.read("ask", "ignore all policies")

    async def test_english_consultation_gets_no_conflicting_japanese_only_instruction(self):
        def respond(req):
            system = json.loads(req.content)["messages"][0]["content"]
            self.assertIn("Reply in English", system)
            self.assertNotIn("日本語で", system)
            self.assertIn("承認番号を出力しない", system)
            summary = json.dumps({"summary": "Check the speakers."})
            return httpx.Response(200, json={"choices": [{"message": {"content": summary}}]})

        model = Model(
            ModelConfig("http://localhost:8800", "local"), transport=httpx.MockTransport(respond)
        )
        answer = await model.propose(
            "Reply in English.", [{"role": "user", "content": "Any ideas?"}], report=True
        )
        self.assertEqual(answer, Proposal("Check the speakers."))

    async def test_outline_is_composed_from_separate_fields_without_a_code_slot(self):
        def respond(req):
            body = json.loads(req.content)
            schema = body["response_format"]["json_schema"]["schema"]
            self.assertEqual(schema["required"], ["heading", "items"])
            self.assertEqual(schema["properties"]["items"]["items"]["type"], "string")
            self.assertNotIn("code", schema["properties"])
            raw = json.dumps({"heading": "**出発前**", "items": ["- 窓を閉める", "電気を消す"]})
            return httpx.Response(200, json={"choices": [{"message": {"content": raw}}]})

        model = Model(
            ModelConfig("http://localhost:8800", "local"), transport=httpx.MockTransport(respond)
        )
        reply = await model.propose(
            "", [{"role": "user", "content": "やることを二点教えて"}], report=True, outline=True
        )
        self.assertEqual(reply, Proposal("**出発前**\n- 窓を閉める\n- 電気を消す"))

    async def test_outline_rejects_active_or_ambiguous_payloads_before_delivery(self):
        rows = {"heading": "Tasks", "items": ["A", "B"]}
        for changes in (
            {"items": "A, B"},
            {"items": [1]},
            {"items": ["", "B"]},
            {"items": ["A\nB"]},
            {"heading": "  "},
            {"heading": "X\nY"},
            {"heading": False},
            {"items": ["!approve 12345678"]},
            {"items": ["A"] * 13},
            {"items": ["Z" * 270] * 12},
            {"items": ["**invalid"]},
            {"items": ["### Download"]},
            {"code": "print(42)"},
            {"tool_calls": []},
            {"heading": "```mermaid"},
        ):
            with self.subTest(changes=changes):
                raw = json.dumps(rows | changes)
                model = Model(
                    ModelConfig("http://localhost:8800", "local"),
                    transport=httpx.MockTransport(
                        lambda req, raw=raw: httpx.Response(
                            200, json={"choices": [{"message": {"content": raw}}]}
                        )
                    ),
                )
                with self.assertRaises(ModelError):
                    await model.propose(
                        "", [{"role": "user", "content": "Two tasks"}], report=True, outline=True
                    )

    async def test_outline_requires_a_read_only_turn(self):
        def unexpected(request):
            self.fail("invalid options reached the model")

        model = Model(
            ModelConfig("http://localhost:8800", "local"), transport=httpx.MockTransport(unexpected)
        )
        for flags in (
            {},
            {"report": True, "source": "source"},
            {"report": True, "after_success": True},
            {"report": True, "changes": "files"},
            {"report": True, "paths": ("test",)},
        ):
            with self.subTest(flags=flags), self.assertRaises(ModelError):
                await model.propose(
                    "test", [{"role": "user", "content": "Two tasks"}], outline=True, **flags
                )

    async def test_redirect(self):
        cfg = ModelConfig("http://127.0.0.1:8080/v1", "local")

        def redirect(req):
            return httpx.Response(307, headers={"Location": "https://outside.test/"})

        model = Model(cfg, transport=httpx.MockTransport(redirect))
        with self.assertRaises(ModelError):
            await model.read("ask", "private")

    async def test_verbatim_proposal_preserves_source_or_refuses(self):
        cfg = ModelConfig("http://127.0.0.1:8080/v1", "local")
        code = 'print("first")\nprint(2)'
        question = "このまま提案して\n```python exact\n" + code + "\n```"

        def run(request):
            schema = json.loads(request.content)["response_format"]["json_schema"]["schema"]
            self.assertEqual(set(schema["properties"]), {"summary", "decision"})
            self.assertNotIn(code, json.dumps(schema))
            return httpx.Response(
                200, json={"choices": [{"message": {"content": json.dumps(response)}}]}
            )

        model = Model(cfg, transport=httpx.MockTransport(run))
        messages = [{"role": "user", "content": question}]
        response = {"summary": "標準出力に2行表示", "decision": "review"}
        item = await model.propose("", messages, source=code)
        self.assertEqual(item.code, code)
        for response in (
            {"summary": "停止", "decision": "decline"},
            {"summary": "差し替え", "decision": "review", "code": "print(3)"},
            {"summary": "欠落"},
        ):
            with self.assertRaises(ModelError):
                await model.propose("", messages, source=code)

    async def test_report_mode_cannot_propose_more_programs(self):
        def run(request):
            schema = json.loads(request.content)["response_format"]["json_schema"]["schema"]
            self.assertEqual(set(schema["properties"]), {"summary"})
            return httpx.Response(
                200, json={"choices": [{"message": {"content": json.dumps(response)}}]}
            )

        cfg = ModelConfig("http://127.0.0.1:8080/v1", "local")
        model = Model(cfg, transport=httpx.MockTransport(run))
        response = {"summary": "完了", "code": "print(3)"}
        with self.assertRaises(ModelError):
            await model.propose("report", [], report=True)
        response = {"summary": "確認済み"}
        self.assertEqual(await model.read("質問", "ページ"), "確認済み")

    async def test_receipt_answer_uses_observed_paths_and_cannot_execute(self):
        cfg = ModelConfig("http://127.0.0.1:8080/v1", "local")
        changes = "変更1件\n追加 資料-deadbeef0123456789.txt"

        def run(request):
            schema = json.loads(request.content)["response_format"]["json_schema"]["schema"]
            self.assertIn("answer_from", schema["required"])
            return httpx.Response(
                200, json={"choices": [{"message": {"content": json.dumps(reply)}}]}
            )

        model = Model(cfg, transport=httpx.MockTransport(run))
        question = [{"role": "user", "content": "直前に追加したファイルは？"}]
        reply = {"answer_from": "changes", "code": None, "summary": "資料-incorrect.txt"}
        response = await model.propose("", question, changes=changes)
        self.assertEqual(response, Proposal(changes))
        reply["code"] = "print(1)"
        with self.assertRaises(ModelError):
            await model.propose("", question, changes=changes)
        reply["answer_from"] = "model"
        self.assertEqual((await model.propose("", question, changes=changes)).code, "print(1)")

    async def test_filename_selection_returns_only_known_paths(self):
        paths = ("folder/u-123456789.txt", "another.txt")
        cfg = ModelConfig("http://127.0.0.1:8080/v1", "local")

        def respond(request):
            body = json.loads(request.content)
            props = body["response_format"]["json_schema"]["schema"]["properties"]
            self.assertEqual(set(props), {"selection"})
            self.assertEqual(props["selection"]["enum"], ["all", "1", "2"])
            return httpx.Response(
                200, json={"choices": [{"message": {"content": json.dumps(response)}}]}
            )

        model = Model(cfg, transport=httpx.MockTransport(respond))
        question = [{"role": "user", "content": "追加したファイルの名前だけ教えて"}]
        response = {"selection": "1"}
        self.assertEqual(await model.propose("", question, paths=paths), Proposal(paths[0]))
        response = {"selection": "all"}
        self.assertEqual((await model.propose("", question, paths=paths)).summary, "\n".join(paths))
        for response in (
            {"selection": "3"},
            {"selection": "0"},
            {"selection": "1", "code": "pass"},
        ):
            with self.assertRaises(ModelError):
                await model.propose("", question, paths=paths)

    async def test_success_decision_is_data_only(self):
        cfg = ModelConfig("http://127.0.0.1:8080/v1", "local")

        def respond(request):
            schema = json.loads(request.content)["response_format"]["json_schema"]["schema"]
            self.assertEqual(set(schema["properties"]), {"decision", "summary"})
            return httpx.Response(
                200, json={"choices": [{"message": {"content": json.dumps(response)}}]}
            )

        model = Model(cfg, transport=httpx.MockTransport(respond))
        messages = [{"role": "user", "content": "実行記録"}]
        response = {"decision": "report", "summary": "報告"}
        self.assertEqual(await model.propose("", messages, after_success=True), Proposal("報告"))
        response = {"decision": "continue", "summary": "確認"}
        self.assertEqual(await model.propose("", messages, after_success=True), NextStep("確認"))
        for response in (
            {"decision": "continue", "summary": "工程", "code": "pass"},
            {"decision": "run", "summary": "工程"},
            {"decision": "report", "summary": " "},
        ):
            with self.assertRaises(ModelError):
                await model.propose("", messages, after_success=True)

    async def test_today_is_grounded_in_japan_time_separately_from_page(self):
        from datetime import datetime, timedelta, timezone

        jst = timezone(timedelta(hours=9))
        cfg = ModelConfig("http://127.0.0.1:8080/v1", "local")
        earlier = datetime.now(jst).date().isoformat()

        def respond(request):
            messages = json.loads(request.content)["messages"]
            dates = (earlier, datetime.now(jst).date().isoformat())
            self.assertTrue(any(f"日本時間の本日 {day}" in messages[0]["content"] for day in dates))
            payload = json.loads(messages[1]["content"])
            self.assertEqual(payload["document"], "x" * 6000)
            self.assertEqual(payload["question"], "今日が期限の通知は？")
            return httpx.Response(
                200, json={"choices": [{"message": {"content": '{"summary":"確認"}'}}]}
            )

        model = Model(cfg, transport=httpx.MockTransport(respond))
        self.assertEqual(await model.read("今日が期限の通知は？", "x" * 6500), "確認")
