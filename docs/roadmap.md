# 開発ロードマップ

[README に戻る](../README.md) · [公開した版](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases) · [開発履歴](https://github.com/Sunwood-ai-labs/ghost-company-ai/commits/develop/)

小さな変更ごとに通常版を公開します。公開前に使い捨ての Mattermost と Chrome を起動し、依頼から承認、結果の表示まで開発側で検証します。端末の提供も、利用者によるテストも不要です。

## Mattermost から作業を始める

検索欄とスマホ幅の入口を起点に、社員を選ぶ、案件や承認を探す、手順や予定を開く、設定を確認する、元の会話に戻る、という流れを[通しで検査します](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/8)。PC でしかできない設定は操作場所を明記します。

[タスクの進捗と受入条件](tasks.md) · [原典の画面一覧](ghost-pages.md) · [公開 Issue](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues) · [マイルストーン](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestones)

## v0.8.3　引き継ぎ前に担当者ごとの資料を照合

[更新ガイド](guides/v0.8.3.md) · [英語の変更点](releases/v0.8.3.md) · [実測記録](verification.md)

[5部署17人の試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/100)で、3件目の資料が届いていなくても検査役が「すべて確認済み」という報告を受け入れました。運用者のスクリプトで、担当者ごとの取得記録と純正 Commons の本文を照合できるようにしました。未取得・変更・取得失敗の資料は、番号を確認して取り直せます。

日本語の会議では、[担当する話題に該当する箇所](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/101)が一つに絞れるときに、資料の全文と一緒にその一節をモデルに渡します。音声の検査案と投影機の準備を別々に提案できるか確認しました。

[実アカウントでの外部送達試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/95)は保留し、今回の評価から除外しました。長期運用と訂正の効果測定は [#96](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/96)、デスクトップ同梱版の実機検証は [#97](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/97) で追跡しています。

## v0.8.2　点検表の照合と Grok の保存先

[更新ガイド](guides/v0.8.2.md) · [英語の変更点](releases/v0.8.2.md)

[警告件数を照合する機能](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/99)を追加しました。運用 PC で元のバイト数から警告件数を計算し直し、申告違いと点検表の差し替えを区別します。[コマンドの使い方](ghost-runtime.md#4-手元で点検する)と[実測記録](verification.md)を掲載しています。定期実行と担当間の引き継ぎを長期で確かめる作業は [#96](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/96) で続けます。

[外部クライアントの更新先](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/95)も運用プロファイルごとに分けます。Windows で Grok の更新がほかのプロファイルに及ばないことを確認しました。[操作と制約](ghost-runtime.md#grok-の更新先を分ける)を掲載しています。実アカウントの認証と外部への送達は引き続き検証対象です。

## v0.8.1　Windows で深い保存先を使う

[本人 DM の保存先を維持する修正](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/98)では、受信機のホームを変えずに、質問の続きと明示的に保存したメモを読み戻せます。[更新手順](guides/v0.8.1.md)と[実測した範囲](verification.md)を掲載しています。

## v0.8.0 の Ghost Bot 連携

[本人 DM の操作と管理画面](guides/v0.8.0.md) · [導入手順](ghost-runtime.md) · [82項目の検証範囲](comparison/ghost-v080.md) · [v0.7.0 時点](comparison/ghost-v070.md)

[この版の7件](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestone/21)は、本人が相談する入口と、運用者が管理する入口を分けて検査しました。モデルの回答を固定した試験、合成データを使った画面操作、実モデルの結果は各行に明記しています。

- [#88 実行環境と個体の管理](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/88)
- [#89 本人DMでの会話](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/89)
- [#90 記憶・予定・行動履歴](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/90)
- [#91 行動ルールとスキル](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/91)
- [#92 共有スペースと連携](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/92)
- [#93 モデルと権限、管理画面](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/93)
- [#94 複数部署での業務検証](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/94)

## 実アカウント・長期運用・端末での確認

[継続して確認する項目](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestone/22)は、検証条件がそろってから判定します。

- [#95 外部サービスへの接続](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/95) は保留中です。実アカウントでの認証、相手への到達、取消・解除後の拒否は今回の評価に含めません。
- [#96 業務と訂正の継続記録](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/96) では、日をまたいだ予定の実行と停止、引き継ぎ、訂正前後の件数と対象件数を確認します。
- [#97 デスクトップと復旧](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/97) では、同梱アプリ、本人の入力優先、再起動と接続障害からの復帰を実機で確認します。

## v0.7.0 のチャンネル別ヘッダー

[ヘッダー画像の設定 #87](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/87) の[操作例と画面](guides/v0.7.0.md)を公開しました。営業は右上がりの矢印、開発はノート PC、品質保証は盾、運用はレンチと歯車が目印です。小さな見出しでも、色と形の両方で見分けられるようになりました。

- 「会社メニュー → ヘッダー画像」で、8 種類のイラストか手元の画像を選び、チャンネル名と並べて確認してから保存できます。「標準」を選ぶと従来の絵に戻ります。
- 変更できるのは、そのチャンネルの設定を編集できる参加者です。チャンネルを切り替えたときの表示、同時編集、別の参加者への反映、スマホ幅での操作を[確認しました](verification.md)。

## v0.6.0 の案件追跡

[GitHub・Gitea 連携 #85](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/85) を [v0.6.0](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestone/19) に追加しました。仕様書や配布資料を共有ストレージに置いたまま、リンとの本人 DM から案件ごとの Issue・PR と検査結果を確認できます。

- 運用 PC で接続先を登録します。リンに `!repo list` と送り、案件の返信欄で `!repo link hinata issue 1 pr 2` のように登録名と番号を指定します。Issue または PR だけでも使えます。
- 同じ返信欄で `!repo` と送ると、紐づけ時と現在のコミットを比較できます。検査結果は現在の版について表示し、検査なし、取得失敗、実行中、失敗を合格と区別します。
- 非公開 Gitea で提出版の変更と再起動後の保持を、別のスレッドで公開 GitHub の Issue とマージ済み PR を確認しました。連携は読み取り専用です。`!repo unlink` でそのスレッドの追跡だけを解除できます。
- [日本語の書体 #86](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/86) を、リンの返信・会社メニュー・共有資料で揃えました。コマンド例と会話中のコマンドには同じ等幅フォントを使います。

[日英の表示と検証記録](guides/v0.6.0.md) · [接続設定](repositories.ja.md) · [タスクと受入条件](tasks.md)

## v0.5.1 の担当別の相談

[本人の DM での並列相談 #83](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/83) では、調査が不足している情報と確認先、開発が具体的な作業とその影響、検査が試験と合格条件を考えます。[相談の使い方](delegation.md)と[マイルストーン](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestone/18)から確認できます。

[部屋での追加質問 #84](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/84) では、最後の返信が見えてすぐに同じスレッドから質問した場合、送信の確認を最長1秒待ちます。応答が確定し、部屋の参加者をもう一度確認できた場合だけ、指名した社員が自分の回答を踏まえて答えます。v0.5.1 ではこの2件を加え、計85件を追跡します。

## v0.5.0 の部署間の引き継ぎ

[こもれび工房の実験](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestone/17)では、1つの Mattermost チームを1社として使います。全体連絡と共同案件は同じ会社の中に置きます。[部署の操作ガイド](departments.ja.md)と[5人の操作記録](department-trial.md)を公開しています。

- [部署の登録と切替 #76](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/76)　管理者が営業・開発・品質保証・運用の非公開チャンネルを部署として登録します。兼務者には所属する部署だけを表示し、同名の資料と本人の予定が部署間で混ざらないことを確認しました。
- [5人の引き継ぎ #75](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/75)　各自がブラウザで次の操作を選び、4部署の報告を1つの返信欄に集めました。社長役は準備と検査の時刻を照合し、10時開場を見送りました。
- [リンの時刻判断 #77](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/77)　最短10時15分の検査開始に対して、リンが10時開場を勧めた誤りを修正しました。元の相談と別の時刻の相談を実モデルで再検証しました。
- [チャンネルの分類 #79](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/79)　全社・所属部署・共同案件を折りたためる見出しで区切り、所属に応じた表示と既存の鍵、下書きを確認しました。
- [この PC の常設版 #80](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/80)　検証用の環境とデータを分け、サービス再起動後も同じ工房と資料を開けるようにしました。[入口と復旧](resident.ja.md)に電源・サインインの条件を記載しました。
- [社員のデスクトップブラウザ #81](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/81)　本人の DM から登録ページのリンクを選び、Windows の Chrome で開いた見出しと調査担当の回答を照合しました。[操作例と共有範囲](browser.md)を確認できます。

### 公開後の検査で見つかった改行の差

v0.5.0 の wheel をタグから作り直し、[ダウンロード後の検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50769227526)でインストールとプラグインの再ビルドを確認しました。[配布物の検査 #29](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/29)を更新し、公開前にもコミットの原本と比較します。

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
| v0.1.12 | 個人の端末を使わず、DMと開発室から依頼を完了できるか調べる | 実モデル2経路、固定20課題の結果、承認前の変更、宛先、実行回数を照合 | [検査内容](guides/v0.1.12.md) |
| v0.1.13 | 本人用ツールから複数担当に相談し、利用量、指示案、記憶や権限を確認する | [担当の指名から提出版の確認まで](owner-tools.md)、旧版からの移行、停止と重複排除 | [変更点](releases/v0.1.13.md) |
| v0.2.0 | 単独担当の安定性を検査する | 同一版で AT-01〜16 の再現可能な条件を検査し、対応する移行形式を明記 | [結果の読み方](guides/v0.2.0.md) |
| v0.3.0 | 調査から独立 QA までの3担当を検査する | 同一版で単独構成を再検査し、AT-17〜24 の引き継ぎ、予算、中断、版の対応を検査 | [操作と結果](guides/v0.3.0.md) |
| v0.3.1 | [社員別に実行ツールとモデルを選ぶ](harnesses.md) | 本人DMでの切替、履歴分離、並列相談、無料枠の照合と停止を検査 | [#40](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/40) |
| v0.3.1 | [Ghost Bot と M3 Code の組み込み状況を比較する](comparison.md) | 機能・CLI・ツールを公開ソースと照合し、対応範囲を記録 | [#49](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/49) |
| v0.3.2 | [5人分の操作を15件再試験](journey-results.md)し、最新案件と図のキー操作を修正 | [実際の画面と検証範囲](guides/v0.3.2.md)を参照 | [#46](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/46) |
| v0.4.0 | 案件の資料を[共有ストレージ](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/50)で更新する | 部屋ごとの権限、旧版、更新競合、退室後の閲覧拒否、再起動後の再取得 | [操作例](guides/v0.4.0.md) · [結合試験の結果](drive-results.md) |
| v0.4.0 | [実行確認と差分](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/51)を本人用フォルダから開く | チャットは要点と対象版への入口だけ。確定した原文の一致と承認の失効を確認 | [操作例](guides/v0.4.0.md) · [結合試験の結果](drive-results.md) |
| v0.4.0 | [社員と相談](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/52)して追加質問する | 文脈を引き継ぐ会話と新規の相談を実モデルで区別。共有した資料の範囲で意見を返す | [実際の会話](guides/v0.4.0.md) · [検証結果](drive-results.md) |
| v0.4.0 | [コマンド名を強調する](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/58) | `!approve` や `!usage` を通常文と見分ける。番号と引数を保ち、PCとスマホ幅で確認する | [実際の画面](guides/v0.4.0.md) · [操作の検証](drive-results.md) |
| v0.4.0 | [チャンネルを用途別のアイコンで示す](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/60) | 雑談・全員・開発・告知を見分け、鍵・通知・選択・DM表示を保つ | [実際の画面](guides/v0.4.0.md) · [操作の検証](drive-results.md) |
| v0.4.1 | [社員ごとの接続先](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/40)を選ぶ | リンの本人 DM で切り替え、次の依頼にローカルモデルが答える。設定の保存と応答確認を分ける | [設定・検証結果](harnesses.md) · [実画面](guides/v0.4.1.md) |
| v0.4.1 | [引数と返信中の操作例を強調する](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/63) | 送る範囲がひと続きに見え、選択しても投票しない。本人用ツールの日英の例と PC・スマホ幅の会話を確認する | [操作方法](office.md) · [実画面](guides/v0.4.1.md) |
| v0.4.2 | [社員の返信を読みやすくする](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/65) | モデル設定の保存と接続確認、提案と実施、実行承認と採用を区別する。日英と拡大時の表示を確認する | [5人のレビュー](reply-review.md) · [実画面](guides/v0.4.2.md) |
| v0.4.3 | [5人が実際に操作して見つけた問題を直す](live-personas.md) | リンへの直接相談、キーでの図の確認、日またぎの予定、資料の版の切替、差分の範囲をそれぞれ再確認 | [5件の修正](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestone/16) · [実画面](guides/v0.4.3.md) |
| v0.5.0 | [1社の中で所属部署と共同案件を切り替える](departments.ja.md) | 5人の引き継ぎ、開場判断の訂正、所属別の仕切り、常設環境と社員用Chromeの連携 | [6件の検証](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestone/17) · [実画面](guides/v0.5.0.md) |

## v0.4.2 公開後の操作調査

[5人の操作調査 #67](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/67) では、独立した5人の AI エージェントが Mattermost の画面を見て次の操作を選びました。**v0.4.2 では3人、修正後の開発版では5人が目的を達成しました。** [調査記録](live-personas.md)には、途中で止まった操作と再試験の結果を両方残しています。[タスク表](tasks.md)では調査5件と改善5件を分けています。

## v0.4.3 の改善と再確認

[5件のマイルストーン](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestone/16)で各修正の検証状況を追えます。

- [リンへの直接相談 #68](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/68)　チームを有効にしたまま、リンだけが本人DMで質問と続きに回答しました。モデルの呼び出し先も照合しました。
- [図と原文 #69](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/69)　200%拡大と強制カラーでキーだけを使い、工程の順番と部品の接続を読み比べました。
- [夜間の予定 #70](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/70)　日またぎの予定を中止して復元。月をまたぐ予定でも終了日時が合い、下書きが残りました。
- [相談で参照した資料 #71](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/71)　返信から当時の版を開き、最新版の会場と人数が変わったことを確認して会話に戻れました。
- [似た依頼と差分 #72](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/72)　ログイン案件を特定し、登録検査に合格しても2ページ目に依頼外の変更があると判断できました。

## v0.3.0 公開後の利用シナリオ

**社員ごとの実行先**を本人DMで確認し、変更できます。運用担当が OpenCode、Claude Code 経由の GLM、GLM API、既存のモデル設定を登録し、依頼主が `!models` で選びます。過去の会話の続きは元の接続先に固定します。確認できない応答や価格は停止理由として扱い、別のモデルに自動転送しません。料金表の掲載、接続先の登録、応答の確認を分けて記録します。

[機能比較](comparison.md)は v0.3.0 を基準に、従来の139項目と追加の37項目を個別に判定しました。コマンドとツール定義も別表に収録しています。[v0.3.1 の実行先切替と検証範囲](guides/v0.3.1.md)では、実際のモデル応答と経路試験を区別しています。

v0.2.0 時点の集計対象は39件でした。社員別実行と機能比較の2件、利用シナリオ15件、修正と再試験1件を追加し、57件に増えました。さらに v0.4.0 の共有ストレージ、版を指定した確認、社員との会話の6件と、コマンド表示とチャンネル一覧の改善2件を加え、計65件になりました。v0.4.1 では、引数と返信中の操作例まで読めることを独立した条件として追加し、計66件になりました。v0.4.2 で[社員の返信](reply-review.md)を加え、計67件になりました。公開後の操作調査5件と改善5件で計77件になりました。v0.5.0 では部署の切替、5人の引き継ぎ、リンの時刻判断、チャンネルの分類、常設版、社員用ブラウザを加え、計83件を追跡します。[各ケースで確認できたこと](journey-results.md)も個別に記録します。版ごとの棒グラフでは、以前の版の進捗を同じ分母で比較できます。

以下は手順を固定した自動試験です。5人とも Mattermost から始めます。名前を選ぶと、課題文、事前条件、操作、判定方法と失敗時の戻り方を読めます。各ケースを[タスク表](tasks.md)で個別に追跡します。

| ペルソナと手順 | 端末・入力・言語 | ケース | 進捗と結果 |
| --- | --- | --- | --- |
| [真奈・社長](personas/ceo.md) | 390 × 844・縦・タッチ・日本語 | CE-01、CE-02、CE-03 | [#41](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/41) |
| [ハル・新入社員](personas/newcomer.md) | 820 × 1180・縦タブレット・タッチ・英語 | NE-01、NE-02、NE-03 | [#42](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/42) |
| [遥・開発責任者](personas/lead.md) | 1440 × 900・デスクトップ・マウスとキー・日本語 | LD-01、LD-02、LD-03 | [#43](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/43) |
| [奏・運用担当](personas/ops.md) | 1366 × 768・ノートPC・ポインターとキー・英語 | OP-01、OP-02、OP-03 | [#44](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/44) |
| [葵・キーボード利用者](personas/access.md) | 1280 × 800・200%ズーム・コントラスト強調・日本語 | AX-01、AX-02、AX-03 | [#45](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/45) |

最初に目的だけを伝え、操作の順番、迷った場所、誤操作、所要時間、ヒントの有無、復帰の成否を記録します。ブラウザや自動操作で再現した場合は、使用した環境を明記します。AI の意見、実際の画面で観測した挙動、人による試行を区別します。

問題にはケース ID と再現手順を付けます。意図しない実行や情報開示、下書きの消失、キー操作で抜けられない画面があれば、その操作を止めて原因を調べます。修正前後を同じ条件で照合し、全15ケースを再実行します。画面を変更した版は、テスト用データだけを表示した画面と検証条件を英語のリリースノートに残します。

[元のキットの調査票](acceptance.md)は当初の評価方法を保存する資料です。自動検査は人の評価件数に含めません。対応を実証していない旧バイナリ、端末固有の通知、操作感については、公開時の検証範囲に含めません。

### 追跡する Issue

- [#1 追跡漏れの検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/1) と [#2 検索欄と配色](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/2) を v0.1.7 にまとめました。
- [#3 会話内の図と文章](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/3)、[#21 専用画像](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/21)、[#22 パステル](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/22) は v0.1.8 に含まれます。
- [#4 スキル](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/4)、[#25 組織図](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/25)、[#26 配布物とCI](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/26)、[#27 メール未設定の帯](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/27)、[#28 社長の Ghost アイコン](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/28) は v0.1.9 で確認しました。
- [#5 予定](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/5) と [#8 各画面への入口](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/8) に加え、[#29 配布ファイルの照合](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/29) を v0.1.10 で検査しました。
- [#23 日英切り替え](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/23) と [#24 READMEの実画面](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/24) を v0.1.11 で確認しました。UI を変更した版には [#30](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/30) の手順で、実際の画面、変更内容、原寸リンク、検証環境を記載します。
- [#31 タッチ操作](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/31) と [#32 固定20課題](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/32) は、使い捨て環境で完結し、開発側で再現できます。
- [#33 検査環境と結果の公開](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/33) で GitHub Actions の実行環境を更新し、[課題別の結果と所要時間](controlled-results.md)を掲載しました。
- [#37 単独構成の自動検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/37) と [#38 担当の指名と引き継ぎ](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/38) は同じ版の検査結果と Git のコミットを照合します。
- [#6 単独構成](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/6) と [#7 3担当の構成](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/7) は任意の利用者調査です。通常版の公開条件から分けて管理します。

## 確認できた操作と残る範囲

[タスク表](tasks.md)の「確認済み」は各行に記載した条件だけを数えます。公開版の数、GitHub の Issue 件数、元の調査票の合格数とは集計単位が異なります。

| 入口 | 確認したこと | 残る範囲 |
| --- | --- | --- |
| [開発室](targeted-replies.md) | 指名した1人が案内を返す。業務依頼とは別に扱う | 自由な Bot 同士の会話や外部フィードは扱わない |
| [本人用ツール](owner-tools.md) | 個別の[人格と記憶](people.md)、[指示案](skillbook.md)、[行動条件](rules.md)、[連携権限](integrations.md)を確認する | 人格の自動同期や無人実行を行わない |
| [並列相談](delegation.md) | 2〜3担当に同じ質問を渡し、[担当別の実測値](usage.md)を照合する | 相談先から別のモデルへの再委任やファイル操作は許可しない |
| [修正案の受け取り](delivery.md) | 採用を記録した版だけ別の作業ツリーに展開し、[公開 PR の検査](pull-evidence.md)を照合する | 公開、マージ、本番反映は自動で行わない |
| [端末と画面](clients.md) | Chrome の PC 幅、タッチ操作、言語切り替え、同席者への非表示 | 実端末での通知の到着と通知からの遷移は未検証 |

[Ghost Bot の65項目](ghost-bot-audit.md)と[M3 Code の74項目](m3-code-audit.md)は比較時点の記録です。[版ごとの変更点](coverage.md)と[各項目の担当タスク](tasks.md)を併記しています。

## 公開前の確認

1. Issue に操作の入口と終了条件を記録し、`feature/*` で仕様とテストを作り、`develop` に統合します。機能の変更は公開ブランチで追えます。
2. `release/*` で版番号、README、変更点、試し方をそろえます。`python -m tools.check_docs --tag v0.1.0` の版を読み替え、リンクと配布物を確認します。
3. 検証した内容を `main` に統合し、そこでタグを作成します。GitHub Releases に通常版を公開し、配布物と本文を読み戻します。変更は `develop` にも戻します。
4. [検証結果](verification.md) は試験対象の版・コミット別に管理します。無断実行、重複実行、別アカウントへの開示などを観測した場合は、公開を止めて原因と影響を確認します。
