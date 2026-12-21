from unittest.mock import patch

import pytest

from ghostco import native


def test_operator_profiles_are_separate_and_read_only_status_is_inert(tmp_path, monkeypatch):
    home = tmp_path.resolve()
    monkeypatch.setattr(native, "home_dir", lambda **kw: home)
    monkeypatch.setattr(native, "checked", lambda path: path / "native" / "runtime")
    with patch("ghostco.native.subprocess.run") as run:
        run.return_value.returncode = 0
        assert native.main(["--profile", "sales", "console", "status"]) == 0
        run.assert_not_called()
        assert not list(home.iterdir())
        for args in ([], ["--profile", "sales"], ["--profile", "test-2"]):
            assert native.main([*args, "run", "ghost", "list"]) == 0
        roots = [c.kwargs["cwd"] for c in run.call_args_list]
        assert roots == [
            home / "native" / x for x in ("operator", "operator-sales", "operator-test-2")
        ]
        for root, call in zip(roots, run.call_args_list, strict=True):
            env = call.kwargs["env"]
            assert env["HOME"] == str(root)
            assert env["HARNESS_HOME"] == str(root / "packages")
            assert env["HARNESS_DATA"] == str(root / "harness")


@pytest.mark.parametrize("value", ["", "..", "Sales", "a/b", "p\\s", "a.", "sales ", "a" * 33])
def test_reject_ambiguous_profile_before_opening_a_home(value):
    with patch("ghostco.native.home_dir") as locate, pytest.raises(SystemExit):
        native.main(["--profile", value, "run", "ghost", "list"])
    locate.assert_not_called()


def test_reject_repeated_profiles_and_profile_for_shared_install():
    with patch("ghostco.native.home_dir") as locate:
        for args in (
            ["--profile", "qa", "--profile", "dev", "run", "ghost", "list"],
            ["--profile", "qa", "install"],
        ):
            with pytest.raises(SystemExit):
                native.main(args)
        locate.assert_not_called()
