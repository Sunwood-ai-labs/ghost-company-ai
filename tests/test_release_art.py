from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from tools.check_release_art import check

SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 400">
<title>Ghost Company</title><text>v0.1.4</text>
<path id="logo" fill="url(#paint)"/><linearGradient id="paint"/>
<use href="#logo" transform="translate(2 3)"/></svg>"""
PAGE = """![Ghost](../../assets/release-header-v0.1.4.svg)

# v0.1.4 Private groups

See [setup](../../README.md#導入) or `手順`.

~~~sh
echo テスト
~~~
"""


class ReleaseArtTest(TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for folder in ("assets", "docs/releases", "docs/guides"):
            (self.root / folder).mkdir(parents=True)
        self.readme = self.root / "README.md"
        self.readme.write_text("![Ghost](assets/readme-header.svg)\n\n日本語", "utf-8")
        self.art = self.root / "assets/release-header-v0.1.4.svg"
        self.art.write_text(SVG, "utf-8")
        (self.root / "assets/readme-header.svg").write_text(SVG, "utf-8")
        self.release = self.root / "docs/releases/v0.1.4.md"
        self.guide = self.root / "docs/guides/v0.1.4.md"
        for page in (self.release, self.guide):
            page.write_text(PAGE, "utf-8")

    def test_japanese_readme_requires_its_own_header(self):
        page = self.root / "README.ja.md"
        page.write_text("![会社](assets/readme-header-ja.svg)", "utf-8")
        self.assertTrue(any("readme-header-ja.svg" in x for x in check(self.root)))
        (self.root / "assets/readme-header-ja.svg").write_text(SVG, "utf-8")
        self.assertEqual(check(self.root), [])
        page.write_text(self.readme.read_text("utf-8"), "utf-8")
        self.assertTrue(any("expected leading image" in x for x in check(self.root)))

    def test_valid(self):
        self.assertEqual(check(self.root), [])

    def test_japanese_guide_with_matching_header(self):
        self.guide.write_text(PAGE.replace("Private groups", "使い方"), "utf-8")
        self.assertEqual(check(self.root), [])

    def test_missing_pair_and_asset(self):
        self.guide.unlink()
        self.art.unlink()
        errors = "\n".join(check(self.root))
        self.assertIn("docs/guides/v0.1.4.md", errors)
        self.assertIn("assets/release-header-v0.1.4.svg", errors)

    def test_readme_and_second_version(self):
        self.readme.write_text("# Ghost", "utf-8")
        self.guide.with_name("v0.1.5.md").write_text(PAGE, "utf-8")
        errors = "\n".join(check(self.root))
        self.assertIn("README.md", errors)
        self.assertIn("docs/releases/v0.1.5.md", errors)
        self.assertIn("docs/guides/v0.1.5.md", errors)

    def test_markdown(self):
        for page in (
            PAGE.replace("4.svg", "3.svg"),
            PAGE.replace("# v0.1.4", "# v0.1.40"),
            PAGE.replace("Private groups", "123"),
            PAGE.replace("Private groups", "Private 公開"),
            PAGE.replace("setup", "手順"),
            PAGE + "かな",
            PAGE + "カナ",
        ):
            with self.subTest(page=page):
                self.release.write_text(page, "utf-8")
                self.assertTrue(check(self.root))

    def test_invalid_art(self):
        for svg in (
            "<svg>",
            SVG.replace("1200", "400"),
            SVG.replace("1200", "inf"),
            SVG.replace("Ghost Company", " "),
            SVG.replace("v0.1.4", "v0.1.40"),
            SVG.replace("#logo", "other.svg#logo"),
            SVG.replace("#paint", "https://example.org/paint"),
            SVG.replace("<path", '<path onload="run()"'),
            SVG.replace("<path", "<script>run()</script><path"),
            SVG.replace("<path", '<style>@import "other.css"</style><path'),
        ):
            with self.subTest(svg=svg):
                self.art.write_text(svg, "utf-8")
                self.assertTrue(check(self.root))
