"""Regression checks for the opt-in native arithmetic lab."""

import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from tools import lab_native_arithmetic as lab


class ArithmeticTest(unittest.TestCase):
    def test_requires_disposable_home(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(ValueError):
                lab.main()
            with self.assertRaises(ValueError):
                lab._child()

    def test_only_ordered_literals(self):
        for index, code in enumerate(lab._CELLS):
            self.assertEqual(lab._literal(index, code), code)
            for other in (code + "\nprint(99)", lab._CELLS[1 - index], "print(42)"):
                with self.assertRaises(ValueError):
                    lab._literal(index, other)
        with self.assertRaises(ValueError):
            lab._literal(2, lab._CELLS[0])

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires native lab")
    def test_native_continuation(self):
        output = io.StringIO()
        with redirect_stdout(output):
            lab.main()
        result = json.loads(output.getvalue())
        self.assertEqual(result["stdout"], ["42", "47"])
        self.assertEqual(result["turns"], [["answer", "42"], ["answer", "47"], ["done", None]])
        first, second = result["kernel_pids"]
        self.assertGreater(first, 0)
        self.assertEqual(first, second)
        self.assertEqual(result["returncode"], 0)
        self.assertEqual(result["model_calls"], 5)
