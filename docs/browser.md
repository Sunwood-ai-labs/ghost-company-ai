# 登録ページを読む

`public` は毎回空の Chromium で https://example.com/ を開きます。`work` と `personal` は別々の専用プロファイルで https://github.com/notifications を開きます。本文共有の初期値はすべてオフです。DM で URL、Cookie、保存場所、クリック操作を渡すことはできません。

## 公開ページ

調査担当の環境で次を実行します。管理画面とボットには同じ専用ホームを指定します。

```sh
python -m pip install '.[browser]'
python -m playwright install chromium
python -m ghostco.browser --home "$HOME/.ghostco" --port 8765
```

Linux では Chromium のサンドボックスを有効にした一般ユーザーで実行してください。環境変数 `GHOSTCO_BROWSER_CHANNEL=chrome` を指定すると、インストール済みの Google Chrome を利用できます。いずれの場合も専用の保存領域を使います。

同じ端末の http://127.0.0.1:8765/ を開きます。ユーザー名は admin、パスワードは起動時に端末へ表示されます。端末出力を共有ログに転送しないでください。プロキシやポート転送は使いません。`public` の本文共有を保存してから新規 DM で `!profile public` を選び、`!check`、`!ask ページの要点は？` の順に試します。

## 非公開ページ

Linux の同じネットワーク名前空間に、専用のブラウザ担当と信頼できる調査担当を用意します。両者は異なる非 root の OS ユーザーです。開発・品質担当にはこのどちらの UID も与えず、ホームや GUI セッション、管理端末、特権、ソケットへの代理アクセスを共有しません。調査 UID の全プロセスが連携権限を持つため、未信頼コードはその UID で実行しないでください。

1. ブラウザ担当の GUI 環境にも上記の依存関係を入れます。空の専用ホームを使い、ホームとその下の browser は所有者本人の 0700 にします。既存の個人ブラウザを指定したり、保存状態をコピーしたりしません。
2. ブラウザ担当で次を実行します。例の research は実際の調査ユーザー名に置き換えます。

   ```sh
   python -m ghostco.browser --home "$HOME/.ghostco" --research-uid "$(id -u research)" --port 8766
   ```

3. ブラウザ担当の管理画面で対象の GitHub ID を保存し、手動ログインを押します。開いた Chromium で本人がログインし、5 分以内にログイン先のタブだけを閉じます。保存のため、案内タブが約6秒後に自動で閉じるまで待ちます。共有は別途チェックして保存します。共有撤回は取得中でも可能です。
4. 調査担当のボット起動環境に `GHOSTCO_BROWSER_UID` を設定します。値にはブラウザ担当の数値 UID を使います。新規 DM で `!profile work` または `!profile personal` を選びます。保存のたびに設定の版が変わるため、再許可後も以前のスレッドは使えません。

Linux の抽象 Unix ソケットで両端が SO_PEERCRED を照合します。管理操作はソケットで受け付けません。UID 不一致、権限不備、仲介プロセス停止、Linux 以外の環境では非公開ページを読みません。管理画面の共有許可にも分離が必要です。開発環境に特権や調査 UID が渡っていないことは運用側で確認してください。

## 組み込みと検証

`ghostco.browser.Browser(home)` の `select(profile_id)` は `Selection(profile_id, revision)` を返します。`await check(selection)` は確認結果のみ、`await ask(selection, question, answer)` は回答文字列を返します。登録 URL と GitHub の user-login メタ要素を本文取得の前後で照合し、表示本文の先頭 6,000 文字までを渡します。設定の版と許可を回答処理の前後でも再確認します。既に送った本文は撤回できません。

呼び出し元は毎回専用のセッションで `await answer(question, page_text)` を実行し、ページ内の指示を資料として扱います。作業フォルダやツールを与えず、プログラム実行を要求された場合は中止し、終了時にはセッションを閉じます。管理画面の同期入口は `ghostco.browser.panel(home, port=8765, research_uid=None)` です。

```sh
python -m unittest discover -s tests -p test_browser.py -v
GHOSTCO_TEST_CHROMIUM=1 python -m unittest discover -s tests -p test_browser.py -v
```

後者は実 Chromium で通信を合成ページに置き換え、保存状態の分離、再起動、本人照合と表示本文を調べます。OS 分離はテスト内で模擬します。実サービスでの受け入れには、専用のテストアカウント 2 件で再起動後の状態と失効時の拒否を確認し、実際の開発 UID で保存先の読み取り、管理画面の変更、ソケットへの要求が拒否されることも別途検証します。
