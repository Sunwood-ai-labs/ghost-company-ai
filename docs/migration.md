# NekoShift からの移行と切り戻し

この版は、停止中の保存先から設定、ブラウザの保存領域、受信済み投稿の一覧を取り込みます。試作版 4828d5b の実装と実データは入手できていません。実際の旧 SQLite の列構成、旧バイナリとの排他制御、実アカウントのログイン継続は未検証です。最初は使い捨ての作業コピーで試してください。

## 保存先を選ぶ

両 CLI で同じ環境変数を使います。新旧の値が異なると、値を表示せずに停止します。

| 項目 | 設定 |
| --- | --- |
| 保存先 | GHOSTCO_HOME または NEKOSHIFT_HOME。絶対パスで指定 |
| 作業先 | GHOSTCO_WORKSPACE または NEKOSHIFT_WORKSPACE。保存先と重ならない既存ディレクトリの絶対パス |
| Mattermost | MM_URL、MM_OWNER_ID、MM_BOT_TOKEN。各名前に GHOSTCO_ または NEKOSHIFT_ を付けた変数も使用可能 |

保存先を省略すると、データがある方の ~/.nekoshift または ~/.ghostco を使います。両方にデータがあれば明示指定が必要です。初回は ~/.ghostco を作ります。POSIX では保存先を本人所有の 0700 にし、Windows では親ディレクトリの ACL で本人だけにアクセスを制限してください。リンクやジャンクションを含むパスは使えません。

同じ OS ユーザーで起動する本配布版の両 CLI は、保存先と作業先をそれぞれロックします。どちらかが同じなら二重起動できません。稼働中に ~/.ghostco-locks のファイルを削除しないでください。

## 受信記録を準備する

SQLite にサイト、本人 ID、投稿 ID の各列がある場合は、[受信履歴の書き出し手順](export-receipts.md) に従って `ghostco export-receipts` で必要な列を指定できます。実際のテーブル名や列を自動で推測しません。未対応の台帳を開いた場合や、受信一覧がなく `data` 直下に別の DB がある場合は起動を止めます。

旧プロセス、ブラウザ、同期処理を止め、作業コピーの data/received.json に全受信記録を UTF-8 の JSON 配列で用意します。これはこの版の受け渡し形式です。旧台帳から全件を照合できない場合は切り替えを中止してください。受信履歴が一件もないと確認できた場合だけ空配列を使えます。

```json
[
  {
    "site": "https://chat.example.invalid",
    "owner": "oooooooooooooooooooooooooo",
    "post_id": "pppppppppppppppppppppppppp"
  }
]
```

owner と post_id は小文字英数字の26文字です。サイトと本人 ID が一致する投稿だけを新台帳に登録します。旧承認番号、実行待ちジョブ、会話、ログは再開しません。新台帳 data/ledger.sqlite3 をすでに使った保存先は移行元にできません。

## 移行を実行する

CLI では以下のように実行できます。復元時には表示された退避先を指定します。

```sh
ghostco migrate "$HOME/.nekoshift" "$HOME/.ghostco"
# 切り戻すときだけ実行
ghostco restore "$BACKUP" "$HOME/.ghostco-restored"
```

Python からも同じ処理を呼び出せます。移行先には空か未作成のディレクトリを指定します。親ディレクトリは先に用意してください。

```python
from pathlib import Path
from ghostco.config import migrate

source = Path.home() / ".nekoshift"
target = Path.home() / ".ghostco"
backup = migrate(source, target)
```

移行先の隣に全体の退避先 .ghostco-backup-* ができます。戻り値のパスを手元に記録してください。退避先には認証情報や旧承認も含まれ得るため、公開や直接起動は避けてください。コピーのファイル一覧と SHA-256 を照合し、data/model.json、data/profiles.json、data/received.json、browser/ を移します。browser 直下のポリシーの共有許可は取り消し、版を更新します。

GHOSTCO_HOME で移行先を明示し、古い変数も合わせるか解除します。受信を再開する前に、モデル設定、プロファイルごとのアカウントと保存領域、受信件数を照合してください。非公開ページの共有は OS 権限の分離を確認してから再設定します。

## 中断と復元

移行中断時も移行元は変更されません。.ghostco-partial-* や .ghostco-stage-* は起動に使わないでください。新規投稿の受付前なら、元の保存先を明示して本配布版で再開するか、次のように検証済み退避先から空の別ディレクトリに復元します。

```python
from ghostco.config import restore

restored = restore(backup, Path.home() / ".ghostco-restored")
```

復元でも承認とジョブは引き継ぎません。再移行には別の空の移行先を使います。切り替え後に新しい投稿を受信した場合、退避先だけではその投稿を重複排除できません。現台帳を保全し、受信履歴の差分を照合するまで旧構成で受信を再開しないでください。
