# 開発ロードマップ

[README に戻る](../README.md) · [公開した版](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases) · [開発履歴](https://github.com/Sunwood-ai-labs/ghost-company-ai/commits/develop/)

ひとつの版で、利用者が最後まで試せる作業をひとつ増やします。Ghost Company の通常版を `v0.1.x` から配布し、本人が実際に使って判定する節目を `v0.2.0` と `v0.3.0` に残します。旧 NekoShift の同じ番号のバイナリとの互換性は別途検証します。

## Mattermost から作業を始める

検索欄とスマホ幅の入口を起点に、社員を選ぶ、案件や承認を探す、手順や予定を開く、設定を確認する、元の会話に戻る、という流れを[通しで検査します](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/8)。PC でしかできない設定は操作場所を明記します。

[作業と根拠の一覧](tasks.md) · [原典の画面一覧](ghost-pages.md) · [公開 Issue](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues) · [マイルストーン](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestones)

## 公開する単位

| 版 | できるようになること | その版で確認すること | 状態 |
| --- | --- | --- | --- |
| v0.1.0 | 専用 Bot の DM で依頼して承認し、手元で変更を確認する。純正 Ghost Bot の人格も別環境で管理する | 配布物からのデモ、重複・中断、モデル・Docker・Mattermost、管理用 CLI の分離 | [変更点](releases/v0.1.0.md) |
| v0.1.1 | 登録した部屋で CEO が全員または担当を呼ぶ。個別の承認は本人 DM に集める | 他人の指示・部屋での投票を無効化。調査、修正、検査、途中停止、再配送を確認 | [変更点](releases/v0.1.1.md) |
| v0.1.2 | PC とスマホ幅で担当、承認先、結果を読み取りやすくする | 実際のチャット画面で日本語の折り返し、見切れ、誤誘導、公開範囲を確認 | [変更点](releases/v0.1.2.md) |
| v0.1.3 | 担当ごとに専用の Bot を設定し、各自の名前で進捗を返す | 実ユーザー名で指名し、投稿者と承認権限を照合 | [変更点](releases/v0.1.3.md) |
| v0.1.4 | リン、シオリ、タクミ、ミオを名前で呼べるようにする | ひらがな・カタカナ、呼び名の設定、役割と権限を照合 | [変更点](releases/v0.1.4.md) |
| v0.1.5 | Ghost の背景を管理画面とブラウザのチャットで使う | 背景の表示範囲、読みやすさ、PC幅・スマホ幅の実画面を確認 | [変更点](releases/v0.1.5.md) |
| v0.1.6 | 依頼と承認の DM を対応付け、修正案を確認して採否を残す | 宛先の間違い、同席者への非公開、検査と作業先への反映の区別 | [変更点](releases/v0.1.6.md) |
| v0.1.7 | 検索ボックスの並びから依頼・案件・案内へ移る。ロゴを表示し、壁紙に合わせた配色を選ぶ | 下書き、担当選択、検索、狭幅の操作とコントラスト | [変更点](releases/v0.1.7.md) |
| v0.1.8 | 配色を切り替え、Markdown の文章と Mermaid・SysML の図を会話で読む | 透過イラスト、5つの配色、対応構文、図と原文の切り替え、実行承認との分離 | [変更点](releases/v0.1.8.md) |
| v0.1.9 | 社員ごとのスキルを探し、説明と出典を確認して依頼の下書きに使う | 担当・検索・既存の下書き保護・同席者の権限 | [変更点](releases/v0.1.9.md) |
| v0.1.10 | 本人のカレンダーと予定一覧から依頼の準備へ進む | 繰り返し・移動・取消・復元・別人との分離・各画面からの復帰 | [変更点](releases/v0.1.10.md) |
| v0.1.11 | 日英を切り替えて画面を操作し、READMEの実例から導入する | 言語の保持、日英READMEと各版の[画面付きリリースノート](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/30)を実画面と照合 | [変更点](releases/v0.1.11.md) |
| v0.2.0 | ひとりの担当へスマホだけで安全に依頼する | AT-01〜16 全件、固定20課題で17件以上成功。旧版データ移行と本人アカウントの運用を含む | 実測待ち |
| v0.3.0 | 調査から独立 QA までの3担当を実運用で受け入れる | 単独構成を再試験し、AT-01〜24 全件と同じスマホ試行の基準を満たす | 実測待ち |

`v0.1.x` にも先の節目で試験する機能の実装を含みます。機能が入った時点と、本人がスマホだけで遂行できた時点を区別します。テスト用アカウントやブラウザの幅を変えた結果は本人の試行数に加えません。

### 追跡する Issue

- [#1 追跡漏れの検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/1) と [#2 検索欄と配色](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/2) を v0.1.7 にまとめました。
- [#3 会話内の図と文章](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/3)、[#21 専用画像](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/21)、[#22 パステル](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/22) は v0.1.8 に含まれます。
- [#4 スキル](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/4)、[#25 組織図](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/25)、[#26 配布物とCI](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/26)、[#27 メール未設定の帯](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/27)、[#28 社長の Ghost アイコン](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/28) は v0.1.9 で確認しました。
- [#5 予定](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/5) と [#8 各画面への入口](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/8) に加え、[#29 配布ファイルの照合](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/29) を v0.1.10 で検査しました。
- [#23 日英切り替え](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/23) と [#24 READMEの実画面](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/24) を v0.1.11 で確認しました。UI を変更した版には [#30](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/30) の手順で、実際の画面、変更内容、原寸リンク、検証環境を記載します。
- [#6 単独構成](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/6) と [#7 3担当の構成](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/7) はそれぞれ本人の受入記録が必要です。

## 次に調べる機能

[Ghost Bot 65項目](ghost-bot-audit.md) と [M3 Code 74項目](m3-code-audit.md) は、変更前のコードを固定した比較です。[追加した機能と残る差](coverage.md) を版ごとに更新します。

| 候補 | 初めに試すこと | 採用の判断材料 |
| --- | --- | --- |
| 社員ごとの人格と記憶 | 本人が対象社員と用途を選んだときだけ、許可した文を参照する | 別案件や別の社員から読めず、本人が内容の確認と削除を行えること |
| 社員同士の会話 | 担当別の進捗投稿を土台に、同じ部屋での明示的な返信、二重起動と無限の呼び合いの防止を試す | 他者への返信を拾わず、誰が行った作業か追跡できること |
| M3 Code 型の委任 | 作業の前提、承認範囲、予算を子に渡す | 親の権限・予算を超えず、並列作業の成果と承認を混同しないこと |
| Git の連携 | 提出版ごとにレビュー、差分、検査結果を並べる | 取り込みや外部公開を本人が別途判断できること |
| 予定と学習 | 読み取りと提案から始め、過去の判断を本人が確認する | 自動実行を初期状態で無効にし、取り消しと監査を実証できること |

これらは採用を検討する項目です。公開予定日は設けていません。

## 公開前の確認

1. Issue に操作の入口と終了条件を記録し、`feature/*` で仕様とテストを作り、`develop` に統合します。機能の変更は公開ブランチで追えます。
2. `release/*` で版番号、README、変更点、試し方をそろえます。`python -m tools.check_docs --tag v0.1.0` の版を読み替え、リンクと配布物を確認します。
3. 検証した内容を `main` に統合し、そこでタグを作成します。GitHub Releases に通常版を公開し、配布物と本文を読み戻します。変更は `develop` にも戻します。
4. [受入記録](acceptance.md) は試験対象の版・コミット別に管理します。無断実行、重複実行、別アカウントへの開示などの問題を観測した場合は、公開を止めて原因と影響を確認します。
