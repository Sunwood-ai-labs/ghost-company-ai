"""Separate release, issue and acceptance counts even when GitHub disagrees."""

from tools import plan_table


def row(state, issue="8", target="v0.1.12"):
    return {"state": state, "issue": issue, "target": target}


def test_shared_issue_and_exclusions():
    tasks = [row("確認済み"), row("一部"), row("対象外", "19", "対象外"), row("保留", "6", "未定")]
    result = "\n".join(plan_table.progress(tasks))
    assert "登録4件" in result and "対象外1件" in result
    assert "確認済み **1 / 3**" in result and "保留 1" in result
    assert "v0.1.12 | 1 / 2" in result
    assert "2件のIssue" in result
    assert "未定 | 0 / 1" in result


def test_unfinished_never_rounds_to_full():
    assert plan_table.meter(0, 0) == "—"
    assert plan_table.meter(0, 4).count("█") == 0
    assert plan_table.meter(99, 100).count("█") < 10
    assert plan_table.meter(3, 3).count("█") == 10


def test_version_order_and_unknowns():
    out = "\n".join(
        plan_table.progress(
            [
                row("検証待ち", "1", "v0.1.10"),
                row("計画", "2", "v0.1.9"),
                row("進行中", "3", "未定"),
            ]
        )
    )
    assert out.index("v0.1.9") < out.index("v0.1.10") < out.index("未定")
    assert "検証待ち 1" in out and "計画 1" in out and "進行中 1" in out


def test_each_completed_task_changes_the_current_meter():
    for scope in (39, 56, 57, 63):
        bars = {plan_table.meter(i, scope).split()[0] for i in range(scope + 1)}
        assert len(bars) == scope + 1
    values = [plan_table.meter(i, 39) for i in range(40)]
    assert values[0].endswith("0%")
    assert values[35].endswith("89.7%")
    assert values[-1].endswith("100%")
    assert not plan_table.meter(99999, 100000).endswith("100%")
