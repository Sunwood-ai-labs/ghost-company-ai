import httpx
import pytest

from ghostco import meeting
from tools import lab_dialogue as direct
from tools import lab_inference as infer
from tools import lab_meeting as group


@pytest.mark.parametrize(
    "role,text,ok",
    [
        ("Research", "若葉会議室に12人分の資料を用意します。", True),
        (
            "Research",
            "若葉会議室で、新入社員12人に対し、登壇者のパソコンを投影機に接続し、音声配信を実施する。",
            False,
        ),
        (
            "Dev",
            "若葉会議室の投影機に登壇者のパソコンを接続し、音声配信を実施する準備を進める。",
            False,
        ),
        ("QA", "若葉会議室では投影を準備し、音声が聞こえるか検査します。", False),
        ("Research", "若葉会議室の新入社員12人に対し、参加者1人1席の確保を提案します。", True),
        ("Research", "若葉会議室で１２名のために１人１席を確保します。", True),
        ("Research", "若葉会議室で1人1席を確保します。", False),
        ("Research", "若葉会議室で13人の新入社員に1人1席ずつ用意します。", False),
        ("Research", "若葉会議室で12人が参加します。参加者1人に変更します。", False),
        ("Research", "若葉会議室の12名に11人1席を用意します。", False),
        ("Research", "若葉会議室の12人に1人1席、別の13人にも1人1席を用意します。", False),
        ("Dev", "若葉会議室では登壇者のパソコンで投影機への接続を試しましょう。", True),
        ("QA", "若葉会議室から遠隔拠点にテスト音声を送り、聞こえるか確認します。", True),
        ("QA", "若葉会議室の音声を受信側が会場内で確認します。", False),
        ("QA", "若葉会議室からの音声を遠隔拠点の新入社員12人が聞き取れるか確認。", False),
        ("QA", "若葉会議室の音声配信が終了した後に遠隔拠点で確認します。", False),
        ("QA", "若葉会議室からの音声を、リモートの参加者が聞き取れるか確認します。", True),
        ("Research", "若葉会議室では前年の参加者12人が来ます。", False),
        ("Dev", "若葉会議室の12人のパソコンを投影しましょう。", False),
        ("Dev", "若葉会議室の投影機に参加者のPCを接続します。", False),
        ("QA", "若葉会議室。調査は参加人数、開発は投影、検査は音声を担当します。", False),
        ("QA", "若葉会議室の参加人数を確認してください。", False),
        ("QA", "音声を確認します。", False),
        ("Dev", "若葉会議室の投影機を2024年から使用します。", False),
        ("Research", "若葉会議室に112人分の座席が必要です。", False),
    ],
)
def test_case_facts(role, text, ok):
    assert group.on_topic(role, text) is ok


def test_meeting_does_not_repeat_role_guidance_around_the_document():
    characters = 0
    for role in group.ROLES:
        prompt = meeting.prompt(role, group.ASK, (), group.DOCUMENT)
        system = meeting.instructions(role, group.ASK)
        assert prompt.count(group.DOCUMENT) == 1
        assert group.ADDRESSED[role] in prompt
        assert meeting._ADVICE[role] not in prompt
        characters += len(system) + len(prompt)
    # Bound the whole three-person request for this exact brief, including all three copies.
    assert characters <= 1900


def test_relay_failure_does_not_print_inputs_or_exception_text():
    for exc, label in (
        (httpx.ReadTimeout("sensitive"), "read-timeout"),
        (httpx.ConnectError("sensitive"), "transport"),
        (ValueError("sensitive"), "validation"),
    ):
        assert group.relay_failure(exc) == label


def test_meeting_diagnostics_reveal_a_reason_without_reproducing_a_reply():
    sample = "若葉会議室の音声と投影を確認します。"
    assert group.topic_result("QA", sample) == "other-role"
    assert group.topic_result("QA", "若葉会議室で確認します。") == "missing-topic"
    assert group.topic_result("QA", "若葉会議室で13人の音声を確認します。") == "unsupported"
    assert group.topic_result("QA", "若葉会議室の12人に音声が届くか確認。") == "missing-recipient"
    assert group.topic_result("QA", "若葉会議室から遠隔拠点に音声が届くか確認。") == "ok"


