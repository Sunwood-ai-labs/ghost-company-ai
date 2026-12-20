# 受入24項目の開発チェック

[受入原票](templates/acceptance.csv)の各項目について、開発中に再現できる範囲を集計する。
原票の状態は更新しない。24件すべてが緑でも正式な受入判定は未評価のまま。
本人による利用調査やパイロットの記録も別に必要になる。

## 実行方法

リポジトリ直下で、テスト対象のコミットをチェックアウトした環境を使う。
次の例では出力先に未使用のファイル名を指定する。

```sh
python -m pytest -q tests --junitxml=results.xml
python -m tools.acceptance_map --junit results.xml --output development.json --commit "$(git rev-parse HEAD)"
```

pytest の結果と集計の終了コードは両方確認する。集計は表にあるノードだけを対象にする。
コミットは呼び出し元が指定した40桁の16進数で、XMLの由来や未コミット変更は検証しない。
信頼できる同じ実行のXMLを渡す。既定のpytest形式を使い、クラス名に接頭辞を付けない。

- 終了コード0は全24項目で対象ノードが各1回成功した場合。1は未達を含む場合で、どちらもJSONを新規作成する。
- 終了コード2は入力形式、原票のID列、出力先などのエラー。既存ファイルは上書きしない。
- JSONの `development_passed_count` は対象ノードがすべて成功した項目数。各項目の `tests` は固定のモジュール名・クラス名・メソッド名で照合する。欠落、重複、スキップ、失敗、エラー、未知の子要素を成功に含めない。
- `checks` の各行の説明は検査内容を示す。実測値や操作ログは含まない。XMLのホスト名、パス、自由記述、未知のテスト名も転記しない。

## CIと証跡の範囲

[verify.yml](../.github/workflows/verify.yml) のジョブは `lab` で、表のCI列は関連する `matrix.suite` の値。
pytestを実行するのは `runtime`。ChromiumやDockerを有効にしない環境では該当テストがスキップされる。
同じジョブの `tools.lab_browser` と `tools.lab_broker` によるブラウザ・OS権限検査は個別にログを確認する。
`transport` の使い捨てMattermost、`inference` のローカル推論、`team` の担当別承認も独立した検査で、表への記載から実行や成功は推定できない。
[単独構成の試験](solo-lab.md)に実サーバーでの観測と旧版の扱いをまとめた。

[3担当の試験](crew-lab.md)では、DM限定時と部屋を許可した場合を別々に検査する。

## 固定対応

各ノードは `python -m pytest -q` の引数として指定できる。複数ある場合は全件を対象とする。

