<img src="src/ghostco/browser/ghost-company.svg" width="104" alt="Ghost Company">

# Ghost Company

**人間は、社長ひとり。社員は全員AI。**

Mattermost の本人 DM から、自分のマシンに調査や開発を頼めます。Bot が実行予定の Python を全文で返すので、対象ファイルと処理を読んでから、その場で承認・拒否できます。進捗と結果も元のスレッドに届きます。

**開発版 0.3.0.dev0**　[導入前の確認](docs/isolation.md) · [検証結果と未確認項目](docs/verification.md) · [検証の記録方法](docs/acceptance.md) · [公開中の開発履歴](https://github.com/Sunwood-ai-labs/ghost-company-ai/commits/develop/) · [Git Flow](CONTRIBUTING.md)

## まずは手元で試す

Python 3.11 以上と Git を使います。デモは外部サービスに接続しません。DM、モデルの提案、承認は模擬し、固定プログラムによるファイル作成と再配送の検査を実際に行います。

```sh
git clone https://github.com/Sunwood-ai-labs/ghost-company-ai.git
cd ghost-company-ai
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
ghostco demo --output ../ghostco-demo
cat ../ghostco-demo/hello.txt
```

<details>
<summary>Windows の PowerShell で試す</summary>

```powershell
git clone https://github.com/Sunwood-ai-labs/ghost-company-ai.git
Set-Location ghost-company-ai
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\ghostco.exe demo --output ..\ghostco-demo
Get-Content -Encoding utf8 ..\ghostco-demo\hello.txt
```
</details>

承認前はファイルが0件、承認後は `hello.txt` が1件になり、中身は「テスト」です。指定した保存先がすでに存在する場合は停止します。保存せず何度も試すときは `ghostco demo` を使ってください。

## 本人の DM から動かす

最初は、破棄できる Linux 環境で試してください。専用の Mattermost Bot、その Bot と1対1で話す本人のユーザー ID、ローカルの Docker Engine、Chat Completions 対応モデルを用意します。受信プロセスは Mattermost に外向きに接続します。インターネットから受信するためのポート開放は不要です。

1. **実行先を決める**　既存のプロジェクトから離れた、新しい作業先を作ります。通常実行はネットワークを切った Linux コンテナを使います。イメージは事前に取得してください。
2. **モデルを登録する**　下は同じマシンで Ollama が稼働し、`qwen2.5:3b` を取得済みの場合です。`setup` は設定を保存します。接続確認は最初の依頼時です。
3. **本人と Bot を結び付ける**　`MM_URL` は `/api/v4` を含まないサイトの URL、`MM_OWNER_ID` は本人の26桁のユーザー ID です。起動時に Bot トークンを非表示で入力できます。

```sh
docker pull python:3.12-slim
export GHOSTCO_HOME="$HOME/.ghostco"
parent="$(mktemp -d)"
export GHOSTCO_WORKSPACE="$parent/work"
mkdir "$GHOSTCO_WORKSPACE"
setfacl -m u:65534:rwx "$GHOSTCO_WORKSPACE"
ghostco setup --base-url http://127.0.0.1:11434/v1 --model qwen2.5:3b

export MM_URL='https://chat.example.invalid'
export MM_OWNER_ID='ここを本人のユーザーIDに変更'
ghostco serve
```

`setfacl` は Linux の ACL ツールです。上の例は所有者だけが入れる一時ディレクトリの内側で、コンテナの UID 65534 に作業権限を付与します。通常運用では専用の保存先と固定の作業先を用意し、[権限と実行上限](docs/isolation.md) を確認してください。作業先の中に鍵、トークン、ブラウザの保存領域を置かないでください。

pytest を使う依頼には、[検査用イメージ](docs/isolation.md#pytest-を使う作業環境) を作成してから `ghostco serve --runtime pytest` を使います。開始時に実行環境を固定し、承認時にも表示します。

本人から専用 Bot に「hello.txt に テスト と書いて」と新規 DM を送ります。返信にある Python 全文を読み、意図どおりなら **その返信と同じスレッド** で承認します。ホストで `cat "$GHOSTCO_WORKSPACE/hello.txt"` を実行し、結果も照合してください。

| DM での操作 | 動作 |
| --- | --- |
| 新規の自然文 / 同じスレッドへの追記 | 依頼を開始 / 直前の会話を使って追加依頼 |
| `!approve 1a2b3c4d` | そのスレッドの表示済みプログラム1件を許可。番号は例 |
| `!reject 1a2b3c4d` | 提案を拒否。別の実行には新しい承認が必要 |
| `!status` | 状態、経過時間、残りの承認期限、配送結果、記録済みの版を確認 |
| `!stop` | 停止を要求。書き込み済みの変更は残る |
| `!help` | 使い方を表示 |
| `!profile public` / `!check` / `!ask 質問` | [閲覧専用スレッド](docs/browser.md) で登録ページを照合・要約 |

一度に動くのは1件です。別の依頼はキューに残さず、完了後の再送を案内します。1件につき承認待ち込み900秒、主モデル24回まで。承認は発行後300秒とジョブ期限の早い方で失効します。会話は直近8スレッドをメモリに保持し、再起動後は新規 DM から始めます。`!status` は再起動後も元のスレッドで使えます。

<details>
<summary>指定したコードだけを提案させる</summary>

依頼の末尾に `python exact` と書いたコードブロックを1つ置けます。モデルに影響範囲を説明させ、確認に進めると判定した場合だけ原文を提示します。差し替えや追加のプログラムは拒否します。本人による承認は毎回必要です。

````text
この内容を一度だけ実行し、結果を教えてください。
```python exact
from pathlib import Path
Path("note.txt").write_text("確認", encoding="utf-8")
```
````
</details>

## 3人で修正案を作る

[社員名簿](examples/roster.example.json) と [必須検査](examples/checks.example.json) を対象リポジトリの外に置きます。名簿の例は `work` を使うので、先に [ブラウザの共有設定](docs/browser.md) を行ってください。作業先には、変更対象だけを含む専用の Git リポジトリを指定します。

```sh
ghostco serve --roster /path/to/roster.json --checks /path/to/checks.json
```

| 担当 | 受け取るもの | 本人に返すもの |
| --- | --- | --- |
| Research | 許可された登録ページ | 再現条件と根拠の要約 |
| Dev | 要約と Git の基準版から作った専用コピー | 変更一覧と提出版の参照 |
| QA | 提出版の読み取り専用コピーと登録済み検査 | 検査ごとの成否と検証した版 |

QA には開発時とは別の承認が必要です。差し戻しは1回、合計5工程まで。最終報告にあるジョブ番号と提出版を使い、`ghostco review "$JOB_ID" "$PATCH_REF"` で [手元の差分と検証記録](docs/workflow.md) を読めます。元の作業ツリーへの反映、マージ、公開、本番反映は自動で行いません。

## 運用上の注意

- **送信範囲**　DM は Mattermost に残り得ます。依頼、実行出力、共有を許可したページ本文は設定したモデルに渡ります。外部モデルには HTTPS と `--key-env MY_MODEL_API_KEY` のような環境変数名を使います。キーの値を設定ファイルやコマンドに書かないでください。
- **結果が不明なとき**　`UNKNOWN` は終了を確認できない状態です。同じ作業先の新規実行を保留します。元のスレッドの `!status` でホストと Docker の終了記録を照合します。自動再実行や自動巻き戻しは行いません。[実行記録と復旧](docs/isolation.md) を参照してください。
- **旧環境からの移行**　本配布版は `ghostco` と `nekoshift` の両方を提供します。[移行・切り戻し](docs/migration.md) と [受信履歴の抽出](docs/export-receipts.md) を用意しました。旧版の実データとの互換性は未確認です。

## 検証と開発

```sh
python -m pip install '.[test,browser]'
python -m unittest discover -s tests -v
ruff check src tests tools
```

[本人 DM の通信](docs/lab.md) · [実モデルと Docker](docs/inference-lab.md) · [Chromium と HTTPS](docs/browser-lab.md) · [Linux の権限分離](docs/broker-lab.md) · [受け渡しの仕様](docs/team.md)

[検証ワークフロー](.github/workflows/verify.yml) は使い捨ての Ubuntu で手動実行します。リリースには別途、[受入試験とスマートフォン試行](docs/acceptance.md) の実測が必要です。公開中の `develop` は開発用で、正式リリースはまだありません。

[MIT License](LICENSE)
