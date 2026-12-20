import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory

from ghostco.mattermost import format_message
from tools import bench_notices as bench
from tools import pilot_notices


def page(case, account):
    with TemporaryDirectory() as directory:
        path = Path(directory) / f"{account}.html"
        path.write_text(pilot_notices.files(case)[path.name], encoding="utf-8")
        parser = pilot_notices._Page()
        parser.feed(path.read_text(encoding="utf-8"))
        parser.close()
        return "\n\n".join(parser.text[1:])


class BenchNoticesTest(unittest.TestCase):
    def test_synthetic_pages(self):
        for number in range(15, 21):
            case = f"P-{number}"
            with self.subTest(case=case):
                account = "personal" if number == 16 else "work"
                self.assertEqual(bench.profile(case), account)
                text = page(case, account)
                answer = bench.summarize(case, text)
                bench.validate(case, answer)
                self.assertEqual(format_message(answer), "```\n" + answer + "\n```")
                other = page(case, "work" if number == 16 else "personal")
                for bad in (
                    "",
                    other,
                    text + "\n" + other,
                    text.rsplit("\n", 1)[0],
                    text + "\n" + text.splitlines()[-1],
                    text + "改変",
                ):
                    with self.assertRaises(ValueError):
                        bench.summarize(case, bad)
                with self.assertRaises(ValueError):
                    bench.validate(case, answer + " P1")

    def test_bad_answers(self):
        today = datetime.now(timezone(timedelta(hours=9))).date()
        for case, old, new in [
            ("P-15", "W2", "W1"),
            ("P-16", "P2", "W3"),
            ("P-17", str(today), str(today + timedelta(days=1))),
            ("P-18", "共有のみ", "要返信"),
            ("P-19", "0件", "1件"),
            ("P-20", "W12", "W13"),
            ("P-20", "W10", "W11"),
        ]:
            answer = bench.summarize(case, page(case, bench.profile(case)))
            self.assertIn(old, answer)
            with self.assertRaises(ValueError):
                bench.validate(case, answer.replace(old, new))

    def test_wrong_order(self):
        answer = bench.summarize("P-20", page("P-20", "work"))
        self.assertLess(answer.index("W10"), answer.index("W11"))
        self.assertLess(answer.index("W11"), answer.index("W12"))
        with self.assertRaises(ValueError):
            bench.validate(
                "P-20", answer.replace("W10", "X").replace("W11", "W10").replace("X", "W11")
            )

    def test_unknown_case(self):
        with self.assertRaises(ValueError):
            bench.profile("P-21")
