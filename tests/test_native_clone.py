"""Exercise the isolated clone child with synthetic identities only."""

import base64
import os
import subprocess
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory


def fixture(action):
    from harness_agent.memory import state
    from harness_agent.tree.reactions import Tree

    if action == "seed":
        bot = state.create(
            "src",
            display="Sample",
            soul="brief-style",
            user="owner-label",
            avatar_preset="ghost-mint",
        )
        bot.save_avatar_png(
            base64.b64decode(
                "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII="
            )
        )
        bot.set_access_policy({"mode": "selected", "skills": ["private-skill"]})
        bot.remember("note", "private-note", source="main", expected=bot.memory()["revision"])
        state.save(bot.directory / "places.json", [{"token": "synthetic-token"}])
        for name, data in {
            "library/skills/add.py": "def add(x): return x+1",
            "library/tests/add.py": "assert add(1)==2",
            "skills/local/SKILL.md": "sample",
            "skills/local/test.py": "pass",
            "sessions/local/log.txt": "private-note",
        }.items():
            path = bot.directory / name
            path.parent.mkdir(exist_ok=True, parents=True)
            path.write_text(data, encoding="utf-8")
        Tree(bot).add(
            "local reminder", {"event": "qq.message"}, {"remind": "sample"}, about="local"
        )
    else:
        src = state.Identity("src", create=False)
        dst = state.Identity("dst", create=False)
        assert src.fingerprint != dst.fingerprint and dst.name == "Sample"
        assert dst.config["avatar_preset"] == "ghost-mint"
        assert not dst.memory()["entries"]
        assert not dst.settings_section("access")
        for file in (
            "avatar.png",
            "SOUL.md",
            "USER.md",
            "skills/local/SKILL.md",
            "skills/local/test.py",
            "library/skills/add.py",
            "library/tests/add.py",
        ):
            assert (dst.directory / file).read_bytes() == (src.directory / file).read_bytes()
        assert not (dst.directory / "skills/add").exists()
        assert not (dst.directory / "places.json").exists()
        assert not (dst.directory / "sessions/local").exists()
        assert Tree(dst).node("local reminder")["enabled"] is False
        assert Tree(src).node("local reminder")["enabled"] is True


class PublishTest(unittest.TestCase):
    def test_never_replaces_empty_target(self):
        from ghostco.native_clone import _publish

        with TemporaryDirectory() as tmp:
            stage = Path(tmp) / "stage"
            target = Path(tmp) / "target"
            stage.mkdir()
            target.mkdir()
            (stage / "marker").touch()
            with self.assertRaises((OSError, ValueError)):
                _publish(stage, target)
            self.assertTrue((stage / "marker").exists())
            self.assertEqual(list(target.iterdir()), [])


@unittest.skipUnless(os.getenv("GHOSTCO_NATIVE_LAB_HOME"), "requires dedicated native lab")
class CloneTest(unittest.TestCase):
    def test_clone(self):
        from ghostco import native

        root = native.checked(Path(os.environ["GHOSTCO_NATIVE_LAB_HOME"]))
        with TemporaryDirectory() as tmp:
            home = Path(tmp)
            env = native.environment(home)
            env["PATH"] = env["TEMP"]
            child = Path(native.__file__).with_name("native_clone.py")

            def run(script, *args, success=True):
                cmd = native.command(root, *args, script=script)
                result = subprocess.run(
                    cmd,
                    check=False,
                    env=env,
                    cwd=home,
                    capture_output=True,
                    encoding="utf-8",
                    timeout=15,
                )
                self.assertEqual(result.returncode == 0, success, result.stderr)
                self.assertNotIn("synthetic-token", result.stdout + result.stderr)
                self.assertNotIn("Traceback", result.stderr)

            run(Path(__file__), "seed")
            agents = home / "packages/agents"
            run(child, "src", "dst")
            run(child, "src", "dst", success=False)
            run(Path(__file__), "check")
            marker = home / "harness/host/host.json"
            marker.parent.mkdir(exist_ok=True)
            marker.write_text("{}")
            run(child, "src", "another", success=False)
            marker.unlink()
            soul = agents / "src/SOUL.md"
            soul.write_text("synthetic-token")
            run(child, "src", "another", success=False)
            soul.write_text("safe")
            os.link(soul, agents / "src/alias")
            run(child, "src", "another", success=False)
            self.assertFalse((agents / "another").exists())
            self.assertFalse((agents / ".keys/another.json").exists())
            self.assertFalse(any(home.rglob(".git")))


if __name__ == "__main__":

    def deny(event, args):
        if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.system")):
            raise FileNotFoundError("offline fixture")

    sys.addaudithook(deny)
    fixture(sys.argv[1])
