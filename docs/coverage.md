# 基準版から増えた機能

監査表は [比較開始時のコード](https://github.com/Sunwood-ai-labs/ghost-company-ai/tree/303b7b43ca3397b534c76a61d3efa36d043c9fbc) で固定しています。次の表はその後の変更です。1コマンドが原典の複数の機能にまたがるため、追加したコマンド数を監査表の件数に加算していません。

## v0.1.0 で使える純正 Ghost Bot の管理

| [Ghost Bot の項目番号](ghost-bot-audit.md) | 手元で使える入口 | 制限 |
| --- | --- | --- |
| 10・14・15・16 | `ghostco ghost` と `ghostco agent` の `new`、`list`、`use`、`about`。上流の人格、鍵、表示名、スタイルを利用 | 専用の保存先に限定。自発動作は作成時にオフ。削除・改名・複製には未対応 |
| 18 | `card` で Character Card V3 の名前と人格文を確認 | 画像やファイルの入出力、送信は行わない |
| 29 | `memory` で人格別の記憶を表示 | チャットからの書き込み、忘却、別の社員への共有は不可 |
| 46・57 | `doctor` で状態を診断。`usage` で日・週・月の利用状況を確認 | 修復・更新や予算変更は行わない。集計対象は上流の人格のみ |

[導入と8コマンド](upstream.md) · [実装](../src/ghostco/upstream.py) · [引数と環境の試験](../tests/test_upstream.py) · [CLI の試験](../tests/test_ghost_cli.py)

ここで選択した人格は Mattermost の担当者として自動起動しません。Ghost Company で担当を決めるのは [社員名簿](../examples/roster.example.json) です。

## v0.1.1 で増えたグループ指示

| 比較表の項目 | 実装した範囲 | 残る違い |
| --- | --- | --- |
| Ghost Bot 1〜5 | 登録した Mattermost グループ DM と非公開チャンネルの先頭メンション、宛先の判定、役割別の進捗 | 受付 Bot が3担当を表示。Commons の部屋作成・退出や任意の外部チャットには未対応 |
| Ghost Bot 23・26・27・32 | 本人の停止、部屋単位の受付停止と再開、指名または3担当への引き継ぎ | 全体で1件。複数の仕事を並列実行しない |
| Ghost Bot 35・37・38 | 依頼者・参加者の照合、本人 DM 限定の個別承認、期限付き番号、グループの定型通知 | 他の参加者に実行権限を付与しない。汎用的な承認カードは未対応 |
| M3 Code の委任とメンション | グループの依頼と専用 DM を対応付け、登録済み担当を呼び分ける | 過去の別スレッド参照や子のモデル選択は未対応 |

[部屋の登録と指示](office.md) · [受信と投票の検証](../tests/test_office_router.py) · [通信の検証](../tests/test_office_transport.py)

## 互換性の境界

- Ghost Bot の Commons、自由会話、行動木、カレンダー、自律学習を一括で取り込む機能はありません。
- [M3 Code の機能一覧](m3-code-audit.md) は設計の比較です。M3 Code のアカウントや履歴は使いません。任意モデルへの並列委任、worktree 管理、PR 作成と CI 管理は製品の機能に含まれません。
- 見た目は Mattermost と専用のブラウザ管理画面に依存します。原典アプリと表示が同じという判定はしていません。

[開発ロードマップ](roadmap.md) · [README に戻る](../README.md)
