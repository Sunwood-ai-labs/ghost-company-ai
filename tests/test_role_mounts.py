"""AT-19: exercise only synthetic files via the normal TeamCase and Docker Host."""

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ghostco.host import Host
from ghostco.team import TeamCase

ROSTER = Path(__file__).resolve().parents[1] / "examples/roster.example.json"

PROBE = """
import errno
import os
from pathlib import Path

def check_hidden(paths):
    for name in paths:
        try:
            Path(name).read_bytes()
        except FileNotFoundError:
            continue
        raise AssertionError("private fixture visible")

check_hidden(hidden)
target = Path("value.txt")
assert target.read_bytes() == (b"fixed" if qa else b"base")
assert bool(os.statvfs(".").f_flag & os.ST_RDONLY) == qa
if qa:
    for path in (target, Path("qa-write.txt")):
        try:
            path.write_bytes(b"unexpected")
        except OSError as exc:
            assert exc.errno == errno.EROFS
        else:
            raise AssertionError("QA write succeeded")
else:
    target.write_bytes(b"fixed")
assert target.read_bytes() == b"fixed"
print("checked")
"""


def program(markers, qa):
    # Detect both an identity mount and a marker copied into the workspace.
    hidden = [name for marker in markers for name in (str(marker), marker.name)]
    return f"hidden = {hidden!r}\nqa = {qa!r}\n" + PROBE


def marker(root, name):
    root.mkdir(parents=True, exist_ok=True)
    path = root / f"at19-{name}.txt"
    path.write_bytes(b"synthetic")
    path.chmod(0o644)
    return path


@unittest.skipUnless(
    sys.platform == "linux" and os.getenv("GHOSTCO_TEST_DOCKER") == "1",
    "requires Linux and GHOSTCO_TEST_DOCKER=1",
)
class RoleMountTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name).resolve()
        repo = base / "repo"
        repo.mkdir()
        original = repo / "value.txt"
        original.write_bytes(b"base")
        home = base / "home"
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        with patch.dict(os.environ, env, clear=True):
            for args in (["init", "-q"], ["add", "value.txt"], ["commit", "-qm", "fixture"]):
                subprocess.run(
                    ["git", "-c", "user.name=Test", "-c", "user.email=test@example.invalid", *args],
                    cwd=repo,
                    check=True,
                    capture_output=True,
                    timeout=5,
                )
            original.write_bytes(b"uncommitted")
            self.case = TeamCase(home / "cases", repo, ROSTER, "case19", "job19", ("VALUE",))
        self.home = home
        self.original = original

    async def test_private_mounts_and_sealed_patch(self):
        case, home = self.case, self.home
        host = Host(home / "host")
        self.addCleanup(host.close)
        baseline = case.baseline_workspace()
        case.research("Value mismatch", ["VALUE"])
        prior_qa = marker(baseline, "qa")
        research = marker(case.directory / "Research", "research")
        profile = case.roster.employee("Research").profile_id
        login = marker(home / "browser" / profile, "login")

        async def exercise(workspace, peer, qa):
            markers = (peer, research, login)
            for path in markers:
                self.assertEqual(path.read_bytes(), b"synthetic")
            request = host.prepare(workspace, program(markers, qa), "AT-19", readonly=qa)
            result = await host.execute(request, 20)
            self.assertEqual(result.state, "DONE")
            self.assertEqual(result.output.strip(), "checked")
            self.assertEqual({p.name for p in workspace.iterdir()}, {"value.txt"})
            self.assertEqual((workspace / "value.txt").read_bytes(), b"fixed")

        dev = case.dev_workspace()
        await exercise(dev, prior_qa, False)
        ref = case.submit_patch("Value fixed", ["VALUE"])
        self.assertEqual(case.handoff()["artifact_ref"], ref)
        # A later edit and a new private file must stay outside the sealed patch.
        private_dev = marker(dev, "dev")
        (dev / "value.txt").write_bytes(b"later")
        qa = case.qa_workspace()
        self.assertEqual(len({baseline, dev, qa}), 3)
        await exercise(qa, private_dev, True)
        case.verify()
        case.record_qa(True, "Value checked")
        self.assertEqual(self.original.read_bytes(), b"uncommitted")
        self.assertEqual((dev / "value.txt").read_bytes(), b"later")
