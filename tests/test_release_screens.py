import hashlib
import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from tools.check_release_screens import check

TAG = "v0.1.1"
FILE = f"assets/screens/{TAG}/room.png"
HEADER = f"![Ghost Company](../../assets/release-header-{TAG}.svg)\n"
RUN = "https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/123"
IMAGE = f"[![Private room](../../{FILE})](../../{FILE})"
BODY = f"{HEADER}\n## On screen\n\n{IMAGE}\n\n[Capture]({RUN})\n"


def chunk(kind, data):
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def pixel(rgb):
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(b"\x00" + rgb))
        + chunk(b"IEND", b"")
    )


PNG = pixel(bytes(3))
HASH = hashlib.sha256(PNG).hexdigest()
ENTRY = {"run": 123, "images": {FILE: HASH}}


class ReleaseScreens(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.note = self.root / f"docs/releases/{TAG}.md"
        self.png = self.root / FILE
        self.manifest = self.root / "assets/screens/releases.json"
        self.note.parent.mkdir(parents=True)
        self.png.parent.mkdir(parents=True)
        self.png.write_bytes(PNG)

    def errors(self, body=BODY, entry=ENTRY):
        self.note.write_text(body, encoding="utf-8")
        self.manifest.write_text(json.dumps({TAG: entry}), encoding="utf-8")
        return check(self.root)

    def test_valid(self):
        self.assertEqual(self.errors(), [])
        other = FILE.replace("room", "room-2")
        different = pixel(b"\xff\xff\xff")
        (self.root / other).write_bytes(different)
        entry = {"run": 123, "images": {FILE: HASH, other: hashlib.sha256(different).hexdigest()}}
        self.assertEqual(self.errors(BODY + IMAGE.replace(FILE, other), entry), [])

    def test_multiple_capture_runs(self):
        other = FILE.replace("room", "hall")
        data = pixel(b"\xff\xff\xff")
        (self.root / other).write_bytes(data)
        images = {FILE: HASH, other: hashlib.sha256(data).hexdigest()}
        entry = {"runs": {FILE: 123, other: 456}, "images": images}
        body = BODY + IMAGE.replace(FILE, other) + "\n"
        url = RUN.replace("123", "456")
        complete = body + f"[Second capture]({url})\n"
        self.assertEqual(self.errors(complete, entry), [])
        shared = {"runs": {FILE: 123, other: 123}, "images": images}
        self.assertEqual(self.errors(body, shared), [])
        for suffix in (
            "",
            url + "7",
            url + "/jobs",
            "x" + url,
            f"<!-- {url} -->",
            "## Next\n" + url,
        ):
            with self.subTest(suffix=suffix):
                self.assertIn(
                    f"{TAG}: missing On screen capture URL for run 456",
                    self.errors(body + suffix, entry),
                )
        self.assertTrue(self.errors(complete.replace(RUN, ""), entry))
        self.assertTrue(self.errors(complete.replace("Private room", "会議室"), entry))
        images[other] = HASH
        self.assertTrue(any("SHA-256 mismatch" in e for e in self.errors(complete, entry)))

    def test_invalid_capture_mapping(self):
        entry = {"runs": {FILE: 123}, "images": {FILE: HASH}}
        self.assertEqual(self.errors(entry=entry), [])
        for runs in (None, [], 123, {}, {"other": 123}, {FILE: 123, "extra": 123}):
            with self.subTest(runs=runs):
                self.assertTrue(self.errors(entry={**entry, "runs": runs}))
        for run in (0, -1, True, "123", 123.0, None, [], {}):
            with self.subTest(run=run):
                self.assertTrue(
                    self.errors(BODY.replace("123", str(run)), {**entry, "runs": {FILE: run}})
                )
        self.assertTrue(self.errors(entry={**entry, "run": 123}))
        self.assertTrue(self.errors(entry={**entry, "unknown": 123}))
        self.assertTrue(self.errors(HEADER + "## On screen\n", {"runs": {}, "images": {}}))

    def test_linked_portraits_can_wrap(self):
        portrait = (
            f'<a href="../../{FILE}"><img alt="Private room" src="../../{FILE}" width="340"></a>'
        )
        self.assertEqual(self.errors(BODY.replace(IMAGE, portrait)), [])
        for wrong in (
            portrait.replace(FILE, "wrong.png", 1),
            portrait.replace(' width="340"', ""),
            portrait.replace("340", "121"),
            portrait.replace("Private room", ""),
            portrait.replace("Private room", "個人用"),
        ):
            with self.subTest(wrong=wrong):
                self.assertTrue(self.errors(BODY.replace(IMAGE, wrong)))

    def test_screenshots_cannot_be_squeezed_into_table_cells(self):
        table = "| Portrait |\n| :----: |\n| " + IMAGE + " |"
        self.assertTrue(self.errors(BODY.replace(IMAGE, table)))

    def test_no_ui(self):
        reason = {"no_ui": "Only the build configuration changed."}
        self.png.unlink()
        self.assertEqual(self.errors(HEADER, reason), [])
        self.assertTrue(self.errors(BODY, reason))
        for value in ("", "   ", "設定のみ", 123):
            self.assertTrue(self.errors(HEADER, {"no_ui": value}))

    def test_body(self):
        for body in (
            BODY.replace(IMAGE, ""),
            BODY + IMAGE,
            BODY + "\n## On screen\n",
            BODY.replace(IMAGE, f"![Private room](../../{FILE})"),
            BODY.replace("Private room", ""),
            BODY.replace("Private room", "会議室"),
            BODY.replace(FILE, "other.png", 1),
            BODY.replace(IMAGE, "## Elsewhere\n" + IMAGE),
            BODY.replace("[Capture]", "## Other\n[Capture]"),
            BODY.replace(RUN, RUN + "4"),
            BODY.replace(RUN, "<!-- " + RUN + " -->"),
            BODY + '<img src="elsewhere.png">',
            IMAGE + "\n" + BODY,
        ):
            with self.subTest(body=body):
                self.assertTrue(self.errors(body))

    def test_path(self):
        for name in ("../v0.1.1/room", "Room", "sub/room", "room_1"):
            path = FILE.replace("room", name)
            self.assertTrue(
                self.errors(BODY.replace(FILE, path), {"run": 123, "images": {path: HASH}})
            )
        path = FILE.replace(TAG, "v0.1.2")
        (self.root / path).parent.mkdir()
        self.png.rename(self.root / path)
        self.assertTrue(self.errors(BODY.replace(FILE, path), {"run": 123, "images": {path: HASH}}))

    def test_manifest(self):
        for entry in (None, {}, [], {**ENTRY, "no_ui": "Build only."}, {"run": 123, "images": {}}):
            self.assertTrue(self.errors(entry=entry))
        for run in (0, -1, True, "123", 123.0):
            self.assertTrue(self.errors(BODY.replace("123", str(run)), {**ENTRY, "run": run}))
        self.errors()
        raw = json.dumps(ENTRY)
        for text in ("{", "[]", "{}", f'{{"{TAG}":{raw},"{TAG}":{raw}}}'):
            self.manifest.write_text(text, encoding="utf-8")
            self.assertTrue(check(self.root))
        self.manifest.unlink()
        self.assertTrue(check(self.root))

    def test_assets(self):
        self.assertTrue(self.errors(entry={"run": 123, "images": {FILE: "0" * 64}}))
        extra = self.png.with_name("extra.png")
        extra.write_bytes(PNG)
        self.assertTrue(self.errors())
        extra.unlink()
        broken = PNG[:-1]
        self.png.write_bytes(broken)
        self.assertTrue(
            self.errors(entry={"run": 123, "images": {FILE: hashlib.sha256(broken).hexdigest()}})
        )
        self.png.unlink()
        self.assertTrue(self.errors())

    def test_duplicate_capture_cannot_substitute_for_a_second_view(self):
        second = FILE.replace("room.png", "second.png")
        self.png.with_name("second.png").write_bytes(PNG)
        entry = {"run": 123, "images": {FILE: HASH, second: HASH}}
        errors = self.errors(BODY + IMAGE.replace(FILE, second) + "\n", entry)
        self.assertTrue(any("duplicate capture" in message for message in errors), errors)