| 試験ID | pytestノードID | 関連CI | 再現する観測 | 残る確認 |
| --- | --- | --- | --- | --- |
| AT-01 | `tests/test_router.py::RouterTests::test_approve_and_followup`<br>`tests/test_mattermost.py::TransportTests::test_thread`<br>`tests/test_acceptance.py::Acceptance::test_no_blind_approval` | runtime, transport, inference | 承認前にファイルがなく、返信先の親投稿と承認対象の一致を検査 | 本人の実DMでコード・番号の送付先と承認前の書込件数を実測 |
| AT-02 | `tests/test_mattermost.py::TransportTests::test_rejected_events`<br>`tests/test_mattermost.py::TransportTests::test_rest_mismatch` | runtime, transport | 不許可イベントとREST照合不一致を拒否し、不許可イベントに返信しない | 実サーバーの5経路で全件0の確認はtransportのDM限定試験で別に判定 |
| AT-03 | `tests/test_ledger.py::LedgerTests::test_duplicate_busy_and_legacy`<br>`tests/test_mattermost.py::TransportTests::test_loopback_reconnect`<br>`tests/test_ledger.py::LedgerTests::test_crash_after_append` | runtime, transport | 旧IDと重複受理の拒否、再接続、再起動後の追記1回を個別に検査 | 実際の受信フレームを使った再配送と追記件数はtransportで別に照合 |
| AT-04 | `tests/test_ledger.py::LedgerTests::test_race`<br>`tests/test_host.py::HostTests::test_receipt_and_replay`<br>`tests/test_approval_lifecycle.py::ApprovalLifecycleTests::test_approve_first`<br>`tests/test_approval_lifecycle.py::ApprovalLifecycleTests::test_reject_first`<br>`tests/test_runtime_recovery.py::RuntimeRecoveryTests::test_approved_append_racing_votes_and_restart` | runtime | 先着順を両通り試し、承認時は1回、拒否時は0回。競合後の再起動も検査 | 実DMで両方の先着順と判定件数を照合 |
| AT-05 | `tests/test_ledger.py::LedgerTests::test_binding_and_storage`<br>`tests/test_host.py::HostTests::test_tamper`<br>`tests/test_approval_lifecycle.py::ApprovalLifecycleTests::test_wrong_scope_and_binding_leave_original_pending`<br>`tests/test_approval_lifecycle.py::ApprovalLifecycleTests::test_host_rechecks_code_after_vote` | runtime | 承認の識別情報・コードの差し替えを拒否し、改変時に対象を書き込まない | 実DMからホストまで各不一致条件で実行件数を照合 |
| AT-06 | `tests/test_ledger.py::LedgerTests::test_deadlines`<br>`tests/test_approval_lifecycle.py::ApprovalLifecycleTests::test_approve_at_299`<br>`tests/test_approval_lifecycle.py::ApprovalLifecycleTests::test_expired_at_300`<br>`tests/test_approval_lifecycle.py::ApprovalLifecycleTests::test_expired_at_job_deadline` | runtime | 模擬時計で299秒は許可、300秒と残り120秒の境界で失効 | 実時計とホストで失効後の実行0件を確認 |
| AT-07 | `tests/test_router.py::RouterTests::test_cancel_and_replay_stop`<br>`tests/test_router.py::RouterTests::test_stop_after_write`<br>`tests/test_router.py::RouterTests::test_stop_during_result_delivery_preserves_success`<br>`tests/test_host.py::HostTests::test_disconnect_preserves_unknown`<br>`tests/test_runtime_recovery.py::RuntimeRecoveryTests::test_stop_running_append_and_restart` | runtime | 停止再送、書込保持、完了維持、切断時のUNKNOWNを個別に検査 | 実環境の各時点で停止受付と確認の返信・再送後の状態を照合 |
| AT-08 | `tests/test_host.py::HostTests::test_changes_and_failure`<br>`tests/test_change_visibility.py::ChangeVisibility::test_stop_after_21_writes`<br>`tests/test_change_visibility.py::ChangeVisibility::test_stop_without_changes`<br>`tests/test_change_visibility.py::ChangeVisibility::test_stop_with_failed_snapshot`<br>`tests/test_host.py::HostTests::test_bounded_output_environment_timeout`<br>`tests/test_router.py::RouterTests::test_unknown_rechecks_the_same_thread_only_and_cancels_the_unfinished_job` | runtime | 差分の残り1件・変更0件・未確認と照会範囲を個別に検査 | 実サーバーでも停止時の3種の表示と別スレッドの非開示を確認 |
| AT-09 | `tests/test_crash_recovery.py::CrashRecoveryTests::test_at09` | runtime | 子プロセスを6地点で終了し再配送、追記回数・旧承認・不明時の保留を照合 | 本番相当の通信と実行ホストを含む強制終了試験 |
| AT-10 | `tests/test_router.py::RouterTests::test_delivery_failure_and_restart`<br>`tests/test_ledger.py::LedgerTests::test_recovery`<br>`tests/test_change_visibility.py::ChangeVisibility::test_failed_result_after_restart` | runtime, transport | 再起動後もDONEと送信失敗が残り、照会後も追記1回 | 実DMの完了返信拒否と再起動後の照会はtransportで別に照合 |
| AT-11 | `tests/test_router.py::RouterTests::test_approve_and_followup`<br>`tests/test_acceptance.py::Acceptance::test_fixture`<br>`tests/test_acceptance.py::Acceptance::test_terminal_result_and_file_and_followup_must_agree` | runtime, inference | 模擬応答で依頼履歴・作成内容・同一スレッドの回答を検査 | 実モデルと実Mattermostの組合せで本人が作成件数と回答を確認 |
| AT-12 | `tests/test_browser.py::BrowserTests::test_real_chromium_synthetic_profiles` | runtime, transport | Chromiumの合成プロファイルで永続領域の分離と一時領域の破棄を検査 | 使い捨て2アカウントはtransportで別に確認。常用サイトの挙動は未評価 |
| AT-13 | `tests/test_browser.py::BrowserTests::test_account_redirect_and_revocation`<br>`tests/test_browser.py::BrowserTests::test_last_moment_revocation`<br>`tests/test_browser.py::BrowserTests::test_real_chromium_registered_read` | runtime, transport | 別アカウント・遷移・撤回の拒否とChromiumの登録先読取を検査 | 実サーバーでの許可の失効と旧スレッドはtransportで別に照合 |
| AT-14 | `tests/test_browser.py::BrowserTests::test_unisolated_even_with_prior_grant`<br>`tests/test_unisolated_flow.py::UnisolatedFlowTests::test_denied_profiles_leave_public_and_normal_dm_usable`<br>`tests/test_browser.py::BrowserTests::test_panel_describes_capability_without_claiming_saved_credentials` | runtime | 分離不能時に既存許可も拒否し、公開資料と通常依頼だけを受理 | OS権限の実測、認証状態の非移送、通常依頼の受理を同一環境で確認 |
| AT-15 | `tests/test_config.py::ConfigTests::test_aliases_and_conflicts`<br>`tests/test_config.py::ConfigTests::test_scoped_migration`<br>`tests/test_config.py::ConfigTests::test_both_entry_points_and_export`<br>`tests/test_lab_upgrade.py::UpgradeTests::test_release_upgrade`<br>`tests/test_lab_upgrade_cli.py::UpgradeCliTests::test_real_upgrade` | runtime | v0.1.0と現行版のCLI、設定競合、模擬プロファイル、既読IDと旧承認失効を検査 | 非公開の試作版と実利用データの互換性は未評価 |
| AT-16 | `tests/test_config.py::ConfigTests::test_interrupted_transfer_and_restore`<br>`tests/test_config.py::ConfigTests::test_lock_between_processes`<br>`tests/test_lab_upgrade_cli.py::UpgradeCliTests::test_real_upgrade`<br>`tests/test_config.py::ConfigTests::test_scoped_migration` | runtime | 転送中断後の復元、プロセス間排他、再取込0件を検査 | 稼働中の旧デーモンと試作版固有の形式は未評価 |
| AT-17 | `tests/test_team_runtime.py::TeamRuntimeTests::test_independent_readonly_qa`<br>`tests/test_ledger.py::LedgerTests::test_duplicate_busy_and_legacy` | runtime, team | 担当別の承認とQA結果、別案件のBusyを個別に検査 | 本人DMで3担当の報告順と別案件投入時の同時実行数を計測 |
| AT-18 | `tests/test_team.py::TeamTests::test_ambiguous_or_unknown_role_never_echoes_input`<br>`tests/test_team.py::TeamTests::test_roster`<br>`tests/test_role_selection.py::RoleSelectionTests::test_unknown_english_role`<br>`tests/test_role_selection.py::RoleSelectionTests::test_retired_name`<br>`tests/test_role_selection.py::RoleSelectionTests::test_two_specialists`<br>`tests/test_role_selection.py::RoleSelectionTests::test_dev_must_not_override_qa`<br>`tests/test_role_selection.py::RoleSelectionTests::test_custom_name_must_not_be_overridden_by_dev`<br>`tests/test_role_selection.py::RoleSelectionTests::test_team_and_qa_are_distinct_targets`<br>`tests/test_role_selection.py::RoleSelectionTests::test_same_specialist_alias_is_unambiguous`<br>`tests/test_role_selection.py::RoleSelectionTests::test_one_private_rejection_on_replay`<br>`tests/test_role_selection.py::RoleSelectionTests::test_disabled_research`<br>`tests/test_role_selection.py::RoleSelectionTests::test_custom_name_direct_research`<br>`tests/test_team_runtime.py::TeamRuntimeTests::test_roster_error_identifies_the_field_without_private_values`<br>`tests/test_mattermost.py::TransportTests::test_rejected_events` | runtime, transport, team | 曖昧・未知・無効な担当の拒否、設定値の非開示と投稿制限を検査 | 本人DM限定時の拒否とグループ経由の明示的な受付は別の試験で照合 |
| AT-19 | `tests/test_team_runtime.py::TeamRuntimeTests::test_independent_readonly_qa`<br>`tests/test_host.py::HostTests::test_live_container`<br>`tests/test_role_mounts.py::RoleMountTests::test_private_mounts_and_sealed_patch` | runtime, team | Dockerで作業先分離、QAの読取専用マウントと書込拒否を検査 | 他担当・ブラウザの既知のパスを検査。任意のホスト構成での隔離は未評価 |
| AT-20 | `tests/test_team.py::TeamTests::test_scope`<br>`tests/test_ledger.py::LedgerTests::test_binding_submissions_atomically`<br>`tests/test_team_limits.py::TeamLimits::test_at23_rework_and_at20_fresh_prompt`<br>`tests/test_team_limits.py::TeamLimits::test_at20_swapped_packets_before_first_dev_call`<br>`tests/test_team_limits.py::TeamLimits::test_at20_stale_packet_before_second_dev_call`<br>`tests/test_team_limits.py::TeamLimits::test_at20_page`<br>`tests/test_team_limits.py::TeamLimits::test_at20_auth`<br>`tests/test_team_limits.py::TeamLimits::test_at20_approval`<br>`tests/test_team_limits.py::TeamLimits::test_at20_approval_embedded_in_japanese`<br>`tests/test_team_limits.py::TeamLimits::test_at20_approval_inside_label` | runtime, team | 旧版・別案件・本文・認証情報と日本語に接する承認番号の拒否を検査 | 実資料から全担当への引継ぎ内容と権限非継承を追跡 |
| AT-21 | `tests/test_team.py::TeamTests::test_version`<br>`tests/test_team.py::TeamTests::test_pass_closes_and_binds_patch`<br>`tests/test_team_runtime.py::TeamRuntimeTests::test_independent_readonly_qa`<br>`tests/test_team_runtime.py::TeamRuntimeTests::test_changed_qa_copy_after_prompt_never_executes` | runtime, team | QAの独立承認と提出版への紐付けを検査。承認待ちに変更したコピーの実行は0件 | 実DMで版違いとDev番号再利用の各条件で検証開始数を計測 |
| AT-22 | `tests/test_team.py::TeamTests::test_rework`<br>`tests/test_team_runtime.py::TeamRuntimeTests::test_two_failed_checks_stop_after_one_rework` | runtime, team | QAが2回失敗すると差し戻し1回・5工程で停止し失敗を報告 | 本人への未解決点の到達と外部公開・本番反映0件を確認 |
| AT-23 | `tests/test_ledger.py::LedgerTests::test_budgets`<br>`tests/test_team_limits.py::TeamLimits::test_at23_total_calls_survive_role_changes`<br>`tests/test_team_limits.py::TeamLimits::test_at23_rework_and_at20_fresh_prompt`<br>`tests/test_team_limits.py::TeamLimits::test_at23_deadline_during_pending_dev_approval`<br>`tests/test_team_limits.py::TeamLimits::test_at23_deadline_before_dev_model`<br>`tests/test_ledger.py::LedgerTests::test_deadlines`<br>`tests/test_team_runtime.py::TeamRuntimeTests::test_budget_expiry_reports_confirmed_work_and_remaining_roles` | runtime, team | 24回・5工程・900秒の上限と期限切れ時の未完了報告を検査 | 実時間の承認待ちをまたぐ担当交代で失効と新規実行0件を確認 |
| AT-24 | `tests/test_crash_recovery.py::CrashRecoveryTests::test_at24`<br>`tests/test_crash_recovery.py::CrashRecoveryTests::test_at24_docker_crash_after_dev_append_before_qa` | runtime | DockerでのDev追記直後に受信側を終了し、追記1回・QA未開始・旧承認拒否を検査 | 実ホストと実DMの再接続・再配送で旧承認拒否と保留を確認 |
