import json
import xml.etree.ElementTree as ET

import pytest

from tools import acceptance_map as m

SHA = "ab" * 20


def invoke(xml, output, commit=SHA):
    return m.main(["--junit", str(xml), "--output", str(output), "--commit", commit])


def test_full_map(tmp_path):
    assert list(m.CHECKS) == [f"AT-{n:02}" for n in range(1, 25)]
    original = m.TEMPLATE.read_bytes()
    suite = ET.Element("testsuite", hostname="xml-canary-17-host")
    doc = (m.TEMPLATE.parents[1] / "acceptance-map.md").read_text(encoding="utf-8")
    for ident, check in m.CHECKS.items():
        (line,) = (line for line in doc.splitlines() if line.startswith(f"| {ident} |"))
        assert check.nodes and check.remaining and check.observation
        assert check.remaining in line and check.observation in line
        assert ", ".join(check.jobs) in line
        assert all(target in line for target in check.nodes)
    targets = {target for check in m.CHECKS.values() for target in check.nodes}
    for target in targets:
        cls, method = m.junit_key(target)
        ET.SubElement(suite, "testcase", classname=cls, name=method)
    xml = tmp_path / "tests.xml"
    ET.ElementTree(suite).write(xml)
    output = tmp_path / "dev.json"
    assert invoke(xml, output) == 0
    text = output.read_text(encoding="utf-8")
    data = json.loads(text)
    assert data["formal_acceptance"] == "not_assessed"
    assert data["kind"] == "development_only"
    assert data["commit"] == SHA
    assert data["development_passed_count"] == len(data["checks"]) == 24
    assert "xml-canary-17-host" not in text and "/" not in text and "\\" not in text
    assert invoke(xml, output) == 2
    assert output.read_text(encoding="utf-8") == text
    assert m.TEMPLATE.read_bytes() == original


@pytest.mark.parametrize(
    ("child", "expected"),
    [
        ("", "passed"),
        ("<failure>xml-canary-17</failure>", "failure"),
        ("<error/>", "error"),
        ('<skipped type="pytest.xfail"/>', "skipped"),
        ("<unexpected/>", "unknown"),
        ("duplicate", "duplicate"),
    ],
)
def test_partial(tmp_path, child, expected):
    xml = tmp_path / "xml-canary-17.xml"
    output = tmp_path / "dev.json"
    case = '<testcase classname="tests.test_ledger.LedgerTests" name="test_deadlines" file="/xml-canary-17">'
    body = case + ("</testcase>" + case if child == "duplicate" else child) + "</testcase>"
    xml.write_text(
        "<testsuites><testsuite>"
        + body
        + '<testcase classname="xml-canary-17" name="test_race"><system-out>xml-canary-17</system-out></testcase>'
        "</testsuite></testsuites>",
        encoding="utf-8",
    )
    assert invoke(xml, output) == 1
    text = output.read_text(encoding="utf-8")
    assert "xml-canary-17" not in text
    data = json.loads(text)
    assert data["development_passed_count"] == 0
    boundary = data["checks"][5]["tests"]
    assert boundary["tests.test_ledger.LedgerTests.test_deadlines"] == expected
    assert list(boundary.values()).count("missing") == 3
    assert "missing" in data["checks"][3]["tests"].values()
    assert not data["checks"][22]["development_passed"]


@pytest.mark.parametrize(
    ("body", "commit", "name"),
    [
        ("<testsuite/>", SHA[:-1], "dev.json"),
        ("<testsuite/>", "g" * 40, "dev.json"),
        ("<testsuite/>", SHA, "dev.csv"),
        ("<testsuite>", SHA, "dev.json"),
        ("<html/>", SHA, "dev.json"),
    ],
)
def test_invalid(tmp_path, body, commit, name):
    xml = tmp_path / "tests.xml"
    xml.write_text(body, encoding="utf-8")
    output = tmp_path / name
    assert invoke(xml, output, commit) == 2
    assert not output.exists()
