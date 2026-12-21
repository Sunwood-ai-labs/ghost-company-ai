# Ghost Bot と M3 Code から何を取り入れたか

[v0.8.0 の82項目と検査範囲](comparison/ghost-v080.md) · [v0.7.0 時点](comparison/ghost-v070.md) · [本人 DM と管理画面の使い方](ghost-runtime.md)

v0.8.0 では、本人 DM、運用者の端末、管理画面、純正 SDK の入口を分けて検査しています。下の表は更新前の v0.3.0 の比較記録です。

[README in English](../README.md) · [日本語](../README.ja.md) · [実行先の選択を15の観点で比べる](comparison/providers.md) · [開発タスク](tasks.md)

Ghost Company v0.3.0 では、Mattermost の本人DMや登録した部屋から仕事を依頼できます。調査・開発・検査の役割を分け、依頼主が実行を承認します。Ghost Bot の自律学習や M3 Code の汎用開発環境まで備えた製品ではありません。

## 機能を探す

各表の機能名から上流の該当行へ移動できます。Ghost Company の実装、試験、どこまで操作できるかは右側の列にまとめました。重複する目的や別名があるため、機能と呼び出し方法の件数は別に扱います。

| 調査表 | 全件 | 相当 | 一部 | 未実装 | 対象外 | 未検証 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Ghost Bot の機能](comparison/ghost.md) | 82 | 3 | 26 | 50 | 2 | 1 |
| [M3 Code の機能](comparison/m3.md) | 94 | 6 | 18 | 59 | 9 | 2 |
| [Ghost Bot のコマンド](comparison/ghost-commands.md) | 132 | 7 | 29 | 96 | 0 | 0 |
| [M3 Code のツール定義](comparison/m3-tools.md) | 94 | 0 | 13 | 81 | 0 | 0 |

Ghost Bot のコマンド表には `agent` から始まる別名が39行あります。別名を除いた93通りの操作は相当4、一部22、未実装67です。M3 Code で見つかったツール定義と利用者向け機能はいずれも94項目ですが、対応は一対一ではありません。

## 依頼から納品までの違い

| やりたいこと | Ghost Bot / The Harness | M3 Code | Ghost Company v0.3.0 |
| --- | --- | --- | --- |
| チームで話す | Commons で個別指名や全員への呼びかけ、引用返信 | 会話の参照と子タスクの委任 | 登録済みの部屋で指名。開発の指名は調査・開発・検査に進み、部屋には進捗を表示。個別の質問には定型の案内が返る |
| 社員に役割と記憶を持たせる | 人格、記憶、学習、関係を管理 | 委任先にモデルと実行条件を指定 | 本人が社員と人格を紐付け、記憶の再利用を個別に許可。自動学習と本人の全履歴は引き継がない |
| 仕事の手順を残す | スキルの導入・審査と行動木の編集 | スキルと各種ツールの呼び出し | 9件の依頼例と、出典ごとの審査・変更履歴・復元。承認済みの指示文は下書きになる |
| 定期作業を頼む | 予定と自律実行の履歴 | 時刻指定や繰り返しのタスク | 個人予定と繰り返しの表示、取消、復元、下書き。ルールは条件の試算まで。時刻が来ても無人実行しない |
| 複数の実行先を使う | 人格ごとのモデル指定と外部エージェント連携 | 実行プロバイダー、インスタンス、モデル、権限を指定 | 役割ごとのモデル指定と読み取り専用の並列相談。子から再委任はできない |
| 修正を届ける | エージェントにツールを許可 | 独立した作業ツリー、PR、レビュー、CIの操作 | 開発と検査を別に承認。合格した版の採用を記録して別の作業ツリーへ適用。公開PRとCIは照合まで |
| 図を読み、外出先で操作する | GUI、TUI、複数の接続手段 | デスクトップ、遠隔接続、モバイル | Mattermost Web で Mermaid と SysML v2 の限定構文を表示。画面幅を変えた試験からネイティブ通知の到達は判断しない |

## v0.3.0 以降

- [社員ごとの実行先の選択](https://github.com/Sunwood-ai-labs/ghost-company-ai/pull/53)で、役割と実行ツール、接続設定、モデルを分けました。本人DMの `!models` で設定を確認し、新しい会話に適用できます。GLM API、Claude Code 経由の GLM、OpenCode、従来のチャット接続を区別します。OpenCode の無料カタログへの掲載は、今その場でリクエストが通ることを保証しません。
- [共有ストレージ](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/50)、[書類を参照する承認](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/51)、[社員との会話](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/52)は別の課題で追跡します。ここでの集計には後から追加した機能を含めていません。

## 判定と再現方法

「相当」は主要な目的と操作を満たすもの、「一部」は目的の一部を満たすものです。「未実装」は該当する入口を確認できなかったもの、「対象外」は製品の役割や権限の境界から明示的に外したもの、「未検証」は判定に必要な動作の証拠が欠けているものです。たとえば設定を移せても、会話を再開できなければ会話移行には数えません。

基準は [The Harness](https://github.com/EvolvingLMMs-Lab/the-harness/tree/85f00a9693fcbea727bb796b3371e8ecfb4cdabd)、[M3 Code](https://github.com/MiaAI-Lab/m3code/tree/b04a1049af3a1d33ac37f7da6d01d90894575278)、[Ghost Company v0.3.0](https://github.com/Sunwood-ai-labs/ghost-company-ai/tree/fb4f9e66f18c50998b78480da74aa1d0bd282d63) の固定ソースです。機能の判定は静的な比較です。テストのリンクは対象機能の制限や周辺操作も含み、全アプリで同じ操作を実行した証明にはなりません。

```sh
python -m tools.feature_audit --check
python -m tools.feature_audit --check --ghost /path/to/the-harness --m3 /path/to/m3code --local /path/to/ghost-company-v0.3.0
python -m pytest -q tests/test_feature_audit.py
```

2行目では上記の各版を展開した場所を指定します。検査は参照ファイルと行の存在、機能ID、別名、判定、件数と表示表の一致を確認します。各行が示す意味は人がソースを読んで判断します。分類を変更した場合は CSV とこの集計を見直し、`python -m tools.feature_audit --write` で各表を再生成します。
