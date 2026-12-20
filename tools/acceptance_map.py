"""Summarize mapped development tests without grading the acceptance forms."""

import argparse
import csv
import json
import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "docs/templates/acceptance.csv"


@dataclass(frozen=True)
class Check:
    nodes: tuple[str, ...]
    observation: str
    remaining: str
    jobs: tuple[str, ...] = ("runtime",)


def node(module, cls, method):
    return f"tests/test_{module}.py::{cls}::test_{method}"


def ledger(method):
    return node("ledger", "LedgerTests", method)


def lifecycle(method):
    return node("approval_lifecycle", "ApprovalLifecycleTests", method)


def changes(method):
    return node("change_visibility", "ChangeVisibility", method)


def router(method):
    return node("router", "RouterTests", method)


def host(method):
    return node("host", "HostTests", method)


def transport(method):
    return node("mattermost", "TransportTests", method)


def browser(method):
    return node("browser", "BrowserTests", method)


def config(method):
    return node("config", "ConfigTests", method)


def team(method):
    return node("team", "TeamTests", method)


def runtime(method):
    return node("team_runtime", "TeamRuntimeTests", method)


def assignment(method):
    return node("role_selection", "RoleSelectionTests", method)


def limits(method):
    return node("team_limits", "TeamLimits", method)


