import shutil
import tempfile
import unittest
from pathlib import Path

from tools.plan_table import table


class PublicTableTests(unittest.TestCase):
    def test_table_and_pilot(self):
        root = Path(__file__).resolve().parents[1]
        self.assertEqual(table(root), (root / "docs/tasks.md").read_text(encoding="utf-8"))
        with tempfile.TemporaryDirectory() as tmp:
            dest = Path(tmp)
            for folder in ["tracking", "templates"]:
                shutil.copytree(root / "docs" / folder, dest / "docs" / folder)
            (dest / "tools").mkdir()
            for suffix in ["pytest", "fixes", "notices"]:
                (dest / f"tools/pilot_{suffix}.py").touch()
            self.assertEqual(table(root), table(dest))
            links = dest / "docs/tracking/pilot-links.csv"
            source = links.read_text(encoding="utf-8")
            for original, wrong in [
                ("P-02", "P-01"),
                ("P-20", "P-21"),
                ("GC-04", "GC-01"),
                ("CREW", "SOLO"),
                ("notices", "fixes"),
            ]:
                with self.subTest(original):
                    links.write_text(source.replace(original, wrong, 1), encoding="utf-8")
                    with self.assertRaises(ValueError):
                        table(dest)
