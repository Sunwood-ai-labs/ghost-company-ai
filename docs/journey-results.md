# 手順を固定した Mattermost の自動試験15件

[5人のAIが画面を見て次の操作を選んだ調査](live-personas.md)では、初回に迷った場所と修正後の結果を記録しています。

[タスク表](tasks.md) · [シナリオと端末条件](roadmap.md) · [修正と再試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/46)

[全15ケースの再試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50622579247/job/156203337960)で、5人分の操作が同じ版で通りました。Chrome と使い捨ての Mattermost 10.11 を使った自動操作です。依頼・資料・アカウントには合成データを使い、社長と開発責任者のケースでは固定した提案を Docker で実行しました。利用者の理解度や所要時間、実端末への通知は測っていません。

- [真奈・社長](personas/ceo.md) · [#41](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/41)
- [ハル・新入社員](personas/newcomer.md) · [#42](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/42)
- [遥・開発責任者](personas/lead.md) · [#43](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/43)
- [奏・運用担当](personas/ops.md) · [#44](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/44)
- [葵・キーボード利用者](personas/access.md) · [#45](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/45)

| ケース | 結果の根拠 | 実際に確認した内容 |
| --- | --- | --- |
| CE-01〜03 | [初回の社長の操作](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50619026613/job/156192217991) | 390×844。本人が開発と検査を別々に許可し、複数指名をやり直し、別スレッドへの誤送信と前の承認の再利用を拒否した。モデルの提案は固定、実行はDocker。 |
| NE-01〜03 | [タブレット幅での再試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50621386074/job/156199619459) | 英語表示で担当とスキルを探し、閉じた会話から進捗を開いて戻り、同席者用の表示を確認した。事例の投稿は試験用。 |
| OP-01〜03 | [予定と下書き](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50621386074/job/156199619459)・[共有撤回](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50619026613/job/156192217991) | 取消と復元、別室への入力と元の下書き保護を確認。案内の発見と、管理画面で撤回してから旧・新DMで拒否されることは別セッションで確認した。 |
| LD-01〜03 | [類似案件から採否まで](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50622579247/job/156203337960) | 直近案件を開き、取り違えずに以前の案件のDMに移動。差分の2ページ目で追加ファイルを確認し、誤参照や旧版を拒否した後に最新の採用版だけを別のGit作業先へ展開した。 |
| AX-01〜03 | [200%表示と強制カラー](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50622579247/job/156203337960) | 会社メニューからの復帰、日英と配色の切替・保持、図の拡大と原文への移動をキーボードで実行。構文エラーのある図にも移動できた。 |
| DRIVE | [共有ストレージのサーバー試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50621241350/job/156199169606) | 2人で同じ資料を更新。古い版からの書き込みを拒否し、プラグイン再起動後に2版と分割保存したデータを照合。退室者の一覧、旧版取得、追加を拒否した。画面操作は別項目で追跡する。 |

初回に歓迎パネルで止まった箇所は[操作直前の画面](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50619917740/job/156194980827)を検証用に記録し、案内を閉じる操作を追加しました。[その後の試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50620729462/job/156197555105)で確認した誤判定は、スレッドの親投稿の識別方法、Mermaidの矢印の構造、承認番号を含む要素のマスクを修正して再確認しました。画面の原本は暗号化し、操作に使った識別子を公開しません。

## 直した問題

| 操作と優先度 | 画面で起きたこと | 期待した操作と対応 | 担当と再現試験 |
| --- | --- | --- | --- |
| LD-01　高 | [初回の案件一覧](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50621386074/job/156199619459)では、新しいセッションで返信が折りたたまれると直近案件のボタンが出なかった。 | 本人が一覧を開いた時に現在の部屋の進捗を読み、案件番号と本人DMのリンクを照合して表示する。 | Web・[案件を選んで審査](../tools/journey_lead.py) |
| AX-03　高 | [修正前のキー操作](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50621386074/job/156199619459)では、描画に失敗すると図のボタンも消え、キーボードでエラーと原文へ戻れなかった。 | エラー時は説明と原文を囲む領域にフォーカスを移せるようにし、画面内に表示する。 | Web・[拡大時の移動](../tools/journey_access.py) |

## 操作の実測値

[修正後のログ](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50622579247/job/156203337960)に記録した秒数です。各行はケース番号の順で、社長のみ開始からの累積値です。テストの待ち時間やボタンを探す時間も含みます。

| 利用者と操作環境 | 01 | 02 | 03 | 誤操作・復帰の確認 |
| --- | ---: | ---: | ---: | --- |
| 真奈　390 × 844・タッチ | 9.4 | 17.3 | 30.2 | 複数指名のままでは案件が増えず、選び直しで受付。別スレッドへの投票と過去の許可を拒否し、正しい返信先で続行。 |
| ハル　820 × 1180・英語・タッチ | 0.98 | 1.93 | 0.56 | 同席者がQAの担当と返信を見つけ、依頼に戻れた。本人だけの操作は非表示。 |
| 遥　1440 × 900・マウスとキー | 4.73 | 5.20 | 8.20 | 3か所の番号が一致。別案件と旧版を指定した2回は採用を拒否した。 |
| 奏　1366 × 768・英語 | 3.246 | 1.166 | 0.121 | 予定を復元し、部屋を3回移っても下書きを維持。03は案内まで。別セッションで共有撤回後に旧DMは0.549秒、新規DMは1.007秒で拒否し、追加取得・推論はともに0回。 |
| 葵　1280 × 800・200%・強制カラー | 1.67 | 6.23 | 1.22 | 変更を戻してフォーカスも復帰。要素を順に探す試験でキー入力は62、173、67回。最短経路や人の操作回数は未測定。 |
