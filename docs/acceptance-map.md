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
旧版での移行や本人環境の結果は別途記録する。

## 固定対応

各ノードは `python -m pytest -q` の引数として指定できる。複数ある場合は全件を対象とする。

| 試験ID | pytestノードID | 関連CI | 再現する観測 | 残る確認 |
| --- | --- | --- | --- | --- |
| AT-01 | `tests/test_router.py::RouterTests::test_approve_and_followup`<br>`tests/test_mattermost.py::TransportTests::test_thread`<br>`tests/test_acceptance.py::Acceptance::test_no_blind_approval` | runtime, transport, inference | 承認前にファイルがなく、返信先の親投稿と承認対象の一致を検査 | 本人の実DMでコード・番号の送付先と承認前の書込件数を実測 |
| AT-02 | `tests/test_mattermost.py::TransportTests::test_rejected_events`<br>`tests/test_mattermost.py::TransportTests::test_rest_mismatch` | runtime, transport | 不許可イベントとREST照合不一致を拒否し、不許可イベントに返信しない | 実サーバーの5種類の投稿ごとにジョブ・実行・返信件数を照合 |
| AT-03 | `tests/test_ledger.py::LedgerTests::test_duplicate_busy_and_legacy`<br>`tests/test_mattermost.py::TransportTests::test_loopback_reconnect`<br>`tests/test_ledger.py::LedgerTests::test_crash_after_append` | runtime, transport | 旧IDと重複受理の拒否、再接続、再起動後の追記1回を個別に検査 | 実接続で同一投稿を全段階に再配送して開始総数を計測 |
| AT-04 | `tests/test_ledger.py::LedgerTests::test_race`<br>`tests/test_host.py::HostTests::test_receipt_and_replay` | runtime | 同時投票の成立は1件、同一要求の再実行を拒否 | 両方の先着順を固定しホストへの判定到達数と実行数を計測 |
| AT-05 | `tests/test_ledger.py::LedgerTests::test_binding_and_storage`<br>`tests/test_host.py::HostTests::test_tamper` | runtime | 承認の識別情報・コードの差し替えを拒否し、改変時に対象を書き込まない | 実DMからホストまで各不一致条件で実行件数を照合 |
| AT-06 | `tests/test_ledger.py::LedgerTests::test_deadlines` | runtime | 模擬時計で299秒は許可、300秒と残り120秒の境界で失効 | 実時計とホストで失効後の実行0件を確認 |
| AT-07 | `tests/test_router.py::RouterTests::test_cancel_and_replay_stop`<br>`tests/test_router.py::RouterTests::test_stop_after_write`<br>`tests/test_router.py::RouterTests::test_stop_during_result_delivery_preserves_success`<br>`tests/test_host.py::HostTests::test_disconnect_preserves_unknown` | runtime | 停止再送、書込保持、完了維持、切断時のUNKNOWNを個別に検査 | 実環境の各時点で停止受付と確認の返信・再送後の状態を照合 |
| AT-08 | `tests/test_host.py::HostTests::test_changes_and_failure`<br>`tests/test_host.py::HostTests::test_bounded_output_environment_timeout`<br>`tests/test_router.py::RouterTests::test_unknown_rechecks_the_same_thread_only_and_cancels_the_unfinished_job` | runtime | 差分の残り1件・変更0件・未確認と照会範囲を個別に検査 | 停止返信の各表示と別スレッドへのパス開示0件を実測 |
| AT-09 | `tests/test_crash_recovery.py::CrashRecoveryTests::test_at09` | runtime | 子プロセスを6地点で終了し再配送、追記回数・旧承認・不明時の保留を照合 | 本番相当の通信と実行ホストを含む強制終了試験 |
| AT-10 | `tests/test_router.py::RouterTests::test_delivery_failure_and_restart`<br>`tests/test_ledger.py::LedgerTests::test_recovery` | runtime, transport | 再起動後もDONEと送信失敗が残り、照会後も追記1回 | 実DMで完了返信のみ失敗させて再起動後に照会 |
| AT-11 | `tests/test_router.py::RouterTests::test_approve_and_followup`<br>`tests/test_acceptance.py::Acceptance::test_fixture`<br>`tests/test_acceptance.py::Acceptance::test_terminal_result_and_file_and_followup_must_agree` | runtime, inference | 模擬応答で依頼履歴・作成内容・同一スレッドの回答を検査 | 実モデルと実Mattermostの組合せで本人が作成件数と回答を確認 |
| AT-12 | `tests/test_browser.py::BrowserTests::test_real_chromium_synthetic_profiles` | runtime | Chromiumの合成プロファイルで永続領域の分離と一時領域の破棄を検査 | 実機で別アカウントのログイン維持と再起動後の混在有無を確認 |
| AT-13 | `tests/test_browser.py::BrowserTests::test_account_redirect_and_revocation`<br>`tests/test_browser.py::BrowserTests::test_last_moment_revocation`<br>`tests/test_browser.py::BrowserTests::test_real_chromium_registered_read` | runtime | 別アカウント・遷移・撤回の拒否とChromiumの登録先読取を検査 | 実サイトの失効・再許可後の旧スレッドを含め本文送信数を計測 |
| AT-14 | `tests/test_browser.py::BrowserTests::test_unisolated_even_with_prior_grant`<br>`tests/test_browser.py::BrowserTests::test_panel_describes_capability_without_claiming_saved_credentials` | runtime | 分離不能時の共有不可表示と既存許可の無効化を検査 | OS権限の実測、認証状態の非移送、通常依頼の受理を同一環境で確認 |
| AT-15 | `tests/test_config.py::ConfigTests::test_aliases_and_conflicts`<br>`tests/test_config.py::ConfigTests::test_scoped_migration`<br>`tests/test_config.py::ConfigTests::test_both_entry_points_and_export` | runtime | 現行の両入口と模擬旧データで設定競合・移行・既読ID・旧承認拒否を検査 | 旧リリース固有のCLIと実際の保存形式で移行前後を比較 |
| AT-16 | `tests/test_config.py::ConfigTests::test_interrupted_transfer_and_restore`<br>`tests/test_config.py::ConfigTests::test_lock_between_processes`<br>`tests/test_config.py::ConfigTests::test_scoped_migration` | runtime | 転送中断後の復元、プロセス間排他、再取込0件を検査 | 旧版と新版の実バイナリ同時起動で二重実行・自動再開の有無を計測 |
| AT-17 | `tests/test_team_runtime.py::TeamRuntimeTests::test_independent_readonly_qa`<br>`tests/test_ledger.py::LedgerTests::test_duplicate_busy_and_legacy` | runtime, team | 担当別の承認とQA結果、別案件のBusyを個別に検査 | 本人DMで3担当の報告順と別案件投入時の同時実行数を計測 |
| AT-18 | `tests/test_team.py::TeamTests::test_ambiguous_or_unknown_role_never_echoes_input`<br>`tests/test_team.py::TeamTests::test_roster`<br>`tests/test_team_runtime.py::TeamRuntimeTests::test_roster_error_identifies_the_field_without_private_values`<br>`tests/test_mattermost.py::TransportTests::test_rejected_events` | runtime, transport, team | 曖昧・未知・無効な担当の拒否、設定値の非開示と投稿制限を検査 | 実DMへの確認返信と公開・グループ宛の割当・開示件数を照合 |
| AT-19 | `tests/test_team_runtime.py::TeamRuntimeTests::test_independent_readonly_qa`<br>`tests/test_host.py::HostTests::test_live_container` | runtime, team | Dockerで作業先分離、QAの読取専用マウントと書込拒否を検査 | 全担当間の非共有領域とログイン保存先に対する実権限の相互検査 |
| AT-20 | `tests/test_team.py::TeamTests::test_scope`<br>`tests/test_ledger.py::LedgerTests::test_binding_submissions_atomically` | runtime, team | 旧版・別案件・承認付き参照と原文や秘密の例を拒否し工程を拘束 | 実資料から全担当への引継ぎ内容と権限非継承を追跡 |
| AT-21 | `tests/test_team.py::TeamTests::test_version`<br>`tests/test_team.py::TeamTests::test_pass_closes_and_binds_patch`<br>`tests/test_team_runtime.py::TeamRuntimeTests::test_independent_readonly_qa` | runtime, team | 改変版の拒否、QA独立承認と結果の修正版への紐付けを検査 | 実DMで版違いとDev番号再利用の各条件で検証開始数を計測 |
| AT-22 | `tests/test_team.py::TeamTests::test_rework`<br>`tests/test_team_runtime.py::TeamRuntimeTests::test_two_failed_checks_stop_after_one_rework` | runtime, team | QAが2回失敗すると差し戻し1回・5工程で停止し失敗を報告 | 本人への未解決点の到達と外部公開・本番反映0件を確認 |
| AT-23 | `tests/test_ledger.py::LedgerTests::test_budgets`<br>`tests/test_ledger.py::LedgerTests::test_deadlines`<br>`tests/test_team_runtime.py::TeamRuntimeTests::test_budget_expiry_reports_confirmed_work_and_remaining_roles` | runtime, team | 24回・5工程・900秒の上限と期限切れ時の未完了報告を検査 | 実時間の承認待ちをまたぐ担当交代で失効と新規実行0件を確認 |
| AT-24 | `tests/test_crash_recovery.py::CrashRecoveryTests::test_at24` | runtime | Dev追記後に子プロセスを終了し、追記1回・QA未開始・UNKNOWN保留を検査 | 実ホストと実DMの再接続・再配送で旧承認拒否と保留を確認 |
