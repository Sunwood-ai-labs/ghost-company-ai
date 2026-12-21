"""Exercise source review in the real isolated operator interpreter."""

import os
import sys
from contextlib import closing
from pathlib import Path


def incomplete(review, *, unread=(), changed=(), unavailable=()):
    from ghostco_review import IncompleteReview

    try:
        review.require_current()
    except IncompleteReview as exc:
        assert exc.unread == unread
        assert exc.changed == changed
        assert exc.unavailable == unavailable
    else:
        raise AssertionError("incomplete review accepted")


def exercise():
    assert sys.argv == [str(Path(__file__).resolve()), "two words", "--literal"]
    assert sys.flags.isolated and sys.flags.no_site and sys.flags.dont_write_bytecode
    assert not any(Path(p).name.lower() in {"site-packages", "dist-packages"} for p in sys.path)
    assert Path.cwd().name == "operator-sample"
    denied = []
    refuse_stock = False

    def audit(event, args):
        if event.startswith(("socket.", "subprocess.", "os.exec", "os.spawn", "os.system")):
            denied.append(event)
            raise PermissionError(event)
        if refuse_stock and event == "open" and Path(str(args[0])).name == "b.txt":
            raise PermissionError("stock unavailable")

    sys.addaudithook(audit)
    from ghostco_review import SourceReview
    from harness_agent.places.commons import CommonsSpace

    sales = ("sales", "case/a.md")
    stock = ("stock", "case/b.txt")
    author = {"sender_id": "operator", "sender_name": "Operator"}
    with closing(CommonsSpace(Path.cwd() / "commons")) as space:
        space.write_file(sales[1], "見積1", **author)
        space.write_file(stock[1], "stock 3", **author)
        review = SourceReview(space, [sales, stock])
        other = SourceReview(space, [sales, stock])
        assert review.read(*stock) == "stock 3"
        incomplete(review, unread=(1,))
        assert review.read(*sales) == "見積1"
        assert review.require_current() == ("見積1", "stock 3")
        incomplete(other, unread=(1, 2))

        sha = space.read_file(sales[1])["sha256"]
        space.write_file(sales[1], "見積2", expected_sha=sha, **author)
        incomplete(review, changed=(1,))
        assert review.read(*sales) == "見積2"
        assert review.require_current() == ("見積2", "stock 3")

        refuse_stock = True
        incomplete(review, unavailable=(2,))
        refuse_stock = False
        assert review.read(*stock) == "stock 3"
        assert review.require_current() == ("見積2", "stock 3")
    assert not denied, denied
    Path("verified").write_text("ok", encoding="utf8")


def test_native_source_script(monkeypatch, tmp_path):
    import pytest

    from ghostco import native

    lab = os.getenv("GHOSTCO_NATIVE_LAB_HOME")
    if not lab:
        pytest.skip("requires pinned native lab")
    root = native.checked(Path(lab))
    monkeypatch.setattr(native, "home_dir", lambda **_: tmp_path)
    monkeypatch.setattr(native, "checked", lambda _: root)
    run = native.subprocess.run

    def bounded(*args, **kwargs):
        kwargs["timeout"] = 8
        return run(*args, **kwargs)

    monkeypatch.setattr(native.subprocess, "run", bounded)
    args = [
        "--profile",
        "sample",
        "script",
        str(Path(__file__).resolve()),
        "two words",
        "--literal",
    ]
    assert native.main(args) == 0
    assert (tmp_path / "native/operator-sample/verified").read_text(encoding="utf8") == "ok"


if __name__ == "__main__":
    exercise()