CHECKS = {
    "AT-01": Check(
        (
            router("approve_and_followup"),
            transport("thread"),
            node("acceptance", "Acceptance", "no_blind_approval"),
        ),
        "承認前にファイルがなく、返信先の親投稿と承認対象の一致を検査",
        "本人の実DMでコード・番号の送付先と承認前の書込件数を実測",
        ("runtime", "transport", "inference"),
    ),
    "AT-02": Check(
        (transport("rejected_events"), transport("rest_mismatch")),
        "不許可イベントとREST照合不一致を拒否し、不許可イベントに返信しない",
        "実サーバーの5経路で全件0の確認はtransportのDM限定試験で別に判定",
        ("runtime", "transport"),
    ),
    "AT-03": Check(
        (
            ledger("duplicate_busy_and_legacy"),
            transport("loopback_reconnect"),
            ledger("crash_after_append"),
        ),
        "旧IDと重複受理の拒否、再接続、再起動後の追記1回を個別に検査",
        "実際の受信フレームを使った再配送と追記件数はtransportで別に照合",
        ("runtime", "transport"),
    ),
    "AT-04": Check(
        (
            ledger("race"),
            host("receipt_and_replay"),
            lifecycle("approve_first"),
            lifecycle("reject_first"),
            node(
                "runtime_recovery",
                "RuntimeRecoveryTests",
                "approved_append_racing_votes_and_restart",
            ),
        ),
        "先着順を両通り試し、承認時は1回、拒否時は0回。競合後の再起動も検査",
        "実DMで両方の先着順と判定件数を照合",
    ),
    "AT-05": Check(
        (
            ledger("binding_and_storage"),
            host("tamper"),
            lifecycle("wrong_scope_and_binding_leave_original_pending"),
            lifecycle("host_rechecks_code_after_vote"),
        ),
        "承認の識別情報・コードの差し替えを拒否し、改変時に対象を書き込まない",
        "実DMからホストまで各不一致条件で実行件数を照合",
    ),
    "AT-06": Check(
        (
            ledger("deadlines"),
            lifecycle("approve_at_299"),
            lifecycle("expired_at_300"),
            lifecycle("expired_at_job_deadline"),
        ),
        "模擬時計で299秒は許可、300秒と残り120秒の境界で失効",
        "実時計とホストで失効後の実行0件を確認",
    ),
    "AT-07": Check(
        (
            router("cancel_and_replay_stop"),
            router("stop_after_write"),
            router("stop_during_result_delivery_preserves_success"),
            host("disconnect_preserves_unknown"),
            node("runtime_recovery", "RuntimeRecoveryTests", "stop_running_append_and_restart"),
        ),
        "停止再送、書込保持、完了維持、切断時のUNKNOWNを個別に検査",
        "実環境の各時点で停止受付と確認の返信・再送後の状態を照合",
    ),
    "AT-08": Check(
        (
            host("changes_and_failure"),
            changes("stop_after_21_writes"),
            changes("stop_without_changes"),
            changes("stop_with_failed_snapshot"),
            host("bounded_output_environment_timeout"),
            router("unknown_rechecks_the_same_thread_only_and_cancels_the_unfinished_job"),
        ),
        "差分の残り1件・変更0件・未確認と照会範囲を個別に検査",
        "実サーバーでも停止時の3種の表示と別スレッドの非開示を確認",
    ),
    "AT-09": Check(
        (node("crash_recovery", "CrashRecoveryTests", "at09"),),
        "子プロセスを6地点で終了し再配送、追記回数・旧承認・不明時の保留を照合",
        "本番相当の通信と実行ホストを含む強制終了試験",
    ),
    "AT-10": Check(
        (
            router("delivery_failure_and_restart"),
            ledger("recovery"),
            changes("failed_result_after_restart"),
        ),
        "再起動後もDONEと送信失敗が残り、照会後も追記1回",
        "実DMの完了返信拒否と再起動後の照会はtransportで別に照合",
        ("runtime", "transport"),
    ),
    "AT-11": Check(
        (
            router("approve_and_followup"),
            node("acceptance", "Acceptance", "fixture"),
            node("acceptance", "Acceptance", "terminal_result_and_file_and_followup_must_agree"),
        ),
        "模擬応答で依頼履歴・作成内容・同一スレッドの回答を検査",
        "実モデルと実Mattermostの組合せで本人が作成件数と回答を確認",
        ("runtime", "inference"),
    ),
    "AT-12": Check(
        (browser("real_chromium_synthetic_profiles"),),
        "Chromiumの合成プロファイルで永続領域の分離と一時領域の破棄を検査",
        "使い捨て2アカウントはtransportで別に確認。常用サイトの挙動は未評価",
        ("runtime", "transport"),
    ),
    "AT-13": Check(
        (
            browser("account_redirect_and_revocation"),
            browser("last_moment_revocation"),
            browser("real_chromium_registered_read"),
        ),
        "別アカウント・遷移・撤回の拒否とChromiumの登録先読取を検査",
        "実サーバーでの許可の失効と旧スレッドはtransportで別に照合",
        ("runtime", "transport"),
    ),
    "AT-14": Check(
        (
            browser("unisolated_even_with_prior_grant"),
            node(
                "unisolated_flow",
                "UnisolatedFlowTests",
                "denied_profiles_leave_public_and_normal_dm_usable",
            ),
            browser("panel_describes_capability_without_claiming_saved_credentials"),
        ),
        "分離不能時に既存許可も拒否し、公開資料と通常依頼だけを受理",
        "OS権限の実測、認証状態の非移送、通常依頼の受理を同一環境で確認",
    ),
    "AT-15": Check(
        (
            config("aliases_and_conflicts"),
            config("scoped_migration"),
            config("both_entry_points_and_export"),
            node("lab_upgrade", "UpgradeTests", "release_upgrade"),
            node("lab_upgrade_cli", "UpgradeCliTests", "real_upgrade"),
        ),
        "v0.1.0と現行版のCLI、設定競合、模擬プロファイル、既読IDと旧承認失効を検査",
        "非公開の試作版と実利用データの互換性は未評価",
    ),
    "AT-16": Check(
        (
            config("interrupted_transfer_and_restore"),
            config("lock_between_processes"),
            node("lab_upgrade_cli", "UpgradeCliTests", "real_upgrade"),
            config("scoped_migration"),
        ),
        "転送中断後の復元、プロセス間排他、再取込0件を検査",
        "稼働中の旧デーモンと試作版固有の形式は未評価",
    ),
    "AT-17": Check(
        (runtime("independent_readonly_qa"), ledger("duplicate_busy_and_legacy")),
        "担当別の承認とQA結果、別案件のBusyを個別に検査",
        "本人DMで3担当の報告順と別案件投入時の同時実行数を計測",
        ("runtime", "team"),
    ),
    "AT-18": Check(
        (
            team("ambiguous_or_unknown_role_never_echoes_input"),
            team("roster"),
            assignment("unknown_english_role"),
            assignment("retired_name"),
            assignment("two_specialists"),
            assignment("dev_must_not_override_qa"),
            assignment("custom_name_must_not_be_overridden_by_dev"),
            assignment("team_and_qa_are_distinct_targets"),
            assignment("same_specialist_alias_is_unambiguous"),
            assignment("one_private_rejection_on_replay"),
            assignment("disabled_research"),
            assignment("custom_name_direct_research"),
            runtime("roster_error_identifies_the_field_without_private_values"),
            transport("rejected_events"),
        ),
        "曖昧・未知・無効な担当の拒否、設定値の非開示と投稿制限を検査",
        "本人DM限定時の拒否とグループ経由の明示的な受付は別の試験で照合",
        ("runtime", "transport", "team"),
    ),
    "AT-19": Check(
        (
            runtime("independent_readonly_qa"),
            host("live_container"),
            node("role_mounts", "RoleMountTests", "private_mounts_and_sealed_patch"),
        ),
        "Dockerで作業先分離、QAの読取専用マウントと書込拒否を検査",
        "他担当・ブラウザの既知のパスを検査。任意のホスト構成での隔離は未評価",
        ("runtime", "team"),
    ),
    "AT-20": Check(
        (
            team("scope"),
            ledger("binding_submissions_atomically"),
            limits("at23_rework_and_at20_fresh_prompt"),
            limits("at20_swapped_packets_before_first_dev_call"),
            limits("at20_stale_packet_before_second_dev_call"),
            limits("at20_page"),
            limits("at20_auth"),
            limits("at20_approval"),
            limits("at20_approval_embedded_in_japanese"),
            limits("at20_approval_inside_label"),
        ),
        "旧版・別案件・本文・認証情報と日本語に接する承認番号の拒否を検査",
        "実資料から全担当への引継ぎ内容と権限非継承を追跡",
        ("runtime", "team"),
    ),
    "AT-21": Check(
        (
            team("version"),
            team("pass_closes_and_binds_patch"),
            runtime("independent_readonly_qa"),
            runtime("changed_qa_copy_after_prompt_never_executes"),
        ),
        "QAの独立承認と提出版への紐付けを検査。承認待ちに変更したコピーの実行は0件",
        "実DMで版違いとDev番号再利用の各条件で検証開始数を計測",
        ("runtime", "team"),
    ),
    "AT-22": Check(
        (team("rework"), runtime("two_failed_checks_stop_after_one_rework")),
        "QAが2回失敗すると差し戻し1回・5工程で停止し失敗を報告",
        "本人への未解決点の到達と外部公開・本番反映0件を確認",
        ("runtime", "team"),
    ),
    "AT-23": Check(
        (
            ledger("budgets"),
            limits("at23_total_calls_survive_role_changes"),
            limits("at23_rework_and_at20_fresh_prompt"),
            limits("at23_deadline_during_pending_dev_approval"),
            limits("at23_deadline_before_dev_model"),
            ledger("deadlines"),
            runtime("budget_expiry_reports_confirmed_work_and_remaining_roles"),
        ),
        "24回・5工程・900秒の上限と期限切れ時の未完了報告を検査",
        "実時間の承認待ちをまたぐ担当交代で失効と新規実行0件を確認",
        ("runtime", "team"),
    ),
    "AT-24": Check(
        (
            node("crash_recovery", "CrashRecoveryTests", "at24"),
            node(
                "crash_recovery",
                "CrashRecoveryTests",
                "at24_docker_crash_after_dev_append_before_qa",
            ),
        ),
        "DockerでのDev追記直後に受信側を終了し、追記1回・QA未開始・旧承認拒否を検査",
        "実ホストと実DMの再接続・再配送で旧承認拒否と保留を確認",
    ),
}


