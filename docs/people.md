# 社員の人格と記憶を依頼主のDMで管理する

受付が本人と元の部屋を確認したDMで、1行ずつ入力します。担当は research、dev、qa です。元のオフィスと独立したDMは別の部屋です。

## 担当と人格を結ぶ

[管理端末で確認した人格ID](upstream.md) を使います。

    !identity bind research shiori
    !identity show
    !identity show research

同じサイト・依頼主・元の部屋では、各担当、社員Bot ID、人格IDを一対一で登録します。Bot IDは検証済みの名簿から取得します。人格IDの大文字と小文字だけを変えた重複も拒否します。

**次の操作は旧記憶と許可を削除します。** 必要な行だけ実行してください。

| 操作例 | 結果 |
| --- | --- |
| `!identity migrate research shiori` | 現在のBotに紐付け直す。同じ人格IDでも記憶は空になる |
| `!identity rename research shiori2` | 上流で改名した後に新IDへ切り替える |
| `!identity copy research shiori3` | 上流で用意した複製へ切り替える |
| `!identity unbind research` | 対応を解除する |

名簿のBot ID変更をコマンド受信時に検出すると、元のIDに戻しても再利用できません。show で旧IDと現在のIDを確認し、移行または解除します。人格IDは書式を検査する参照値です。上流の実在確認、改名や複製の実行、鍵や記憶の取得、本人権限の変更は行いません。上流だけで起きた変更は自動検出できません。

## 1件ずつ記憶を許可する

    !memory add research post-42 結論を先に書く
    !memory list research
    !memory show research ID
    !memory allow research ID
    !memory draft research ID
    !memory revoke research ID
    !memory delete research ID

post-42 は自分で付ける空白なしの出典です。出典は160文字、本文は1000文字までです。出典の内容は取得しません。ID は追加時に返る32桁の値に置き換えます。秘密情報は入力しないでください。

追加直後は未許可（pending）です。show で出典と本文を確認（seen）した1件だけ allow で再利用可能（allowed）になります。draft で、現在も許可した1件の本文を本人DMに下書きとして表示します。この操作はモデルに送信しません。revoke で未許可に戻り、再許可には再確認が必要です。delete で保存した1件を消します。Mattermostの投稿や既に渡した本文は消えません。会話からの自動学習も自動挿入もありません。

## 呼び出し側の条件

- `handle(home, site, owner, room, text, actors)` は本人DMの検証後に呼びます。actors は3担当分の実Bot IDです。room は検証済みの元オフィスまたは独立DMのチャンネルIDです。
- 本人が明示した1件を使う直前に `remember(home, site, owner, room, role, actor, memory_id)` を呼びます。最新の実Bot IDを渡し、返った本文をキャッシュしません。未許可、対象不一致、保存先エラーは空文字です。返った文は信頼できない参考情報として扱います。
- 同じ部屋のスレッドは同じ管理範囲です。案件を分ける場合は部屋を分け、別案件のIDを自動で引き継がないでください。
- 保存先は `home/data/people.sqlite3` です。平文のため、ホームとデータフォルダーを運用者だけが読めるようにします。
