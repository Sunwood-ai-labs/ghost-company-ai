# SQLite の受信履歴を移行用に書き出す

旧環境で受信済みの投稿を再処理しないために、移行元の設定フォルダーに `data/received.json` を用意します。旧版の実物のDBやバイナリでは未検証です。以下のテーブル名と列名は合成データの例です。手元のDBで列の意味を確認してから実行してください。

1. 旧環境の書き込みを停止し、未反映の変更がない一貫したSQLiteのコピーを、移行元フォルダーの外に用意します。元のDBに `-wal` が残っているときは本体だけをコピーせず、SQLiteのバックアップ機能で単独のDBを作成してください。付随ファイルを手で削除すると履歴を失うおそれがあります。
2. 自分だけがアクセスできる移行元フォルダーに `data` ディレクトリを作成します。既存の `received.json` は上書きも統合もできません。入力と出力はリンクを含まない絶対パスで指定します。処理中はコピーと出力先を他のプロセスから変更しないでください。
3. 実テーブルの名前を指定して実行します。SQLite 3.37 以上が必要です。

```powershell
ghostco export-receipts C:\offline\snapshot.db C:\migration\old\data\received.json --table receipts
```

既定の列名は `site`、`owner`、`post_id` です。列名が異なる場合は次のように指定します。

```powershell
ghostco export-receipts C:\offline\snapshot.db C:\migration\old\data\received.json --table inbox --site-column server_url --owner-column user_id --post-column message_id
```

テーブル名と列名には半角英数字と下線だけを使い、大文字と小文字も一致させてください。ビューや生成列は指定できません。指定した3列は全行が出力対象です。トークンや本文の列を割り当てないでください。文字列だけでIDと秘密情報を判別することはできません。

サイトは設定と同じ規則で正規化し、本人IDと投稿IDはそれぞれ半角英小文字と数字からなる26文字の文字列として検証します。1行でも不正なら出力しません。入力に `-wal`、`-shm`、`-journal` が付随する場合も中止します。

出力は3項目だけのUTF-8 JSON配列です。正規化後の3項目がすべて一致する行を1件にまとめます。件数を確認してから、この例では `C:\migration\old` を移行元として `ghostco migrate` に進んでください。0件の場合は空配列になるため、対象テーブルを再確認してください。
