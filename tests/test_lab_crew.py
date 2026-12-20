import json

import pytest

from tools.lab_natural import vote_for


def test_crew_can_only_vote_for_the_expected_file():
    ticket = "01234abc"
    expected = "with open('timeout.txt', 'w', encoding='utf-8') as f:\n    f.write('30')"

    def prompt(code):
        return "```\n" + json.dumps(code) + "\n!approve " + ticket + "\n```"

    assert vote_for(prompt(expected), crew=True) == ticket
    for bad in (
        expected.replace("30", "300"),
        expected.replace("timeout", "other"),
        expected + "\nprint(0)",
        expected.replace("'w'", "'a'"),
    ):
        with pytest.raises((AssertionError, ValueError)):
            vote_for(prompt(bad), crew=True)
    with pytest.raises((AssertionError, ValueError)):
        vote_for(prompt(expected))
