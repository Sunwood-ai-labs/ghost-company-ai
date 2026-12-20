import hashlib
import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from tools.check_gallery import check


def png(color):
    def chunk(kind, data):
        return (
            struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        )

    header = struct.pack(">IIBBBBB", 800, 400, 8, 0, 0, 0, 0)
    pixels = (b"\0" + bytes([color]) * 800) * 400
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(pixels))
        + chunk(b"IEND", b"")
    )


class GalleryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.page = self.root / "README.md"
        for lang, name, other, suffix in [
            ("en", "README.md", "README.ja.md", ""),
            ("ja", "README.ja.md", "README.md", "-ja"),
        ]:
            folder = f"assets/screens/{lang}"
            (self.root / folder).mkdir(parents=True)
            header = f"assets/readme-header{suffix}.svg"
            (self.root / header).write_text("<svg/>")
            switch = f"[![language](badge.svg)]({other})" if suffix else f'<a href="{other}">JA</a>'
            lines = [f"![Ghost]({header})", switch]
            for i in range(6):
                src = f"{folder}/{i}.png"
                (self.root / src).write_bytes(png(i + (10 if suffix else 0)))
                lines.append(
                    f"![Screen]({src})"
                    if i
                    else f'<img alt="Home" width="400" height="200" src="{src}">'
                )
            (self.root / name).write_text("\n".join(lines), encoding="utf-8")

    def test_valid(self):
        self.assertEqual(check(self.root), [])

    def test_same_versioned_example_can_have_two_localized_captions(self):
        src = "assets/screens/v0.4.0/meeting.png"
        path = self.root / src
        path.parent.mkdir()
        data = png(31)
        path.write_bytes(data)
        manifest = self.root / "assets/screens/releases.json"
        for name, caption in (("README.md", "A shared meeting"), ("README.ja.md", "社員の相談")):
            with (self.root / name).open("a", encoding="utf8") as stream:
                stream.write(f"\n[![{caption}]({src})]({src})\n")
        self.assertTrue(check(self.root))
        entry = {"images": {src: hashlib.sha256(data).hexdigest()}, "runs": {src: 123}}
        manifest.write_text(json.dumps({"v0.4.0": entry}), encoding="utf8")
        self.assertEqual(check(self.root), [])
        path.write_bytes(png(32))
        self.assertTrue(check(self.root))
        path.write_bytes(data)
        with self.page.open("a", encoding="utf8") as stream:
            stream.write(f"\n[![Repeated picture]({src})]({src})\n")
        self.assertIn("duplicate", "\n".join(check(self.root)))

    def test_markup(self):
        original = self.page.read_text(encoding="utf-8")
        for old, new, expected in [
            ("<a ", "\n" * 19 + "<a ", "link"),
            ("<a ", "<!-- <a ", "link"),
            ("readme-header.svg", "readme-header-ja.svg", "header"),
            ("![Screen]", "![]", "alt"),
            ('alt="Home"', 'alt=" "', "alt"),
            ('height="200"', 'height="300"', "ratio"),
            ('width="400" height="200"', 'width="80"', "original"),
            ("en/1.png", "en/0.png", "at least 6"),
            ("en/1.png", "ja/1.png", "path"),
            ("en/1.png", "en/%2e%2e/ja/1.png", "path"),
            ("en/1.png", "en/new.png", "missing"),
        ]:
            with self.subTest(new=new):
                self.page.write_text(original.replace(old, new), encoding="utf-8")
                self.assertIn(expected, "\n".join(check(self.root)))

    def test_linked_thumbnail(self):
        body = self.page.read_text().replace('width="400" height="200"', 'width="80"')
        self.page.write_text(
            body.replace("<img", "[<img").replace('0.png">', '0.png">](assets/screens/en/0.png)')
        )
        self.assertEqual(check(self.root), [])

    def test_names(self):
        folder = self.root / "assets/screens/en"
        (folder / "1.png").rename(folder / "new.png")
        self.page.write_text(self.page.read_text().replace("1.png", "new.png"))
        self.assertIn("names", "\n".join(check(self.root)))

    def test_files(self):
        target = self.root / "assets/screens/en/1.png"
        for data, expected in [
            (png(0), "duplicate"),
            (png(10), "duplicate"),
            (png(1)[:24], "PNG"),
            (b"bad", "PNG"),
            (png(1)[:-1] + b"x", "PNG"),
        ]:
            with self.subTest(expected=expected):
                target.write_bytes(data)
                self.assertIn(expected, "\n".join(check(self.root)))
