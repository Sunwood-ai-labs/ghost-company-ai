"""Offline browser checks for locally prepared channel covers."""

import os
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "src/ghostco/browser/cover-file.js"
pytestmark = pytest.mark.skipif(os.getenv("GHOSTCO_TEST_CHROMIUM") != "1", reason="opt-in Chromium")


@pytest.fixture(scope="module")
def page():
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            channel=os.getenv("GHOSTCO_BROWSER_CHANNEL") or None, timeout=9000
        )
        tab = browser.new_page(offline=True)
        requests = []
        tab.on("request", lambda request: requests.append(request.resource_type))
        tab.add_script_tag(path=SCRIPT)
        tab.evaluate("""() => {
            window.sample = async (type, w, h, noise = false) => {
                const canvas = document.createElement('canvas');
                canvas.width = w;
                canvas.height = h;
                const ctx = canvas.getContext('2d');
                if (noise) {
                    const pixels = ctx.createImageData(w, h);
                    let seed = 42;
                    for (let i = 0; i < pixels.data.length; i++) {
                        seed = (Math.imul(1664525, seed) + 1013904223) >>> 0;
                        pixels.data[i] = seed >>> 24;
                    }
                    ctx.putImageData(pixels, 0, 0);
                } else {
                    ctx.fillStyle = 'red';
                    ctx.fillRect(0, 0, w / 2, h);
                    ctx.fillStyle = 'blue';
                    ctx.fillRect(w / 2, 0, w / 2, h);
                }
                return new Promise(resolve => canvas.toBlob(resolve, type));
            };
            window.readCover = async (blob, points) => {
                const data = await ghostCoverFile(new File([blob], 'local', {type: blob.type}));
                const raw = atob(data);
                const bytes = Uint8Array.from(raw, c => c.charCodeAt(0));
                const image = await createImageBitmap(new Blob([bytes], {type: 'image/png'}));
                const canvas = document.createElement('canvas');
                canvas.width = image.width;
                canvas.height = image.height;
                const ctx = canvas.getContext('2d');
                ctx.drawImage(image, 0, 0);
                image.close();
                return {width: canvas.width, height: canvas.height, size: bytes.length,
                    png: raw.slice(1, 4), exif: raw.includes('Exif'),
                    pixels: points.map(([x,y]) => [...ctx.getImageData(x,y,1,1).data])};
            };
        }""")
        yield tab
        browser.close()
        assert not requests


@pytest.mark.parametrize("mime", ["image/png", "image/jpeg", "image/webp"])
def test_letterbox(page, mime):
    result = page.evaluate(
        """async type => readCover(await sample(type, 80, 40),
            [[190,200], [205,200], [995,200], [1010,200]])""",
        mime,
    )
    assert (result["png"], result["width"], result["height"]) == ("PNG", 1200, 400)
    left, red, blue, right = result["pixels"]
    assert left[3] == right[3] == 0
    assert red[0] > 230 and blue[2] > 230


def test_wide_image(page):
    result = page.evaluate(
        """async () => readCover(await sample('image/png', 120, 20),
            [[600,90], [5,105], [1195,295], [600,310]])"""
    )
    top, red, blue, bottom = result["pixels"]
    assert top[3] == bottom[3] == 0
    assert red[0] > 230 and blue[2] > 230


def test_exif_rotation(page):
    result = page.evaluate("""async () => {
        const jpeg = await sample('image/jpeg', 80, 40);
        // Little-endian TIFF with orientation 6 (90 degrees clockwise).
        const app1 = new Uint8Array([255,225,0,34,69,120,105,102,0,0,73,73,42,0,8,0,0,0,
            1,0,18,1,3,0,1,0,0,0,6,0,0,0,0,0,0,0]);
        const blob = new Blob([jpeg.slice(0,2), app1, jpeg.slice(2)], {type: jpeg.type});
        return readCover(blob, [[490,200], [600,10], [600,390], [710,200]]);
    }""")
    left, red, blue, right = result["pixels"]
    assert left[3] == right[3] == 0
    assert red[0] > 230 and blue[2] > 230
    assert not result["exif"]


def test_capacity(page):
    result = page.evaluate(
        """async () => readCover(await sample('image/png', 1200, 400, true), [])"""
    )
    assert result["width"] in (900, 600, 450, 300)
    assert result["height"] * 3 == result["width"]
    assert 0 < result["size"] <= 460800


def test_invalid_files(page):
    errors = page.evaluate("""async () => {
        const png = await sample('image/png', 40, 10);
        const huge = await png.arrayBuffer();
        new DataView(huge).setUint32(16, 20000);
        const area = await png.arrayBuffer();
        new DataView(area).setUint32(16, 10000);
        new DataView(area).setUint32(20, 10000);
        const file = (part, type = 'image/png') => new File([part], 'fake.png', {type});
        const cases = [null, png, file(''), file('<svg/>', 'image/svg+xml'), file('<svg/>'),
            file(png, 'image/jpeg'), file(png.slice(0, -1)),
            file(new Blob([png.slice(0,33), png.slice(-12)])), file(new Uint8Array(8388609)),
            file(huge), file(area)];
        return Promise.all(cases.map(f => ghostCoverFile(f).then(() => 'accepted', e => e.message)));
    }""")
    assert errors == ["invalid"] * 8 + ["size"] * 3
