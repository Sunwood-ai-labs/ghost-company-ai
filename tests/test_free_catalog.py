import json
import unittest

from ghostco.free_catalog import available


def entry(name="new-v4.1", **fields):
    model = {
        "providerID": "opencode",
        "id": name,
        "status": "active",
        "cost": {"input": 0, "output": 0.0, "cache": {"read": 0, "write": 0}},
    }
    model.update(fields)
    return f"opencode/{name}\n{json.dumps(model, indent=2)}\n"


class CatalogTests(unittest.TestCase):
    def test_mixed(self):
        paid = entry("paid-free", cost={"input": 1, "output": 0})
        text = entry() + paid + entry("alpha", status="beta") + entry("old", status="deprecated")
        self.assertEqual(
            available(text.replace("\n", "\r\n")), ("opencode/new-v4.1", "opencode/alpha")
        )
        self.assertEqual(available(paid), ())

    def test_uncertain_or_paid(self):
        base = {"input": 0, "output": 0}
        for cost in [
            None,
            {},
            {"input": 0},
            {"output": 0},
            dict(base, input=False),
            dict(base, output="0"),
            dict(base, cache=None),
            dict(base, cache={}),
            dict(base, cache={"read": 0, "write": 1}),
            dict(base, extra={"fee": -1}),
            dict(base, input={"value": 0}),
            dict(base, extra=[]),
        ]:
            with self.subTest(cost=cost):
                self.assertEqual(available(entry(cost=cost)), ())
        self.assertEqual(available(entry().replace('"input": 0', '"input": 1e-999')), ())

    def test_invalid_catalog(self):
        for text in [
            "",
            " ",
            "[]",
            entry() + "junk",
            entry()[:-2],
            entry() + entry(),
            entry(id="other"),
            entry(providerID="other"),
            entry("../x"),
            entry().replace('"input": 0', '"input": 1, "input": 0'),
            entry().replace('"input": 0', '"input": NaN'),
        ]:
            with self.subTest(text=text), self.assertRaises(ValueError):
                available(text)