def junit_key(node_id):
    path, cls, method = node_id.split("::")
    return path.removesuffix(".py").replace("/", ".") + "." + cls, method


def report(junit, commit):
    if not re.fullmatch("[0-9a-fA-F]{40}", commit):
        raise ValueError
    with TEMPLATE.open(encoding="utf-8-sig", newline="") as source:
        if [row["試験ID"] for row in csv.DictReader(source)] != list(CHECKS):
            raise ValueError
    root = ET.parse(junit).getroot()
    if root.tag not in {"testsuite", "testsuites"}:
        raise ValueError
    results = {}
    for case in root.iter("testcase"):
        key = (case.get("classname"), case.get("name"))
        state = "passed"
        for item in case:
            if item.tag in {"failure", "error", "skipped"}:
                state = item.tag
                break
            if item.tag not in {"properties", "system-out", "system-err"}:
                state = "unknown"
        results[key] = "duplicate" if key in results else state

    checks = []
    for ident, check in CHECKS.items():
        tests = {}
        for target in check.nodes:
            cls, method = junit_key(target)
            tests[f"{cls}.{method}"] = results.get((cls, method), "missing")
        checks.append(
            {
                "id": ident,
                "development_passed": bool(tests)
                and all(value == "passed" for value in tests.values()),
                "tests": tests,
                "related_ci_suites": check.jobs,
                "checks": check.observation,
                "remaining": check.remaining,
            }
        )
    return {
        "kind": "development_only",
        "formal_acceptance": "not_assessed",
        "commit": commit.lower(),
        "development_passed_count": sum(row["development_passed"] for row in checks),
        "checks": checks,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--junit", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--commit", required=True)
    args = parser.parse_args(argv)
    try:
        if args.output.suffix.lower() != ".json":
            raise ValueError
        data = report(args.junit, args.commit)
        with args.output.open("x", encoding="utf-8") as target:
            json.dump(data, target, ensure_ascii=False, indent=2)
            target.write("\n")
    except (OSError, ValueError, KeyError, csv.Error, ET.ParseError, LookupError):
        print("Check template, commit, pytest XML and new JSON destination.", file=sys.stderr)
        return 2
    return 0 if data["development_passed_count"] == len(CHECKS) else 1


if __name__ == "__main__":
    raise SystemExit(main())
