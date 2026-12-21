# 本人 DM で連携設定を確認する

受付 Bot との 1 対 1 の DM で `!tools` を送ると、8 件の設定状況が分かります。
`!tools browser` のように名前を付けると、動作場所、許可範囲、取消担当と手順が表示されます。
使い方は `!tools help` で確認できます。

| 名前 | 管理対象 | 取り消すとき |
| --- | --- | --- |
| mattermost | 受付 Bot | Mattermost 管理者が Bot のトークンを失効させます。受付全体が止まります。 |
| model | 推論 API | 運用担当が Bot を停止し、API 管理者がキーまたは接続許可を取り消します。 |
| host | 承認した作業の実行環境 | 本人が元スレッドで `!stop` を送り、運用担当が環境の停止を確認します。 |
| browser | 登録ページの読み取り | ブラウザ担当が[管理画面](browser.md)で共有を外して保存します。 |
| repo | [GitHub・Gitea の案件追跡](repositories.ja.md) | 本人は `!repo unlink` で案件から解除します。運用担当は `ghostco repo remove NAME` で登録先を削除します。 |
| team | 調査・開発・品質の分担 | 運用担当が Bot を停止し、`--roster` と `--checks`、併用中の `--office` を外します。 |
| speakers | 社員 Bot の進捗投稿 | 運用担当が[部屋設定](office.md)から `speakers` を外して再起動し、管理者が各トークンを失効させます。 |
| office | グループ受付 | 本人が部屋で `!pause` を送り新規受付を止めます。運用担当が `--office` を外して再起動します。 |

「設定済み」は Bot が設定を認識しているという意味です。疎通や権限の有効性は確認しません。
このコマンドは表示専用です。取消後も送信済みの情報や作業済みの変更は残る場合があります。
上流 CLI、パッケージの導入、MCP、Git の push や PR 作成は製品の管理対象外です。
各サービスの管理者に権限の解除を依頼してください。

## Router から呼び出す場合

本人 DM と確認できた投稿だけを渡します。登録 ID と送信者 ID は設定と認証済みの投稿情報から取り、
本文に書かれた名前は使いません。`available` には設定を確認できた連携名だけを入れます。

```python
from ghostco.integrations import describe

reply = describe("!tools browser", owner=owner_id, requester=sender_id, available={"mattermost"})
```

この例では browser は未設定です。未知の名前や余分な引数は応答に引用せず、使い方を返します。
