# v0.1.0 の台帳から受信履歴を移す検証

[移行手順](migration.md)のうち、受信記録、承認、復元を匿名データで確認する。実行対象はリリース済みの Ghost Company v0.1.0 の台帳モジュール。NekoShift 試作版 4828d5b は提供資料、復旧用 Git オブジェクトの索引、リリースタグの履歴、提供された公開 wheel からは入手できなかった。試作版の互換性、実アカウントのログイン継続、稼働中の排他制御は未検証。

## Linux CI での実行

Python 3.11 以上と Git を使う。チェックアウト時にタグと履歴を含める（GitHub Actions の checkout では `fetch-depth: 0`）。リポジトリ直下で次の順に実行する。後者のみ pytest が必要。

~~~sh
timeout 60s python -B tools/lab_upgrade.py
timeout 60s python -B -m pytest -q tests/test_lab_upgrade.py
~~~

単独コマンドはタグがない場合も失敗する。一般のテストでは Git やタグがない配布物で実物試験だけをスキップするため、CI では単独コマンドを必ず実行する。ネットワーク接続や Mattermost の設定は不要。旧版と現行版は別々の Python プロセスで実行し、ホーム、ロック、台帳は一時ディレクトリごと破棄する。

## 旧版の識別

- タグ v0.1.0 のコミットは `f595918ea590b71cffff808effe7ae723afdf387`。
- src/ghostco/ledger.py の SHA-256 は `73e8dbc2bc0be04e2a123506336eaa59894dd9316f748bd6a8178f99dcb20cd4`。手元の v0.1.0 wheel 3ファイルの同梱モジュールもすべて一致した。
- 実行ごとにタグの指すコミットと、そこから取り出したモジュールの SHA-256 を照合する。どちらかが違えば実行を中止する。

## 確認する動作

1. 旧版の Ledger.receive で2件を受け付け、1件を完了し、もう1件には承認番号を発行する。台帳の別コピーで同じ番号を使って承認できることを先に確認する。
2. 旧版の posts.key はサイト、本人、投稿 ID のハッシュだけを持つ。既知の入力から計算したキーと実台帳の全キーが一対一で対応するときだけ、対応する3列を一時 SQLite に書き、現行の [export_receipts](export-receipts.md) に渡す。未知の ID は復元できない。実運用で入力一覧がない場合には使えない。
3. 移行元の作業コピーには received.json と旧台帳のバイト列を v010.sqlite3 として置く。稼働済みの ledger.sqlite3 は migrate が拒否するため、実環境の保存先は直接渡さない。退避先の旧台帳を元とバイト単位で照合し、そこから別の空の保存先へ restore する。
4. 移行先と復元先で本人の2件だけを取り込み、台帳を開き直して再取込が0件になることを確認する。旧ジョブと旧承認は再開せず、同じ2投稿は再受付せず、新しい投稿は受け付ける。

成功時の JSON は exported が 2、migrated と restored の両方で duplicates が 2、old_approval が false、new_post が true になる。承認番号、ジョブ ID、個人のパスは出力しない。
