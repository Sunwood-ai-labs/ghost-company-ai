# 開発タスクと受入条件

[現在の Issue](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues) · [マイルストーン](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestones) · [リリース計画](roadmap.md) · [README](../README.md)

次の作業と検証結果は各 Issue で更新します。下表はこの版での判定です。担当は作業分野を示します。「確認済み」はその行の条件を満たした範囲に限ります。原典の全機能やスマホ実機での合格を意味しません。

## タスクの進捗

確認済み **96 / 102**　`█████████▍ 94.1%`

登録103件のうち対象外1件を除き、81件のIssueに紐づく作業を集計しました。同じIssueに複数の作業がある場合は行ごとに数えます。

一部 1 ・ 進行中 2 ・ 保留 3

以下はこの版の作業表で受入条件を確認した行数です。GitHubのマイルストーン集計や自動試験の成功数は加算しません。

| 目標 | 確認済み / 対象 | 進捗 |
| --- | ---: | --- |
| v0.1.7 | 3 / 3 | `██████████ 100%` |
| v0.1.8 | 3 / 3 | `██████████ 100%` |
| v0.1.9 | 5 / 5 | `██████████ 100%` |
| v0.1.10 | 3 / 3 | `██████████ 100%` |
| v0.1.11 | 3 / 3 | `██████████ 100%` |
| v0.1.12 | 3 / 3 | `██████████ 100%` |
| v0.1.13 | 10 / 10 | `██████████ 100%` |
| v0.2.0 | 4 / 4 | `██████████ 100%` |
| v0.3.0 | 2 / 2 | `██████████ 100%` |
| v0.3.1 | 1 / 1 | `██████████ 100%` |
| v0.3.2 | 16 / 16 | `██████████ 100%` |
| v0.4.0 | 8 / 8 | `██████████ 100%` |
| v0.4.1 | 2 / 2 | `██████████ 100%` |
| v0.4.2 | 6 / 6 | `██████████ 100%` |
| v0.4.3 | 5 / 5 | `██████████ 100%` |
| v0.5.0 | 6 / 6 | `██████████ 100%` |
| v0.5.1 | 2 / 2 | `██████████ 100%` |
| v0.6.0 | 2 / 2 | `██████████ 100%` |
| v0.7.0 | 1 / 1 | `██████████ 100%` |
| v0.8.0 | 7 / 7 | `██████████ 100%` |
| v0.8.1 | 1 / 1 | `██████████ 100%` |
| v0.8.2 | 1 / 1 | `██████████ 100%` |
| v0.8.3 | 2 / 2 | `██████████ 100%` |
| 未定 | 0 / 6 | `·········· 0%` |

## 受入条件と根拠

