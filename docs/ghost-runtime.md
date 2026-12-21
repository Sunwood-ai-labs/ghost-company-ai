# 純正 Ghost Bot と連携するための検証項目

[ロードマップ](roadmap.md) · [v0.7.0との比較表](comparison/ghost-v070.md) · [従来の管理コマンド](upstream.md)

v0.7.0 では、管理端末の `ghostco ghost` から個体の一覧や作成など8操作を使えます。Mattermost の社員への依頼は Ghost Company が処理します。モデル名や社員の表示名が同じでも、純正 Bot の会話や記憶は引き継がれません。

次の検証では [The Harness 0.93.0 の比較元コミット](https://github.com/EvolvingLMMs-Lab/the-harness/tree/85f00a9693fcbea727bb796b3371e8ecfb4cdabd) と agent 0.7.0 を使います。運用 PC で管理者が実行する操作、本人の DM から使える操作、他の社員と共有する範囲を分けて確かめます。

| タスク | 取り上げる操作 | 確認すること |
| --- | --- | --- |
| [#88](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/88) | 実行環境と個体の管理 | 純正の実行環境を専用の保存先に導入し、個体の作成・選択・移送と復旧を確かめる。CLIとSDKが同じ個体を参照することを確認する。 |
| [#89](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/89) | 本人DMでの会話 | 本人DMを個体と会話に結び、再起動後の続き、別の会話との分離、割り込みと停止を検査する。 |
| [#90](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/90) | 記憶・予定・行動履歴 | 記憶を保存して忘却し、繰り返し予定を変更・取消・復元する。実行時刻に達した予定と履歴を照合する。 |
| [#91](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/91) | 行動ルールとスキル | 行動木の分岐を再生し、修正案から作ったスキルを審査・試験して再利用する。問題のある変更を取り消せることも確かめる。 |
| [#92](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/92) | 共有スペースと連携 | 複数の個体で会話、反応、未読、資料の版とボードの競合を確かめる。Mattermostの非公開資料を勝手に渡さない。 |
| [#93](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/93) | モデルと権限、管理画面 | モデルの選択、外部エージェントとの通信、予算、承認範囲、管理画面を検査する。状態照会でインストールや起動を行わない。 |
| [#94](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/94) | 複数部署での業務検証 | 隔離した会社で依頼を受け、複数担当の報告を元の数値と照合する。指摘の反映と手順の再利用まで記録する。 |

## 検証の読み方

- 操作名の照合と実際の操作は別々に記録します。比較元と同じコミットでは、93操作と別名39件の全132行を認識しました。同じバージョン表記の[リリースタグ](https://github.com/EvolvingLMMs-Lab/the-harness/tree/92b71df667a90050b459d26f0abfa158da6bd160)では、`ghost status` と `agent status` が発言として処理されます。状態確認は `ghostco native check` を先に行い、コミットを確かめてください。
- 登録済みの予定には実行結果が必要です。スキルには自己試験と次の依頼での再利用記録が必要です。長期的な改善効果は観察期間と比較条件がそろった場合にだけ判断します。
- 公式機能と会社独自の運用手順を区別します。権限が必要な外部接続は対象のサービス、使った経路、未確認の条件を明記します。
