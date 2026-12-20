# M3 Code のツール定義と Ghost Company v0.3.0

[判定基準と現行版への変更点](../comparison.md) · [CSV形式](m3-tools.csv) · [全表の集計](counts.md)

| 比較する項目 | 合計 | 相当 | 一部 | 未実装 | 対象外 | 未検証 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| M3 Code のツール定義 | 94 | 0 | 13 | 81 | 0 | 0 |

判定は公開時点のソースに基づきます。リンクは検査した版の該当行を開きます。

公開ソース上のツール定義です。クライアント・権限・設定によって利用時に見えるツールは変わります。

| 上流の操作 | 機能表 | 判定 | 差分 |
| --- | --- | --- | --- |
| [`t3_attachment_prepare_upload`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/attachment/tools.ts#L34) | [M3-05](m3.md) | 未実装 | 添付用の一時アップロードURLをBotから発行できない。 |
| [`t3_attachment_discard`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/attachment/tools.ts#L44) | [M3-05](m3.md) | 未実装 | 送信前のアップロードをIDで破棄する保管先がない。 |
| [`t3_thread_send_attachments`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/attachment/tools.ts#L50) | [M3-05](m3.md) | 未実装 | 保存済み添付を指定スレッドへ新規投稿する操作はない。 |
| [`device_list`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/device/tools.ts#L30) | [M3-64](m3.md) | 未実装 | ホストごとの仮想端末や起動可否を列挙できない。 |
| [`device_open`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/device/tools.ts#L51) | [M3-64](m3.md) | 未実装 | 仮想端末を選んで会話に接続するパネルがない。 |
| [`device_screenshot`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/device/tools.ts#L73) | [M3-64](m3.md) | 未実装 | 接続した端末の画面をPNGで取得できない。 |
| [`device_close`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/device/tools.ts#L88) | [M3-64](m3.md) | 未実装 | 会話から端末を外す操作や電源停止を扱わない。 |
| [`t3_environment_read`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/environment/tools.ts#L41) | [M3-54](m3.md) | 未実装 | サーバー識別情報と全体設定を会話から照会できない。 |
| [`t3_environment_preferences_update`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/environment/tools.ts#L56) | [M3-54](m3.md) | 一部 | setupで接続設定を保存できるが、会話から稼働環境の設定を変更できない。 |
| [`html_preview`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/html/tools.ts#L30) | [M3-63](m3.md) | 未実装 | HTMLを事前描画してPNG・高さ・コンソール出力を返す入口がない。 |
| [`html_render`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/html/tools.ts#L79) | [M3-63](m3.md) | 未実装 | WebプラグインはMermaid・SysMLを描画するが、任意HTMLを会話に埋め込めない。 |
| [`list_issues`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/issues/tools.ts#L241) | [M3-42](m3.md) | 未実装 | リポジトリのIssueを更新順に取得できない。 |
| [`read_issue`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/issues/tools.ts#L267) | [M3-42](m3.md) | 未実装 | Issueの本文・担当者・コメント・関連PRを取得できない。 |
| [`create_issue`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/issues/tools.ts#L281) | [M3-42](m3.md) | 未実装 | 会社メニューの案内からBotがIssueを起票する機能はない。 |
| [`comment_on_issue`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/issues/tools.ts#L307) | [M3-42](m3.md) | 未実装 | 外部Issueにコメントを投稿できない。 |
| [`set_issue_state`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/issues/tools.ts#L323) | [M3-42](m3.md) | 未実装 | Issueの状態を取得して開閉や移行を指示できない。 |
| [`link_issue`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/issues/tools.ts#L341) | [M3-42](m3.md) | 未実装 | 案件にIssueを関連付けて表示する欄がない。 |
| [`unlink_issue`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/issues/tools.ts#L355) | [M3-42](m3.md) | 未実装 | 案件とIssueの関連だけを解除する操作がない。 |
| [`list_thread_issues`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/issues/tools.ts#L368) | [M3-42](m3.md) | 未実装 | 返信スレッドに紐づくIssueを一覧化できない。 |
| [`send_to_user`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/message/tools.ts#L11) | [M3-58](m3.md) | 一部 | 進捗を途中返信するが、モデルが任意のMarkdownをそのまま送る専用操作はない。 |
| [`orchestrator_capabilities`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L75) | [M3-25](m3.md) | 未実装 | 名簿の検査はできるが、委任可能な提供元・モデル・権限の組合せは検索できない。 |
| [`delegate_task`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L89) | [M3-25](m3.md) | 一部 | !consultやチーム依頼で役割を指定できるが、子ごとにモデルや実行権限を選べない。 |
| [`task_status`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L103) | [M3-26](m3.md) | 一部 | !statusで案件の担当工程を追えるが、子タスクID単位で結果を取得できない。 |
| [`task_cancel`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L118) | [M3-26](m3.md) | 一部 | !stopは案件全体を停止する。指定した子だけを取り消せない。 |
| [`t3_workflow_stop`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L131) | [M3-29](m3.md) | 一部 | !stopでチームの進行を止められるが、実行中のワークフローを指揮役IDで選べない。 |
| [`t3_background_wait`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L146) | [M3-27](m3.md) | 未実装 | バックグラウンド処理のIDを登録して会話を実行中に保つ操作がない。M3では待機機能の有効時に限る。 |
| [`schedule_task`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L170) | [M3-30](m3.md) | 未実装 | 実行日時と依頼文を組にして予約できない。 |
| [`list_scheduled_tasks`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L183) | [M3-30](m3.md) | 未実装 | 予約IDやプロジェクトで定期実行の設定を照会できない。 |
| [`delete_scheduled_task`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L197) | [M3-30](m3.md) | 未実装 | 予約を指定して削除し、進行中の実行も止める操作はない。 |
| [`request_secret`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L209) | [M3-46](m3.md) | 未実装 | 起動時のトークン入力に限られ、作業途中で秘密値を非公開カードに求められない。 |
| [`create_threads`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L224) | [M3-24](m3.md) | 未実装 | 同じ作業先で複数の独立した会話を一括起動できない。 |
| [`t3_thread_list`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L238) | [M3-21](m3.md) | 未実装 | Botからプロジェクト横断で会話を新着順に列挙できない。 |
| [`t3_thread_read`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L252) | [M3-27](m3.md) | 未実装 | !statusは依頼元の状態を返す。任意の会話IDで本文や活動履歴を読めない。 |
| [`t3_thread_update`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L267) | [M3-21](m3.md) | 未実装 | 会話名の変更や履歴からのタイトル再生成を受け付けない。 |
| [`t3_thread_send`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L284) | [M3-27](m3.md) | 未実装 | 部屋と専用DMの転送先は固定で、他の会話を指定して指示を送れない。 |
| [`t3_thread_wait`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L297) | [M3-27](m3.md) | 未実装 | 別スレッドの実行IDを指定して終了まで待つ入口がない。 |
| [`t3_thread_interrupt`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L311) | [M3-27](m3.md) | 未実装 | !stopは依頼元で使う。他の会話をID指定して割り込めない。 |
| [`t3_environment_links`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L323) | [M3-68](m3.md) | 未実装 | リンク済み実行ホストの一覧や応答状況を取得できない。M3では環境リンク無効時に非表示。 |
| [`t3_environment_link`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L337) | [M3-68](m3.md) | 未実装 | 別マシンをペアリングして実行先に追加できない。M3では環境リンク無効時に非表示。 |
| [`t3_environment_unlink`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts#L351) | [M3-68](m3.md) | 未実装 | 連携ホストを削除して相手側のセッションを終了する機能がない。M3では環境リンク無効時に非表示。 |
| [`preview_status`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/preview/tools.ts#L60) | [M3-59](m3.md) | 未実装 | !checkは登録先を照合するだけで、タブの所有者・読込状態・画面幅は返さない。 |
| [`preview_open`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/preview/tools.ts#L78) | [M3-59](m3.md) | 一部 | !checkで登録URLを開いて照合できるが、任意URLを共有タブに開けない。 |
| [`preview_dialog`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/preview/tools.ts#L94) | [M3-60](m3.md) | 未実装 | ページの確認ダイアログに応答したり文字を入力したりできない。 |
| [`preview_navigate`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/preview/tools.ts#L105) | [M3-60](m3.md) | 未実装 | 選択したタブを任意URLや開発サーバーのポートへ移動できない。 |
| [`preview_resize`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/preview/tools.ts#L116) | [M3-61](m3.md) | 未実装 | 検証用ブラウザの表示幅や高さを指定できない。 |
| [`preview_set_appearance`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/preview/tools.ts#L129) | [M3-61](m3.md) | 未実装 | 閲覧ページの明暗モードを切り替える操作がない。 |
| [`preview_snapshot`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/preview/tools.ts#L146) | [M3-59](m3.md) | 一部 | !askは許可された本文を最大6000文字まで読み取る。要素参照や画面画像は返さない。 |
| [`preview_act`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/preview/tools.ts#L169) | [M3-60](m3.md) | 未実装 | 閲覧専用で、要素を指定したクリックやフォーム入力ができない。 |
| [`preview_evaluate`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/preview/tools.ts#L191) | [M3-60](m3.md) | 未実装 | 任意のJavaScriptをページ内で実行して値を返す入口がない。 |
| [`preview_wait_for`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/preview/tools.ts#L202) | [M3-60](m3.md) | 未実装 | 内部の読込待ちに限られ、利用者が表示条件を指定して待てない。 |
| [`preview_recording_start`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/preview/tools.ts#L213) | [M3-61](m3.md) | 未実装 | 共有タブの操作録画を開始できない。 |
| [`preview_recording_stop`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/preview/tools.ts#L223) | [M3-61](m3.md) | 未実装 | タブ録画を停止して動画を保存する経路がない。 |
| [`t3_preview_list`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/previewControls/tools.ts#L26) | [M3-59](m3.md) | 未実装 | 閲覧プロファイルは選べるが、会話に属する開いたタブは列挙できない。 |
| [`t3_preview_close`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/previewControls/tools.ts#L42) | [M3-59](m3.md) | 未実装 | 閲覧処理の終了時に閉じるため、会話から個別のタブを閉じられない。 |
| [`t3_project_list`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/project/tools.ts#L55) | [M3-54](m3.md) | 未実装 | 登録済みプロジェクトをページ単位で一覧取得できない。 |
| [`t3_project_read`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/project/tools.ts#L70) | [M3-54](m3.md) | 未実装 | 作業先と保存スクリプトをプロジェクトIDから読み出せない。 |
| [`t3_project_create`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/project/tools.ts#L80) | [M3-54](m3.md) | 未実装 | 作業先は環境変数で指定する。フォルダをプロジェクトとして追加登録できない。 |
| [`t3_project_update`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/project/tools.ts#L92) | [M3-54](m3.md) | 未実装 | serve起動時に名簿や検査設定を選べるが、登録案件ごとの設定変更はできない。 |
| [`t3_project_delete`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/project/tools.ts#L101) | [M3-54](m3.md) | 未実装 | 登録プロジェクトを指定して削除する管理操作がない。 |
| [`t3_project_clone`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/project/tools.ts#L115) | [M3-38](m3.md) | 未実装 | ローカル作業先を前提とし、リモートからの複製は行わない。 |
| [`t3_thread_launch`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/project/tools.ts#L131) | [M3-24](m3.md) | 一部 | 新規DMで依頼を開始できるが、作業先やブランチを選んで別会話を起動できない。 |
| [`link_pull_request`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L313) | [M3-41](m3.md) | 未実装 | verify-prは照合のみで、PRを会話に保存してマージ時に整理しない。 |
| [`link_pull_requests`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L327) | [M3-42](m3.md) | 未実装 | 複数PRをまとめて会話に紐づける機能がない。 |
| [`unlink_pull_request`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L345) | [M3-41](m3.md) | 未実装 | PR本体を残して会話から関連だけを外す操作がない。 |
| [`unlink_pull_requests`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L359) | [M3-41](m3.md) | 未実装 | PR状態を条件に複数の関連を一括解除できない。 |
| [`list_thread_pull_requests`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L377) | [M3-42](m3.md) | 未実装 | 会話に関連するPRの状態と積み重ね順を表示できない。 |
| [`watch_pull_request`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L406) | [M3-41](m3.md) | 未実装 | verify-prは単発で、検査やレビューの変化で案件を再開しない。M3では子に非表示。 |
| [`unwatch_pull_request`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L421) | [M3-41](m3.md) | 未実装 | PRごとの監視登録がなく、指定して解除する入口もない。M3では子に非表示。 |
| [`write_pull_request_guides`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L466) | [M3-40](m3.md) | 未実装 | !reviewは提出差分を表示する。複数PRのレビューガイドは生成しない。 |
| [`read_pull_request_guide`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L483) | [M3-40](m3.md) | 未実装 | PRごとに保存したレビューガイドや生成状況を読み出せない。 |
| [`pull_request_read`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L636) | [M3-41](m3.md) | 一部 | verify-prで指定した公開GitHub PRの先端と検査URLを照合する。レビュー本文の読取や監視はできない。M3ではForge無効時に非表示。 |
| [`pull_request_list`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L659) | [M3-14](m3.md) | 未実装 | verify-prには既知のURLが必要で、リポジトリのPR候補を一覧取得できない。M3ではForge無効時に非表示。 |
| [`pull_request_create`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L680) | [M3-39](m3.md) | 未実装 | prepare-deliveryは未コミットで止まり、ブランチの送信とPR作成を行わない。M3ではForge無効時に非表示。 |
| [`pull_request_update`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L709) | [M3-40](m3.md) | 未実装 | PRの題名・本文・ラベル・下書き状態を変更できない。M3ではForge無効時に非表示。 |
| [`pull_request_respond`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L735) | [M3-40](m3.md) | 未実装 | 内部の採否記録はPRへの返信やレビュー会話の解決に反映されない。M3ではForge無効時に非表示。 |
| [`pull_request_review`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L768) | [M3-40](m3.md) | 未実装 | !adoptや!declineは内部判断で、外部PRに承認や変更要求を送信しない。M3ではForge無効時に非表示。 |
| [`pull_request_merge`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L789) | [M3-40](m3.md) | 未実装 | 採用版を別作業ツリーへ適用するだけで、PRのHEADを確認してマージする操作はない。M3ではForge無効時に非表示。 |
| [`ci_logs`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L844) | [M3-41](m3.md) | 未実装 | verify-prは成功した検査のリンクを返す。失敗ジョブのログ本文は取得しない。M3ではForge無効時に非表示。 |
| [`ci_rerun`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts#L866) | [M3-41](m3.md) | 未実装 | 検査結果は読み取り専用で、失敗したCIや指定ジョブを再実行できない。M3ではForge無効時に非表示。 |
| [`t3_theme_read`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/theme/tools.ts#L27) | [M3-55](m3.md) | 未実装 | themeは拡張の書き出し用で、現在の配色やCSSセレクタの一覧は返さない。 |
| [`t3_theme_set`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/theme/tools.ts#L55) | [M3-55](m3.md) | 一部 | Mattermost Webの配色を会社メニューで変更できる。M3のテーマや他のブラウザには反映しない。 |
| [`t3_thread_organize`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/thread/tools.ts#L33) | [M3-20](m3.md) | 未実装 | 会話の固定や未読化はクライアント側で、Botに保管や再表示予約の操作はない。 |
| [`t3_queue`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/thread/tools.ts#L84) | [M3-07](m3.md) | 未実装 | 処理中の別件は再送が必要で、送信待ちの一覧や順番を管理できない。 |
| [`t3_pending_request`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/thread/tools.ts#L129) | [M3-06](m3.md) | 未実装 | !approveは実行承認専用で、保留中の質問をIDで取得して回答できない。 |
| [`t3_thread_configure`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/thread/tools.ts#L155) | [M3-21](m3.md) | 未実装 | 会話単位で提供元・モデル・実行モードを照会または変更できない。 |
| [`t3_thread_transfer`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/thread/tools.ts#L167) | [M3-23](m3.md) | 未実装 | 工程間で提出物を渡すが、別会話への履歴の分岐や移送はできない。 |
| [`t3_thread_search`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/thread/tools.ts#L194) | [M3-21](m3.md) | 未実装 | 題名・ブランチ・本文から該当スレッドを検索できない。 |
| [`run_scheduled_task_now`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/thread/tools.ts#L222) | [M3-30](m3.md) | 未実装 | 保存した定期依頼を予定時刻より前に手動実行できない。 |
| [`t3_submit_output`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/thread/tools.ts#L244) | [M3-28](m3.md) | 一部 | チーム内で調査結果や修正案を定型で渡せるが、任意の出力仕様に従う結果送信はない。 |
| [`tool_search`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/toolSearch/tools.ts#L8) | [M3-31](m3.md) | 未実装 | 固定コマンドの案内はあるが、MCPツールを用途検索して追加できない。M3では遅延列挙時のみ表示。 |
| [`t3_workflow`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/workflow/tools.ts#L18) | [M3-29](m3.md) | 未実装 | 固定工程のチーム依頼に限られ、任意の永続ワークフローを登録・再開できない。M3ではスレッド内で非表示。 |
| [`t3_worktree_handoff`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/worktree/tools.ts#L28) | [M3-35](m3.md) | 一部 | prepare-deliveryで採用版を新規ブランチの別作業ツリーに移せるが、会話は移らない。 |
| [`t3_worktree_status`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/worktree/tools.ts#L44) | [M3-35](m3.md) | 未実装 | prepare-deliveryで作成先とブランチを表示するが、現在の会話の接続状態は照会できない。 |
| [`t3_worktree_list`](https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/worktree/tools.ts#L63) | [M3-35](m3.md) | 未実装 | 作成した作業先は個別に表示するが、全ブランチと作業ツリーの対応を列挙できない。 |
