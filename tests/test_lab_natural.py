import unittest

from ghostco.mattermost import approval_code, format_message
from tools.lab_natural import REQUEST, vote_for


class NaturalLabTests(unittest.TestCase):
    @staticmethod
    def message(source):
        return format_message(
            "確認\n" + approval_code(source) + "\n!approve aabbccdd\n!reject aabbccdd",
            approval=True,
        )

    def test_only_concrete_effect_is_approved(self):
        self.assertNotIn("open(", REQUEST)
        self.assertNotIn("write_text", REQUEST)
        program = 'with open("hello.txt", "w", encoding="utf-8") as f:\n    f.write("テスト")'
        self.assertEqual(vote_for(self.message(program)), "aabbccdd")
        for change in [
            program.replace("hello", "other"),
            program.replace("テスト", "他"),
            program + "\nprint(1)",
            "# coding: utf-8\n" + program,
            "pass",
        ]:
            with self.subTest(change=change), self.assertRaises(ValueError):
                vote_for(self.message(change))
