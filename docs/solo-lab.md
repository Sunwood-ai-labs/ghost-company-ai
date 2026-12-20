# 単独担当の再現試験

Mattermost の本人 DM で依頼し、停止や再起動が起きても、同じ操作でファイルが二重に変わらないことを調べます。[#37](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/37) では、自動検査に使う対象を1つの Git コミットに固定します。[#6 の調査票](acceptance.md)は任意の利用者調査として分けています。

## 再現手順

[Disposable integration lab](../.github/workflows/verify.yml) を対象ブランチの `all` で実行します。Ubuntu の各ジョブが同じコミットを取得します。実行前にアカウントを作成したり、普段使っている Mattermost のトークンを渡したりする必要はありません。手元で実行する場合は、使い捨ての Ubuntu 環境でワークフローの Python、Chrome、Docker、Git と同じ準備をしてください。履歴は v0.1.0 タグを含めます。

| 確認する点 | 自動検査 | 根拠 |
| --- | --- | --- |
| AT-01〜03 受信元と再配送 | 公開投稿、グループ、別人、Webhook、編集を遮断。承認待ち、再接続、新しい台帳接続の各段階で元の受信データを再投入し、1ジョブ・1承認・1実行・1追記を確認 | [transport](../tools/lab_dm_only.py) |
| AT-04〜06 承認の競合と失効 | 投票の先着順を両方試し、対象やソースの変更も拒否。299秒、300秒、案件残り120秒の境界は試験時計で確認 | [承認の試験](../tests/test_approval_lifecycle.py) |
| AT-07〜09 停止後の状態 | [実コンテナ](runtime-recovery.md)と強制終了の試験を実施。変更21件は20件と残り1件に分け、0件と未確認も区別。別スレッドへの開示を検査 | [停止後の表示](../tests/test_change_visibility.py)・[中断位置](../tests/test_crash_recovery.py) |
| AT-10 完了通知の失敗 | チャット送信時に、最後の結果1件だけ認証を外して HTTP 401 を要求。再起動し、同じ依頼を再配送。元の DM の `!status` から完了、配送失敗、変更内容を確認し、追記が1回であることを照合 | [transport の lost_result](../tools/lab_dm_only.py) |
| AT-11 会話の継続 | 実モデルで作成したファイルと、同じスレッドでの追加質問の回答を照合。元の依頼が入力履歴にあることは別の固定応答試験で検査 | [inference](inference-lab.md)・[履歴](../tests/test_router.py) |
| AT-12〜14 閲覧と権限 | 専用アカウント2件で再起動、撤回、別人への変更を検査。別 UID 間の読み取り拒否を確認。分離できない場合は非公開資料を拒否し、通常の依頼は受け付ける | [アカウント](accounts-lab.md)・[OS 権限](broker-lab.md)・[通常依頼](../tests/test_unisolated_flow.py) |
| AT-15〜16 移行と復元 | 旧 CLI、競合、コピー中断時の復元、排他制御、同じ ID の再登録と古い承認の拒否を確認 | [旧版の検証方法](upgrade-lab.md)・[CLI 試験](../tools/lab_upgrade_cli.py) |

## 結果の読み方

`runtime` は pytest の JUnit 結果を[対応表](acceptance-map.md)のテスト名と照合します。1件でも欠落、失敗、重複、スキップがあれば合格にしません。`transport`、`inference` などのサーバー試験は独立したジョブです。同じコミットの全ジョブが成功したことを個別に確認してください。再配送では実際のイベントをクライアントに再投入し、REST で再照合します。サーバーの自然障害を待つ試験ではありません。

移行で読み込むのは [v0.1.0](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases/tag/v0.1.0) の実際の CLI ソースと、その版が一時環境で作成した台帳です。コピー中断は監査フックで起こし、`nekoshift` と `ghostco` の読み込み元を検査します。個人のログインは使いません。試作版 `4828d5b` の独自形式、常用アカウントのログイン継続、利用者によるスマートフォン操作は未評価です。

[固定20課題](self-checks.md)の提案は固定で、操作と実行結果を照合します。人が実際に行った回数やモデルの成功率には含めません。ログへの出力は検査種別、状態と件数に絞り、承認番号や個別の投稿内容は掲載しません。