| Issue | 作業 | 担当 | 目標 | 状態 | 確認すること | 根拠 |
| --- | --- | --- | --- | --- | --- | --- |
| [#1](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/1) | TRACE | 運用 | v0.1.7 | 確認済み | 機能・画面・受入課題から Issue をたどれる。欠番や切れた参照を CI が拒否する | [資料](../tools/check_plan.py) |
| [#20](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/20) | HANDOFF | 実行基盤 | v0.1.7 | 確認済み | 報告だけの推論にプログラムや出力を再送しない。要約の拒否と QA 承認を確認する | [資料](../tests/test_workflow.py) |
| [#2](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/2) | PALETTE | Web | v0.1.7 | 確認済み | 検索と下書きを保ちつつ担当・案件・配色を選べる | [資料](../docs/chat-design.md) |
| [#3](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/3) | DIAGRAM | Web | v0.1.8 | 確認済み | 会話で表と図を読み原文に戻せる。承認本文は変えない | [資料](../docs/diagrams.md) |
| [#21](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/21) | BRAND | Web | v0.1.8 | 確認済み | 専用のシステムアイコンと透過イラストが表示され通知が残る | [資料](../docs/chat-design.md) |
| [#22](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/22) | PASTEL | Web | v0.1.8 | 確認済み | 初回はパステルを表示し5つの配色を選べる。前の選択を守る | [資料](../docs/chat-design.md) |
| [#4](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/4) | LIBRARY | Web | v0.1.9 | 確認済み | 担当別に手順と出典を確認し空の下書きにだけ反映する | [資料](../docs/skills.md) |
| [#25](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/25) | ROLES | Web | v0.1.9 | 確認済み | 意思決定と担当の境界を組織図に示しプロフィールの取り違えを検出する | [資料](../tests/test_lab_profiles.py) |
| [#28](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/28) | CEO | Web | v0.1.9 | 確認済み | 組織図と本人役のチャットで同じ王冠のGhostを表示し本人だけの承認を維持する | [資料](../tests/test_avatars.py) |
| [#27](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/27) | NOTICE | Web | v0.1.9 | 確認済み | 送信を無効のままメール未設定の帯だけを消し日英両方の撮影を検査する | [資料](../tests/test_lab_workspace.py) |
| [#26](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/26) | CHECKS | 運用 | v0.1.9 | 確認済み | pushと公開時に別々に試験し配布物の再導入を確認する | [資料](../.github/workflows/checks.yml) |
| [#23](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/23) | LOCALE | Web | v0.1.11 | 確認済み | 英語と日本語を切り替えられる。投稿と承認対象は書き換えない | [資料](../docs/roadmap.md) |
| [#30](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/30) | RELEASEUI | 文書 | v0.1.11 | 確認済み | 画面変更のある版に対応する実画面・説明・原寸リンクを掲載し公開先でも照合する | [資料](../tools/check_release_screens.py) |
| [#24](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/24) | GALLERY | 文書 | v0.1.11 | 確認済み | 英語のREADMEと日本語版に公開用の実画面を掲載し相互に移動できる | [資料](../docs/roadmap.md) |
| [#5](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/5) | CAL | Web | v0.1.10 | 確認済み | 日付と一覧から本人の予定を作成・編集・移動・取消・復元できる | [資料](../docs/plans.md) |
| [#29](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/29) | WHEEL | 運用 | v0.1.10 | 確認済み | 配布物と追跡ファイルをバイト単位で比較し破損と混入を検出する | [資料](../tools/check_wheel.py) |
| [#31](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/31) | TOUCH | 検証担当 | v0.1.12 | 確認済み | 使い捨て環境で依頼と2回の承認を画面から送りDMで差分とQA結果を確認する | [資料](../docs/guides/v0.1.12.md) |
| [#32](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/32) | SCENARIOS | 検証担当 | v0.1.12 | 確認済み | 固定20課題で結果・宛先と実行回数を照合する。利用者調査には加算しない | [資料](../docs/self-checks.md) |
| [#33](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/33) | RUNNERS | 運用 | v0.1.12 | 確認済み | Node 24対応のActionsで検査しサインイン不要の課題別結果を幅320・390・1280pxで確認する | [資料](../docs/controlled-results.md) |
| [#37](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/37) | SOLOLAB | 実行基盤 | v0.2.0 | 確認済み | 同一版で単独構成の承認・再配送・停止・移行とアカウント分離を検査する | [資料](../docs/solo-lab.md) |
| [#38](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/38) | CREWLAB | 実行基盤 | v0.3.0 | 確認済み | 単独構成を再検査し誤配送・担当間の情報混入・予算超過・未承認実行を拒否する | [資料](../docs/acceptance-map.md) |
| [#6](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/6) | SOLO | 任意調査 | 未定 | 保留 | 原資料の単独担当の評価条件はAT-01〜16 全件と本人試行20件中17件以上の成功 | [資料](../docs/acceptance.md) |
| [#6](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/6) | CORE | 実行基盤 | v0.2.0 | 確認済み | 停止・再起動・承認競合を実運用条件で再現し二重実行を防ぐ | [資料](../docs/runtime-recovery.md) |
| [#6](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/6) | DM | 通信 | v0.2.0 | 確認済み | 本人アカウントの元スレッドで依頼と承認を完結できる | [資料](../docs/verification.md) |
| [#6](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/6) | BROWSER | 閲覧担当 | v0.2.0 | 確認済み | 実アカウントで資料選択と撤回を試験し別アカウントへの開示を防ぐ | [資料](../docs/accounts-lab.md) |
| [#7](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/7) | CREW | 任意調査 | 未定 | 保留 | 原資料の3人構成の評価条件はAT-01〜24 全件と本人試行20件中17件以上の成功 | [資料](../docs/acceptance.md) |
| [#7](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/7) | REVIEW | 検査担当 | v0.3.0 | 確認済み | 版と検査結果と採否が一致し無断で取り込まれない | [資料](../docs/delivery.md) |
| [#8](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/8) | PORTAL | Web | v0.1.10 | 確認済み | 検索欄と狭幅の入口から各画面に進み元の会話と下書きに戻れる | [資料](../tools/lab_office_screen.py) |
| [#9](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/9) | ROOM | 通信 | v0.1.13 | 確認済み | 呼びかけと返信先を区別し社員同士の無限起動を防ぐ | [資料](../docs/targeted-replies.md) |
| [#10](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/10) | SKILL | スキル担当 | v0.1.13 | 確認済み | 提案元・許可・差分・履歴と復元を本人が区別できる | [資料](../docs/skillbook.md) |
| [#11](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/11) | TREE | 実行基盤 | v0.1.13 | 確認済み | 予定と自律実行を区別し停止・権限・履歴の条件を確認する | [資料](../docs/rules.md) |
| [#12](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/12) | MEMORY | 人格担当 | v0.1.13 | 確認済み | 参照対象を明示し社員間・案件間で記憶が混ざらず削除できる | [資料](../docs/people.md) |
| [#13](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/13) | IDENTITY | 人格担当 | v0.1.13 | 確認済み | 人格と社員アカウントの対応を確認して解除できる | [資料](../docs/people.md) |
| [#14](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/14) | BRIDGE | 連携担当 | v0.1.13 | 確認済み | 接続先と権限を確認し撤回できる | [資料](../docs/integrations.md) |
| [#15](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/15) | TEAM | 実行基盤 | v0.1.13 | 確認済み | 委任先が親の予算と許可を超えず独立して作業できる | [資料](../docs/delegation.md) |
| [#16](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/16) | DEV | 開発担当 | v0.1.13 | 確認済み | 提出版と Git・CI の検証を対応付け本人が反映を決める | [資料](../docs/delivery.md) |
| [#17](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/17) | COST | 実行基盤 | v0.1.13 | 確認済み | 案件別の実測値と推定額を区別し不明な額を明記する | [資料](../docs/usage.md) |
| [#18](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/18) | MIGRATE | 移行担当 | v0.1.13 | 確認済み | 旧版の形式を特定できた範囲で移行と復元を検証し古い許可を復活させない | [資料](../docs/upgrade-lab.md) |
| [#19](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/19) | CLIENT | Web | 未定 | 一部 | 未対応画面を分類しスマホ実機の操作と通知を確認する | [資料](../docs/clients.md) |
| [#19](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/19) | SCOPE | 設計 | 対象外 | 対象外 | 権限の迂回や任意端末の操作など採用しない機能を明記する | [資料](../docs/clients.md) |
| [#40](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/40) | MODELS | 実行基盤 | v0.4.1 | 確認済み | Mattermostから社員ごとにGLMとOpenCodeの接続先を切り替えて応答元と料金区分を照合する | [資料](../docs/harnesses.md) |
| [#49](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/49) | PARITY | 検証担当 | v0.3.1 | 確認済み | 公開版の各機能と操作を列挙しMattermostから使える範囲と制約を原典と照合する | [資料](../docs/comparison.md) |
| [#41](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/41) | CE01 | 社長 | v0.3.2 | 確認済み | CE-01　通勤中に開発を指名し本人DMで開発と検査を1回ずつ許可する | [資料](../docs/journey-results.md) |
| [#41](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/41) | CE02 | 社長 | v0.3.2 | 確認済み | CE-02　2人宛ての曖昧な依頼を調査だけに絞り余計な作業を防ぐ | [資料](../docs/journey-results.md) |
| [#41](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/41) | CE03 | 社長 | v0.3.2 | 確認済み | CE-03　別案件への誤承認から正しい会話に戻り二重実行を防ぐ | [資料](../docs/journey-results.md) |
| [#42](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/42) | NE01 | 新入社員 | v0.3.2 | 確認済み | NE-01　品質担当を探し現在のGit基準版で検査できる範囲を説明する | [資料](../docs/journey-results.md) |
| [#42](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/42) | NE02 | 新入社員 | v0.3.2 | 確認済み | NE-02　閉じたスレッドから最新の進捗を見つけ元の案件へ戻る | [資料](../docs/journey-results.md) |
| [#42](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/42) | NE03 | 新入社員 | v0.3.2 | 確認済み | NE-03　同席者が読める内容と依頼主だけが許可できる操作を見分ける | [資料](../docs/journey-results.md) |
| [#43](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/43) | LD01 | 開発責任者 | v0.3.2 | 確認済み | LD-01　似た2案件から先に頼んだ修正を特定し正しいDMを開く | [資料](../docs/journey-results.md) |
| [#43](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/43) | LD02 | 開発責任者 | v0.3.2 | 確認済み | LD-02　再提出版の差分の2ページ目まで読み検査外の変更を見つける | [資料](../docs/journey-results.md) |
| [#43](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/43) | LD03 | 開発責任者 | v0.3.2 | 確認済み | LD-03　他案件と旧版を拒否し採用した版だけを別の作業先に展開する | [資料](../docs/journey-results.md) |
| [#44](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/44) | OP01 | 運用担当 | v0.3.2 | 確認済み | OP-01　日付をまたぐ予定を取り消して重複なく復元する | [資料](../docs/journey-results.md) |
| [#44](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/44) | OP02 | 運用担当 | v0.3.2 | 確認済み | OP-02　元の部屋の下書きを保ち別室で予定から送信前の依頼を用意する | [資料](../docs/journey-results.md) |
| [#44](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/44) | OP03 | 運用担当 | v0.3.2 | 確認済み | OP-03　共有手順を探し同じPCで撤回後に旧会話と新規会話の読み取りを拒否する | [資料](../docs/journey-results.md) |
| [#45](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/45) | AX01 | キーボード利用者 | v0.3.2 | 確認済み | AX-01　キーボードで会社メニューを閉じ元の位置にフォーカスを戻す | [資料](../docs/journey-results.md) |
| [#45](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/45) | AX02 | キーボード利用者 | v0.3.2 | 確認済み | AX-02　拡大状態で言語と配色を切り替えて元に戻す | [資料](../docs/journey-results.md) |
| [#45](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/45) | AX03 | キーボード利用者 | v0.3.2 | 確認済み | AX-03　図と原文をキーだけで往復し描画できない図の原文も読む | [資料](../docs/journey-results.md) |
| [#46](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/46) | UXFIX | Web | v0.3.2 | 確認済み | 使いづらい箇所を修正し同じ条件で15件を再試験して画面と結果を公開する | [資料](../docs/journey-results.md) |
| [#50](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/50) | DRIVE | ストレージ | v0.4.0 | 確認済み | 同じ部屋の別人が資料を改訂する。再起動後の旧版と退室後の拒否を確認する | [資料](../docs/drive-results.md) |
| [#50](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/50) | DRIVEUI | Web | v0.4.0 | 確認済み | PCとスマホ幅のMattermostから案件別に探し、開き、保存し、版をたどる | [資料](../docs/drive-results.md) |
| [#51](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/51) | PROPOSAL | 実行基盤 | v0.4.0 | 確認済み | 本人用の提出版から実行前の原文を開き、確認時と同じ版だけを実行する | [資料](../docs/drive-results.md) |
| [#51](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/51) | REPORTS | 開発担当 | v0.4.0 | 確認済み | 長い報告、差分、検査記録を会話に貼らず、案件ごとの履歴から確認する | [資料](../docs/drive-results.md) |
| [#52](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/52) | TALK | 会話 | v0.4.0 | 確認済み | 実モデルが同じスレッドの文脈で追加質問に答え、別の会話に持ち込まない | [資料](../docs/drive-results.md) |
| [#52](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/52) | MEETING | 会話 | v0.4.0 | 確認済み | 社員が共有範囲だけを使って自分の名前で会議に参加する。本人DMとは分離する | [資料](../docs/drive-results.md) |
| [#58](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/58) | COMMAND | Web | v0.4.0 | 確認済み | 投稿のコマンド名だけを強調し、本文のコピーと実際の投票が変わらないことをPCとスマホ幅で確認する | [資料](../docs/drive-results.md) |
| [#60](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/60) | SIDEBAR | Web | v0.4.0 | 確認済み | 部屋の用途と非公開の鍵を見分ける。未読・移動・配色と標準表示への復帰を確認する | [資料](../docs/drive-results.md) |
| [#63](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/63) | COMMANDARGS | Web | v0.4.1 | 確認済み | 投稿の引数とBotが案内する操作全体を強調する。PCとスマホ幅で原文の選択と承認の動作を保つ | [資料](../docs/office.md) |
| [#65](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/65) | REPLIES | Web | v0.4.2 | 確認済み | 5人の視点で社員の返信を見直し、日英の案内・相談の区別・案件と版・拡大時の読みやすさを確認する | [資料](../docs/reply-review.md) |
| [#67](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/67) | LIVECE | 真奈 | v0.4.2 | 確認済み | スマホ幅で依頼先を選び、設定の保存と実際の応答をどう判断したか記録する | [資料](../docs/live-personas.md) |
| [#67](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/67) | LIVENE | ハル | v0.4.2 | 確認済み | 英語のタブレット幅で担当と進捗を探し、提案と実施を見分けられたか記録する | [資料](../docs/live-personas.md) |
| [#67](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/67) | LIVELD | 遥 | v0.4.2 | 確認済み | 似た案件を区別し、判断に使った提出版と検査記録を照合する | [資料](../docs/live-personas.md) |
| [#67](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/67) | LIVEOP | 奏 | v0.4.2 | 確認済み | 予定の変更と復旧を試し、操作後の予定と未送信の文章を照合する | [資料](../docs/live-personas.md) |
| [#67](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/67) | LIVEAX | 葵 | v0.4.2 | 確認済み | 拡大表示でキーボードだけを使い、図の原文と会話を行き来できたか記録する | [資料](../docs/live-personas.md) |
| [#68](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/68) | FIXCE | 真奈 | v0.4.3 | 確認済み | チームが有効でもリン本人の接続で質問に答え、他の担当や実行に渡らないことを確かめる | [資料](../docs/live-personas.md) |
| [#69](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/69) | FIXAX | 葵 | v0.4.3 | 確認済み | 強制カラーと200%拡大で図と原文をキーだけで読み比べて会話に戻る | [資料](../docs/live-personas.md) |
| [#70](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/70) | FIXOP | 奏 | v0.4.3 | 確認済み | 夜間の予定を編集し、保存と取消と復元を見分けて下書きを守る | [資料](../docs/live-personas.md) |
| [#71](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/71) | FIXNE | ハル | v0.4.3 | 確認済み | 相談から共有資料の指定版に直接移動し、権限を保って同じ会話に戻る | [資料](../docs/live-personas.md) |
| [#72](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/72) | FIXLD | 遥 | v0.4.3 | 確認済み | 本人DMで似た依頼を見分けて、検査と残りの差分を照合できる | [資料](../docs/live-personas.md) |
| [#76](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/76) | DEPT | 運用 | v0.5.0 | 確認済み | 同一チームで所属する複数の部署へ切り替えられる。登録解除で資料や予定を消さず所属解除後は他部署の資料を開けない | [資料](../server/departments.go) |
| [#75](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/75) | HANDOFF75 | 業務検証 | v0.5.0 | 確認済み | 同じ仮想会社の5人が所属部署と共同案件の資料を照合して画面から行動を選び判断まで引き継ぐ | [資料](../docs/department-trial.md) |
| [#77](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/77) | READINESS77 | 業務検証 | v0.5.0 | 確認済み | 本人の相談で開場予定より遅い前提作業の時刻を照合し未検査品を数えず案内を保留する | [資料](../tools/lab_readiness.py) |
| [#79](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/79) | GROUPS79 | 運用 | v0.5.0 | 確認済み | 全社・所属部署・共同案件を折りたためる見出しで区切り非公開の鍵と個人の並び順を保つ | [資料](../tools/lab_channel_groups_ui.py) |
| [#80](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/80) | DESK80 | 運用 | v0.5.0 | 確認済み | 常設の工房を本人限定の入口から開きサービス再起動後も同じ共同案件の資料と会話を確認する | [資料](../docs/resident.ja.md) |
| [#81](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/81) | CHROME81 | 調査 | v0.5.0 | 確認済み | 本人のDMから登録したリンクを社員専用のWindows版Chromeで開き実際の見出しと回答を照合する | [資料](../src/ghostco/browser/visits.py) |
| [#83](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/83) | CONSULT83 | 社員 | v0.5.1 | 確認済み | 本人の並列相談で調査は不足情報・開発は実現方法と影響・検査は合格条件を問われる。同じ意見でも回答と参照を残し再試行や実行をしない | [資料](../tests/test_delegation.py) |
| [#84](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/84) | FOLLOW84 | 社員 | v0.5.1 | 確認済み | 同じ会議の最後の返信が表示されてすぐ届いた質問を送信確認後に一度だけ担当へ渡す。所属解除・受付停止・失敗・期限超過では再送しない | [資料](../tests/test_meeting_router.py) |
| [#85](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/85) | FORGE85 | 開発 | v0.6.0 | 確認済み | 本人DMの案件ごとにGitHubまたはGiteaのIssueとPRを紐づけて元の版・現在の版と検査結果を確認する。再起動・別スレッド・意図しない上書きを検証する | [資料](../docs/repositories.ja.md) |
| [#86](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/86) | FONT86 | 画面 | v0.6.0 | 確認済み | リンの返信・会社メニュー・共有資料の日本語とコマンド例の書体を揃え日英表示で実際の描画と選択を検証する | [資料](../tests/test_typography.py) |
| [#87](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/87) | COVER87 | 画面 | v0.7.0 | 確認済み | チャンネルごとに見分けやすい8種類の絵または手元の画像を選択し保存と標準への復帰を行う。別の参加者・再読込・スマホ幅・同時編集で取り違えがないことを確認する | [資料](../tools/lab_channel_covers.py) |
| [#88](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/88) | BOT88 | 開発 | v0.8.0 | 確認済み | 純正の実行環境を専用の保存先に導入し、個体の作成・選択・移送と復旧を確かめる。CLIとSDKが同じ個体を参照することを確認する | [資料](../docs/comparison/ghost-v080.md) |
| [#89](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/89) | BOT89 | 開発 | v0.8.0 | 確認済み | 本人DMを個体と会話に結び、再起動後の続き、別の会話との分離、割り込みと停止を検査する | [資料](../docs/ghost-runtime.md) |
| [#90](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/90) | BOT90 | 開発 | v0.8.0 | 確認済み | 記憶を保存して忘却し、繰り返し予定を変更・取消・復元する。実行時刻に達した予定と履歴を照合する | [資料](../docs/ghost-runtime.md) |
| [#91](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/91) | BOT91 | 開発 | v0.8.0 | 確認済み | 行動木の分岐を再生し、修正案から作ったスキルを審査・試験して再利用する。問題のある変更を取り消せることも確かめる | [資料](../docs/ghost-runtime.md) |
| [#92](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/92) | BOT92 | 開発 | v0.8.0 | 確認済み | 複数の個体で会話、反応、未読、資料の版とボードの競合を確かめる。Mattermostの非公開資料を勝手に渡さない | [資料](../docs/ghost-runtime.md) |
| [#93](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/93) | BOT93 | 開発 | v0.8.0 | 確認済み | モデルの選択、試験用ACPクライアントとの通信、予算、承認範囲、管理画面を検査する。状態照会でインストールや起動を行わない | [資料](../docs/ghost-runtime.md) |
| [#94](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/94) | BOT94 | 開発 | v0.8.0 | 確認済み | 隔離した会社で依頼を受け、複数担当の報告を元の数値と照合する。指摘の反映と手順の再利用まで記録する | [資料](../docs/ghost-runtime.md) |
| [#95](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/95) | BOT95 | 開発 | 未定 | 保留 | 実アカウントでの外部送達試験を今回の評価から除外。認証・送達・取消・解除後の拒否は未確認 | [資料](../docs/roadmap.md) |
| [#96](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/96) | BOT96 | 運用 | 未定 | 進行中 | 継続運転の期間と停止条件を決め、予定の重複や担当別の引き継ぎと訂正件数を同等の条件で測定する | [資料](../docs/verification.md) |
| [#97](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/97) | BOT97 | 開発 | 未定 | 進行中 | デスクトップアプリの入力優先と通知・待受・再起動後の復旧を実機で検証する | [資料](../docs/verification.md) |
| [#98](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/98) | BOT98 | 開発 | v0.8.1 | 確認済み | Windowsの深い保存先で同じ会話の履歴とメモを再読し、停止後に別の会話で回答を受け取る | [資料](../docs/verification.md) |
| [#99](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/99) | BOT99 | 開発 | v0.8.2 | 確認済み | 容量点検表を元の測定値と照合し、報告件数の相違と資料の差し替えを区別する | [資料](../docs/verification.md) |
| [#100](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/100) | BOT100 | 開発 | v0.8.3 | 確認済み | 引き継ぎ前に担当ごとの共有資料の未取得・差し替え・取得失敗を検出し、再取得後に本文を照合する | [資料](../docs/verification.md) |
| [#101](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/101) | BOT101 | 開発 | v0.8.3 | 確認済み | 会議の原資料を維持し、検査役が担当外の設営や参加人数を混ぜず受信側の確認方法を提案する | [資料](../docs/verification.md) |

## 比較元からたどる

Ghost Company v0.1.6 を基準にした静的な比較です。以降の変化は[版ごとの差](coverage.md)を参照してください。

- [Ghost Bot 65項目](tracking/ghost-plan.csv) と [M3 Code 74項目](tracking/m3-plan.csv) の行番号は[Ghost Bot の原典](ghost-bot-audit.md)・[M3 Code の原典](m3-code-audit.md)に対応します。
- [画面24件](tracking/screens.csv) は[原典の画面と遷移](ghost-pages.md)をもとに機能とは別に整理しました。操作の入口と移動先をひとつずつ確認します。
- [元キットの10課題](tracking/kit-plan.csv) に対する[受入試験24件](templates/acceptance.csv)には元の課題 ID があります。AT-18 は本人 DM だけを受け付ける既定構成で確認し、許可した部屋の拡張は別に試験します。
- [スマホ試行20件](templates/pilot.csv)には課題 ID がないため[対応表](tracking/pilot-links.csv)を作成しました。実行と修正は GC-04、通知の照会は GC-05 を主な検証先にした開発側の分類です。SOLO と CREW は任意調査です。[自動検査](self-checks.md)の結果を[本人による試行](acceptance.md)には含めません。

## 作業ごとの確認範囲

| 作業 | 比較項目・画面・試験の ID |
| --- | --- |
| LIBRARY | UI-07 |
| CAL | GB-53, GB-55, UI-02, UI-03 |
| SCENARIOS | P-01, P-02, P-03, P-04, P-05, P-06, P-07, P-08, P-09, P-10, P-11, P-12, P-13, P-14, P-15, P-16, P-17, P-18, P-19, P-20 |
| SOLOLAB | AT-01, AT-02, AT-03, AT-04, AT-05, AT-06, AT-07, AT-08, AT-09, AT-10, AT-11, AT-12, AT-13, AT-14, AT-15, AT-16 |
| CREWLAB | AT-01, AT-02, AT-03, AT-04, AT-05, AT-06, AT-07, AT-08, AT-09, AT-10, AT-11, AT-12, AT-13, AT-14, AT-15, AT-16, AT-17, AT-18, AT-19, AT-20, AT-21, AT-22, AT-23, AT-24 |
| SOLO | AT-01, AT-02, AT-03, AT-04, AT-05, AT-06, AT-07, AT-08, AT-09, AT-10, AT-11, AT-12, AT-13, AT-14, AT-15, AT-16, P-01, P-02, P-03, P-04, P-05, P-06, P-07, P-08, P-09, P-10, P-11, P-12, P-13, P-14, P-15, P-16, P-17, P-18, P-19, P-20 |
| CORE | GB-19, GB-23, GB-24, GB-25, GB-26, GB-28, GB-30, GB-31, GB-36, GB-37, GB-47, M3-07, M3-18, M3-20, M3-24, M3-43, M3-44, M3-45, M3-54, M3-58, GC-01, GC-02, UI-23 |
| DM | GB-05, GB-06, GB-07, GB-20, GB-21, GB-22, GB-35, M3-01, M3-02, M3-05, M3-06, M3-08, M3-12, M3-17, M3-21, M3-46, GC-03, GC-04, UI-01 |
| BROWSER | GB-09, GB-33, M3-59, M3-60, M3-61, M3-62, GC-05, UI-20 |
| CREW | AT-01, AT-02, AT-03, AT-04, AT-05, AT-06, AT-07, AT-08, AT-09, AT-10, AT-11, AT-12, AT-13, AT-14, AT-15, AT-16, AT-17, AT-18, AT-19, AT-20, AT-21, AT-22, AT-23, AT-24, P-01, P-02, P-03, P-04, P-05, P-06, P-07, P-08, P-09, P-10, P-11, P-12, P-13, P-14, P-15, P-16, P-17, P-18, P-19, P-20 |
| REVIEW | M3-37, GC-08, UI-17 |
| PORTAL | UI-15, UI-16, UI-21 |
| ROOM | GB-01, GB-02, GB-03, GB-04, GB-27, GB-38, M3-13, M3-27, M3-32, M3-71, UI-04 |
| SKILL | GB-48, GB-49, GB-50, M3-09, M3-11 |
| TREE | GB-39, GB-40, GB-41, GB-42, GB-43, GB-45, GB-54, M3-10, M3-29, M3-30, UI-08, UI-10 |
| MEMORY | GB-29, GB-44, GB-51, GB-52, UI-09 |
| IDENTITY | GB-14, GB-15, GB-16, GB-17, GB-18, GB-61, UI-14, UI-24 |
| BRIDGE | GB-08, GB-12, GB-13, GB-60, M3-31, M3-48, M3-49, M3-68, UI-11, UI-12 |
| TEAM | GB-32, M3-22, M3-25, M3-26, M3-28, M3-47, M3-50, M3-51, GC-07, GC-09, UI-22 |
| DEV | M3-14, M3-33, M3-34, M3-35, M3-36, M3-38, M3-39, M3-40, M3-41, M3-42, M3-66, UI-18 |
| COST | GB-56, GB-57, GB-58, M3-52, M3-53, GC-10 |
| MIGRATE | GB-10, GB-11, GB-46, GB-59, GB-62, GB-63, GB-64, M3-23, M3-73, GC-06 |
| CLIENT | GB-65, M3-15, M3-55, M3-57, M3-63, M3-64, M3-67, M3-72, UI-05, UI-06, UI-13 |
| SCOPE | GB-34, M3-03, M3-04, M3-16, M3-19, M3-56, M3-65, M3-69, M3-70, M3-74, UI-19 |

## 更新手順

1. [Issue を作成](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/new/choose)し、Mattermost の入口、対象者、操作後の状態、検証条件を書きます。
2. [作業一覧](tracking/tasks.csv)に担当分野と Issue を登録します。比較項目の割り当てや根拠が変わるときは該当 CSV も更新します。
3. `python -m tools.plan_table` でこのページを再生成し、`python -m tools.check_plan` と `python -m tools.plan_table --check` で照合します。
4. 実際に試した環境、公開版、残った差を Issue に残します。確認条件を満たしたものだけを閉じます。
5. `python -m tools.check_milestones` で GitHub の公開マイルストーンと所属する Issue・PR の件数を照合します。読み取り専用です。差があれば終了コード1、取得・形式エラーは2を返します。