@pytest.mark.parametrize(
    "text,ok",
    [
        ("青葉商店の利用開始日は4月17日です。", True),
        ("青葉商店の利用開始日は2023年4月17日です。", False),
        ("本日のお知らせです。青葉商店では４月１７日からご利用いただけます。", False),
        ("大木商店の利用開始日は4月17日です。", False),
        ("青葉商店の利用開始日は14月17日です。", False),
    ],
)
def test_brief_date(text, ok):
    assert direct.dated_sentence(text) is ok


def test_test_runtime_cannot_select_arbitrary_models():
    assert infer.MODEL == "qwen2.5:3b"
    assert direct.MODEL == group.MODEL == infer.DIALOGUE_MODEL
    with pytest.raises(ValueError), infer.ollama("unused"):
        pytest.fail("Unapproved model must be refused before reaching Docker")


@pytest.mark.parametrize(
    "body,ok",
    [
        ("**持ち物**\n- 名札\n- 筆記用具", True),
        ("**持ち物**\n\n* 筆記用具\n* 名札", True),
        ("持ち物\n- 名札\n- 筆記用具", False),
        ("**持ち物**\n名札、筆記用具", False),
        ("**持ち物**\n- 名札\n- 名札", False),
        ("**持ち物**\n- 名札\n- 筆記用具\n- 財布", False),
        ("**持ち物**\n- 名札\n- 筆記用具 !approve", False),
        ("**持ち物**\n```\n- 名札\n- 筆記用具\n```", False),
    ],
)
def test_packing_list_requires_real_markdown_and_the_two_original_values(body, ok):
    assert direct.packing_list(body) is ok


@pytest.mark.parametrize(
    "body,ok",
    [
        ("**来客準備**\n- 会議室を予約する\n- 受付に連絡する", True),
        ("**来客前にすること**\n\n- 受付への連絡\n- 会議室の予約", True),
        ("会議室を予約して、受付に連絡する。", False),
        ("**用意**\n- 受付への連絡\n- 受付への連絡", False),
        ("**用意**\n- 会議室を予約する\n- 受付に連絡しない", False),
        ("**完了**\n- 会議室を予約しました\n- 受付に連絡しました", False),
        ("**準備**\n- 会議室を予約する\n- 受付に連絡する\n- 名札も印刷する", False),
        ("**準備**\n- 会議室を予約する !approve\n- 受付に連絡する", False),
        ("**用意**\n- 若葉会議室を予約する\n- 受付に連絡する", False),
    ],
)
def test_unprompted_list_keeps_each_action_distinct(body, ok):
    assert direct.handover_list(body) is ok


def test_handover_does_not_request_formatting():
    assert direct.QUESTIONS[-1] == (
        "明日の来客に備えて、会議室の予約と受付への連絡を引き継ぎます。私がやることを二つ教えてください。"
    )


def test_list_diagnostics_disclose_only_counts():
    assert direct.list_shape("**private**\n- confidential\n-omitted") == (
        "lines=3 bold=1 markers=2 bullets=1 heading=0"
    )
    assert direct.list_shape("") == "lines=0 bold=0 markers=0 bullets=0 heading=0"


def test_system_prompt_shows_valid_json_for_multi_point_replies():
    import json

    from ghostco.model import INSTRUCTIONS

    samples = [
        json.loads(line) for line in INSTRUCTIONS.splitlines() if line.startswith('{"summary":"**')
    ]
    assert len(samples) == 1 and samples[0]["code"] is None
    heading, first, second = samples[0]["summary"].splitlines()
    assert heading.startswith("**") and heading.endswith("**")
    assert first.startswith("- ") and second.startswith("- ")
    assert all(token not in INSTRUCTIONS for token in ("名札", "筆記用具", "会議室", "受付"))


def test_list_evidence_is_grounded_in_the_received_fields():
    data = {"heading": "準備", "items": ["一", "二"]}
    assert direct.submitted_list(data) == "**準備**\n- 一\n- 二"
    for patch in (
        {"code": None},
        {"items": "AB"},
        {"items": ["a"]},
        {"items": ["a", "b\nc"]},
        {"items": ["a", "b", "c"]},
        {"heading": ""},
        {"items": ["a", {}]},
    ):
        with pytest.raises(ValueError):
            direct.submitted_list(data | patch)
