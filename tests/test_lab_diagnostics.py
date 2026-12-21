"""Never print account data or generated source to public CI logs."""

from ghostco.browser import BrowserError
from tools import lab_accounts, lab_crew


def test_account_failure_keeps_the_inner_type_and_omits_messages():
    try:
        try:
            raise TimeoutError("synthetic-secret")
        except TimeoutError:
            raise BrowserError("redacted") from None
    except BrowserError as error:
        summary = lab_accounts.diagnosis(error)
    assert "TimeoutError" in summary and "BrowserError" in summary
    assert "secret" not in summary and "redacted" not in summary and __file__ not in summary


def test_code_shape_includes_no_identifiers_literals_or_source():
    result = lab_crew.code_shape(
        "from pathlib import Path\nPath('a.txt').write_text('private')\nprint('x')"
    )
    assert result == "statements=3 imports=1 calls=3 with=0"
    assert lab_crew.code_shape("with open('5', 'w') as f:\n    f.write('private')") == (
        "statements=1 imports=0 calls=2 with=1"
    )
    assert lab_crew.code_shape("secret)") == "invalid-syntax"
