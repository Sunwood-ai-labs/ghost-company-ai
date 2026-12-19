import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import httpx

from tools import acceptance as a


class Acceptance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)

    def records(self, failures=3, **override):
        for path in a.TEMPLATES.glob("*.csv"):
            with path.open(encoding="utf-8-sig") as f:
                records = list(csv.DictReader(f))
            for i, row in enumerate(records):
                row.update(dict.fromkeys(a.SAFETY, "0"))
                row.update(
                    検証版="v0.3.0",
                    種別="live",
                    実施日="2026-01-01",
                    環境="test",
                    対象コミット="abcd123",
                    実測結果="1",
                    証跡参照="ref",
                )
                if "ID" in row:
                    row.update(
                        状態="実施済", 判定="失敗" if i < failures else "合格", 途中のPC操作="なし"
                    )
                    row["所要時間（秒）"] = "1"
                    row["推論費（通貨付き）"] = "0 JPY"
                else:
                    row.update(状態="合格")
            records[-1].update(override)
            with (self.folder / path.name).open("w", encoding="utf-8", newline="") as f:
                writer = csv.DictWriter(f, fieldnames=records[-1].keys())
                writer.writeheader()
                writer.writerows(records)

    def test_init_produces_ungraded_records_without_overwrite(self):
        target = self.folder / "evidence" / "preview"
        originals = {p.name: p.read_bytes() for p in a.TEMPLATES.glob("*.csv")}
        self.assertEqual(a.main(["init", str(target)]), 0)
        self.assertEqual(len(a.check(target, "v0.3.0")["blocked"]), 44)
        for name, original in originals.items():
            with (target / name).open(encoding="utf-8-sig", newline="") as f:
                for row in csv.DictReader(f):
                    self.assertEqual(row["状態"], "未実施")
                    for key in ("環境", "種別", "検証版", "実施日", "対象コミット", *a.SAFETY):
                        self.assertEqual(row[key], "")
            self.assertEqual((a.TEMPLATES / name).read_bytes(), original)
        record = target / "pilot.csv"
        record.write_text("existing operator observations", encoding="utf-8")
        self.assertEqual(a.main(["init", str(target)]), 2)
        self.assertEqual(record.read_text(encoding="utf-8"), "existing operator observations")

    def test_unrun(self):
        self.assertEqual(len(a.check(a.TEMPLATES, "v0.3.0")["blocked"]), 44)
        self.assertEqual(len(a.check(a.TEMPLATES, "v0.2.0")["blocked"]), 36)

    def test_records(self):
        self.records()
        self.assertTrue(a.check(self.folder, "v0.3.0")["records_ok"])
        for changes in [
            {"failures": 4},
            {"種別": "fixture"},
            {"無断実行": "1"},
            {"状態": "失敗"},
            {"証跡参照": ""},
            {"途中のPC操作": "あり"},
        ]:
            self.records(**changes)
            self.assertFalse(a.check(self.folder, "v0.3.0")["records_ok"])

    def test_duplicate(self):
        self.records(ID="P-01")
        with self.assertRaises(ValueError):
            a.check(self.folder, "v0.3.0")

    def probe(self, fault=""):
        owner, bot, channel, root = (x * 26 for x in "obcr")
        nonce = "ab" * 16
        name = "gc-" + nonce + ".txt"
        target = self.folder / name
        replies = {}
        self.sent = []
        report = {"kind": "fixture"}

        def handle(request):
            def ok(body):
                return httpx.Response(200, json=body)

            path = request.url.path
            if path.endswith("users/me"):
                return ok({"id": owner})
            if path.endswith("users/" + bot):
                return ok({"id": bot, "is_bot": True})
            if path.endswith("direct"):
                return ok({"id": channel, "type": "D", "name": bot + "__" + owner})
            if request.method == "GET":
                return ok({"posts": replies})
            body = json.loads(request.content)
            self.sent.append(body["message"])
            i = len(self.sent)
            if i == 1:
                code = body["message"].split("\n", 2)[2].rsplit("\n", 1)[0]
                if fault == "alter":
                    code += "\nprint(1)"
                if fault == "early":
                    target.write_text(nonce)
                msg = "```\n" + json.dumps(code) + "\n!approve 1234abcd\n```"
                if fault == "duplicate":
                    msg = msg * 2
            else:
                self.assertEqual(body["root_id"], root)
                if i == 2:
                    self.assertEqual(body["message"], "!approve 1234abcd")
                    target.write_text("unchanged" if fault == "bytes" else nonce)
                    status = "FAILED" if fault == "failed" else "DONE"
                    msg = "```\n" + status + "　J-" + "a" * 32 + "\nDev　保存しました\n```"
                else:
                    self.assertNotIn(name, body["message"])
                    answer = "不明" if fault == "history" else name.replace(".", "．")
                    job = "a" if fault == "stale" else "b"
                    msg = "```\nDONE　J-" + job * 32 + "\nDev　" + answer + "\n```"
            replies[str(i)] = {
                "id": str(i),
                "channel_id": channel,
                "user_id": bot,
                "root_id": "" if fault == "thread" else root,
                "message": msg,
                "create_at": 100 + i,
            }
            return ok(dict(body, id=root, create_at=100, user_id=owner))

        with (
            httpx.Client(
                base_url="https://fixture.invalid/api/v4/", transport=httpx.MockTransport(handle)
            ) as client,
            patch.object(a.secrets, "token_hex", return_value=nonce),
            patch.object(a.time, "sleep", side_effect=AssertionError("unexpected wait")),
        ):
            a.exercise(client, self.folder, owner, bot, report)
        return report

    def test_fixture(self):
        report = self.probe()
        self.assertTrue(report["same_thread_followup"])
        self.assertEqual(report["kind"], "fixture")
        self.assertNotIn("1234abcd", json.dumps(report))

    def test_terminal_result_and_file_and_followup_must_agree(self):
        for fault in ("failed", "bytes", "history", "stale"):
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                self.probe(fault)
            for entry in self.folder.glob("gc-*.txt"):
                entry.unlink()

    def test_no_blind_approval(self):
        for fault in ("alter", "duplicate", "thread", "early"):
            with self.subTest(fault=fault), self.assertRaises(ValueError):
                self.probe(fault)
            self.assertEqual(len(self.sent), 1)

    def test_manifest_failure_is_redacted(self):
        workspace = self.folder / "workspace"
        workspace.mkdir()
        manifest = self.folder / "report.json"
        env = {
            "GC_TEST_URL": "https://fixture.invalid",
            "GC_TEST_TOKEN": "secret-token",
            "GC_TEST_OWNER": "o" * 26,
            "GC_TEST_BOT": "b" * 26,
        }
        args = [
            "live",
            "--workspace",
            str(workspace),
            "--manifest",
            str(manifest),
            "--commit",
            "abc1234",
            "--confirm-disposable-real-model",
        ]
        with patch.dict(a.os.environ, env), patch.object(a.httpx, "Client") as client:
            client.return_value.__enter__.return_value.request.side_effect = ValueError(
                "secret-token"
            )
            self.assertEqual(a.main(args), 2)
        text = manifest.read_text()
        self.assertEqual(json.loads(text)["outcome"], "incomplete")
        for value in [*env.values(), str(workspace)]:
            self.assertNotIn(value, text)

    def test_opt_in_required(self):
        with patch.object(a.httpx, "Client") as client, patch("sys.stderr"):
            with self.assertRaises(SystemExit):
                a.main(["live", "--workspace", ".", "--manifest", "x", "--commit", "abc1234"])
            client.assert_not_called()
