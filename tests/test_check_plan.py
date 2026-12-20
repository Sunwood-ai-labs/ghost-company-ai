import tempfile
import unittest
from pathlib import Path

from tools.check_plan import check


class PlanTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.docs = self.root / "docs"
        (self.docs / "tracking").mkdir(parents=True)
        (self.docs / "templates").mkdir()
        self.put("roadmap.md", "# v0.1.2\n")
        self.put("tasks.md", "https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/1\n")
        self.put(
            "tracking/tasks.csv",
            "task,issue,owner,target,state,acceptance,evidence\n"
            "A,1,担当,v0.1.2,確認済み,成功,docs/tasks.md\n"
            "B2,1,担当,未定,計画,成功,\n",
        )
        for stem, prefix, count in (
            ("ghost-plan", "GB", 65),
            ("m3-plan", "M3", 74),
            ("kit-plan", "GC", 10),
            ("screens", "UI", 24),
        ):
            self.put(
                f"tracking/{stem}.csv",
                "id,task,status,observation,evidence\n"
                + "".join(
                    f"{prefix}-{n:02},A,一部,観察,docs/tasks.md\n" for n in range(1, count + 1)
                ),
            )
        for stem, count in (("ghost-bot", 65), ("m3-code", 74)):
            self.put(f"{stem}-audit.md", "".join(f"| {n} | 内容 |\n" for n in range(1, count + 1)))
        self.put(
            "templates/acceptance.csv",
            "試験ID,課題ID\n" + "".join(f"AT-{n:02},GC-01\n" for n in range(1, 25)),
        )
        self.put("templates/pilot.csv", "ID\n" + "".join(f"P-{n:02}\n" for n in range(1, 21)))

    def put(self, name, data):
        (self.docs / name).write_text(data, encoding="utf-8")

    def test_valid_shared_issue(self):
        self.assertEqual(check(self.root), [])

    def test_invalid_references(self):
        for name, old, new, expected in (
            ("tracking/ghost-plan.csv", "GB-65", "GB-64", "欠番 GB-65"),
            ("tracking/m3-plan.csv", "M3-01", "M3-02", "ID重複 M3-02"),
            ("tracking/screens.csv", ",A,", ",UNKNOWN,", "不明なtask"),
            ("tracking/kit-plan.csv", "docs/tasks.md", "docs/missing", "証跡"),
            ("tracking/tasks.csv", "docs/tasks.md", "", "証跡"),
            ("tracking/tasks.csv", "docs/tasks.md", str(self.docs / "tasks.md"), "証跡"),
            ("tracking/tasks.csv", "B2,", "A,", "task重複"),
            ("tracking/tasks.csv", ",1,", ",0,", "正整数"),
            ("tracking/tasks.csv", "計画", "完了", "state不正"),
            ("tracking/screens.csv", "一部", "済", "status不正"),
            ("tracking/screens.csv", "observation", "memo", "ヘッダ"),
            ("tasks.md", "/issues/1", "/issues/10", "Issue URL"),
            ("roadmap.md", "v0.1.2", "v0.1.20", "版番号"),
            ("ghost-bot-audit.md", "| 65 |", "| 66 |", "欠番 GB-65"),
            ("m3-code-audit.md", "| 74 |", "| 73 |", "ID重複 M3-73"),
            ("templates/acceptance.csv", "GC-01", "GC-11", "不明な課題ID"),
            ("templates/acceptance.csv", "AT-24", "AT-25", "欠番 AT-24"),
            ("templates/pilot.csv", "P-20", "P-19", "欠番 P-20"),
        ):
            with self.subTest(name=name, change=new):
                original = (self.docs / name).read_text(encoding="utf-8")
                self.put(name, original.replace(old, new, 1))
                try:
                    self.assertIn(expected, "\n".join(check(self.root)))
                finally:
                    self.put(name, original)

    def test_missing_file(self):
        (self.docs / "templates/pilot.csv").unlink()
        self.assertIn("pilot.csv: 読み込み失敗", "\n".join(check(self.root)))
