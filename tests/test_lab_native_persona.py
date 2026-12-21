"""Native profile changes and browser preference logic, without a live browser."""

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch


class NativePersonaTest(unittest.TestCase):
    def test_rejects_unisolated_home(self):
        from tools.lab_native_persona import exercise

        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ValueError):
            exercise()

    @unittest.skipUnless(os.environ.get("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
    def test_profiles(self):
        from ghostco.native import checked
        from tools.lab_native import library

        home = Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"])
        result = library(checked(home), "persona")
        self.assertEqual(result["names"], ["Mira", "Sage"])
        self.assertEqual(result["owners"], ["Captain", "Editor"])
        self.assertEqual(result["display"], ["North", "South"])
        self.assertEqual(result["avatars"], ["ghost-cyan", "ghost-mint"])
        self.assertTrue(result["peer_unchanged"])

        with self.subTest(case="dismissal"):
            self._check_dismissal(home, result)

    def _check_dismissal(self, home, result):
        origin = home.parents[1] / "origin" / "the-harness-85f00a9693fcbea727bb796b3371e8ecfb4cdabd"
        js = origin / "packages/app/ui/static/js"
        node = shutil.which("node")
        if not node or not js.is_dir():
            self.skipTest("dismissal requires Node 22+ and pinned UI source")
        self.assertEqual(
            _dismissals(node, js, result["recommendations"]),
            [{"north": {"identity.name": "Mira"}}, 0, 1, 1, 1],
        )


def _dismissals(node, js, recommendations):
    # The native child forbids subprocesses. Run the pinned pure JS separately,
    # with in-memory storage and only the persistence portion of the click handler.
    modal = (js / "optimize.js").read_text(encoding="utf-8")
    helpers = modal[modal.index("function readMap") : modal.index("function sameJson")]
    start = modal.index("const dismissed = readMap", modal.index("btn.dataset.optDismiss"))
    save = modal[start : modal.index("sessionItems.splice", start)]
    store = next(line for line in modal.splitlines() if line.startswith("const dismissedStore"))
    script = (
        """
const cache = new Map()
const localStorage = {
    getItem: k => cache.get(k) ?? null,
    setItem: (k,v) => cache.set(k,v),
    removeItem: k => cache.delete(k)
}
"""
        + (js / "prefs.js").read_text(encoding="utf-8")
        + "\n"
        + (js / "settings_logic.js").read_text(encoding="utf-8")
        + f"""
{store}
{helpers}
function dismiss(ctx, item) {{
    const key = item.key
    {save}
}}
const [first, second] = {json.dumps(recommendations)}
function snapshot(id, rec) {{
    return mergeOptimizeModalItems({{
        recommendations: [rec], dismissed: readMap(dismissedStore, id)
    }})
}}
dismiss({{id:'north'}}, snapshot('north', first).items[0])
console.log(JSON.stringify([
    JSON.parse(cache.get('harness.app.optimize.dismissed')),
    snapshot('north', first).pendingCount, snapshot('north', first).dismissedCount,
    snapshot('south', first).pendingCount, snapshot('north', second).pendingCount
]))
"""
    )
    with tempfile.TemporaryDirectory(prefix="native-persona-js-") as temp:
        run = subprocess.run(
            [node, "--permission", "--input-type=module", "-"],
            check=False,
            input=script,
            encoding="utf-8",
            capture_output=True,
            cwd=temp,
            env={"HOME": temp, "USERPROFILE": temp, "SystemRoot": os.environ.get("SystemRoot", "")},
            timeout=5,
        )
    if run.returncode:
        raise RuntimeError(run.stderr[-800:])
    return json.loads(run.stdout)
