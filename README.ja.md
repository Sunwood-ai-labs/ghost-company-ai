![Ghost Company — 社長はひとり、社員は4人のAI。](assets/readme-header-ja.svg)

[![Checks](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/workflows/checks.yml/badge.svg?branch=develop)](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/workflows/checks.yml) [![Release](https://img.shields.io/github/v/release/Sunwood-ai-labs/ghost-company-ai?color=51469c&label=Release)](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases/latest) [![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-38798b)](https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/develop/pyproject.toml) [![MIT license](https://img.shields.io/badge/License-MIT-15705e)](https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/develop/LICENSE)

[![English](https://img.shields.io/badge/English-74778a)](README.md) [![日本語](https://img.shields.io/badge/%E6%97%A5%E6%9C%AC%E8%AA%9E-51469c)](README.ja.md)

# Ghost Company

**社長はあなた。Mattermost で4人の AI 社員に仕事を頼めます。**

調べるのはシオリ、修正案を作るのはタクミ、検査はミオ。受付のリンは、実行してよいかを本人だけの DM で確認します。部屋では案件ごとに資料を共有し、会話には要点と対象の版を残します。1対1の相談なら受付 Bot だけで始められます。

**v0.8.2**　[今回の変更点](docs/guides/v0.8.2.md) · [ダウンロード](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases/latest) · [ロードマップ](docs/roadmap.md) · [開発タスク](docs/tasks.md) · [Issue](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues) · [検証記録](docs/verification.md) · [20課題の結果](docs/controlled-results.md) · [前回の画面レビュー](docs/usability.md) · [社員の実行先を選ぶ](docs/harnesses.md) · [手順を固定した15件の試験](docs/journey-results.md) · [5人のAIが画面を見て選んだ操作と改善結果](docs/live-personas.md)

**リンの DM で相談を続けられます。** [純正環境の準備](docs/ghost-runtime.md)が済んだら、`!ghost auto` に続けて質問を書きます。同じ返信欄で、会話専用のメモや回答待ちの順番を管理できます。[相談とメモの画面](docs/guides/v0.8.0.md)

**どの版が検査に通った？**　仕様書は共有ストレージに置き、リンの本人 DM で [GitHub や Gitea の Issue・PR を案件に紐づけます](docs/repositories.ja.md)。同じ返信欄に `!repo` と送ると、当初と現在のコミットを見比べて、今の版の検査結果を確認できます。

**チャンネルの目印を選べます。** 「会社 → ヘッダー画像」で、営業部に矢印、開発部にノート PC など、[8種類の絵や手元の画像を設定](docs/guides/v0.7.0.md)できます。

<p align="center">
  <a href="assets/screens/v0.4.3/meeting.png"><img src="assets/screens/v0.4.3/meeting.png" alt="開発室で12人の説明会について、担当ごとに作業前の提案を返信"></a>
</p>

*12人が参加する説明会で、座席、投影、遠隔参加者の音声をどう確認するか。資料を読んだ3人が担当別に提案し、「会場名だけもう一度」と指名されたシオリが「若葉会議室」と返しています。* [実際の検証記録](docs/guides/v0.4.3.md)

## こもれび工房で、4部署がひとつの案件に答える

来場者24人に対して、営業部のライトは20台。開発部から最大4台を借りられても、点灯検査の開始は開場予定より後です。[5人が操作した実験](docs/department-trial.md)では、4部署が同じ返信欄に報告し、社長役が開場を見送りました。

[![開発部と運用部を兼務する人の部署切り替え。背後の入力欄には未送信の下書き](assets/screens/v0.5.0/member.png)](assets/screens/v0.5.0/member.png)

[部署の登録と切り替え](docs/departments.ja.md) · [Windowsに常設する](docs/resident.ja.md) · [社員のChromeで資料を読む](docs/browser.md)

<p>
  <a href="assets/screens/v0.5.0/readiness.png"><img src="assets/screens/v0.5.0/readiness.png" alt="時刻を再確認し、リンが開場見送りと告知保留を助言" width="340"></a>
  <a href="assets/screens/v0.5.0/menu.png"><img src="assets/screens/v0.5.0/menu.png" alt="本人のDMで調査するリンクを番号で指定" width="340"></a>
</p>

*左は修正後の時刻判断、右はリンのDMでリンク先を選ぶ例です。掲載画面は手順を固定したブラウザ試験で撮影しました。5人のAIがそれぞれ画面を見て判断した記録は[引き継ぎの実験](docs/department-trial.md)にまとめています。*

## 部屋の資料を見ながら相談する

PC は検索欄の右の **資料**、スマホ幅では **Ghost → 資料** を開きます。案件名やファイル名で探し、確認したい版を選んで **この版を相談** を押します。宛先と版が入った下書きに質問を書き足し、内容を確認して自分で送信します。選んだ版の本文は、相談相手のモデルに渡ります。

<p align="center">
  <a href="assets/screens/v0.4.0/drive-en.png"><img src="assets/screens/v0.4.0/drive-en.png" alt="英語に切り替えた共有ストレージ。案件、資料名、作成者、版を確認できる"></a>
</p>

社員の提案にある **資料を開く** で、提案時の版を読めます。更新があれば **最新版を開く** で照合し、閉じると会話に戻れます。

<p align="center">
  <a href="assets/screens/v0.4.3/cited.png"><img src="assets/screens/v0.4.3/cited.png" alt="提案に使った第1版。新しい版への案内が表示される" width="340"></a>
  <a href="assets/screens/v0.4.3/latest.png"><img src="assets/screens/v0.4.3/latest.png" alt="最新版の第2版に切り替えた同じ資料" width="340"></a>
</p>

同じ資料を更新しても旧版を開けます。部屋に参加している人が読む資料と、本人 DM の承認原文や差分は別々に保存されます。v0.3 から更新する場合は、[サーバー機能を含む Linux amd64 版のプラグインと受信プログラム](docs/drive.ja.md)を同時に更新してください。

<p align="center">
  <a href="assets/screens/v0.4.0/sidebar.png"><img src="assets/screens/v0.4.0/sidebar.png" alt="雑談、全員、開発、告知の目印。非公開の開発室には鍵も並ぶ" width="266"></a>
  <a href="assets/screens/v0.4.2/handover.png"><img src="assets/screens/v0.4.2/handover.png" alt="書式の指示なしで、会議室の予約と受付への連絡を2項目に分けて返信" width="266"></a>
  <a href="assets/screens/v0.4.2/permission.png"><img src="assets/screens/v0.4.2/permission.png" alt="開発担当の作業コピーと事前に確認する原文・実行条件を示した承認依頼。番号は非表示" width="266"></a>
</p>

左から、非公開の鍵が残る部屋一覧、引き継ぎを2項目にまとめたリンの返信、本人だけが受け取る実行承認です。許可する前に、対象の作業コピー、プログラムの原文、実行条件を確認できます。

どの画像も選ぶと原寸で開けます。使い捨ての Mattermost と Chrome で撮影しました。[会話と共有資料](docs/guides/v0.4.0.md)と[操作例とモデルの確認](docs/guides/v0.4.1.md)に撮影条件を記載しました。以下には[以前の画面試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50591245797)で、固定の応答を使った操作例も含まれます。 [返信を改善した画面と検証結果](docs/guides/v0.4.2.md)

## 表示言語を変える

検索欄の横の **会社** を開き、右上の **English** を選びます。狭い画面では **Ghost** が入口です。日本語に戻すには **日本語** を選びます。表示言語はこのブラウザに保存されます。Mattermost 本体の言語設定、過去の投稿、予定の件名、承認するコードは変わりません。

<p align="center">
  <a href="assets/screens/ja/home-owners.png"><img src="assets/screens/ja/home-owners.png" alt="会社メニュー。閉じるボタンの左で英語に切り替えられる" width="266"></a>
  <a href="assets/screens/ja/roles.png"><img src="assets/screens/ja/roles.png" alt="社長の王冠と4人のGhostの役割が分かる組織図" width="266"></a>
  <a href="assets/screens/ja/skills.png"><img src="assets/screens/ja/skills.png" alt="入力チェックを調べ、タクミの依頼文と出典を開いた画面" width="266"></a>
</p>

## 4人の Ghost

| 名前 | 担当 | 登録した部屋で頼めること |
| --- | --- | --- |
| **リン** | 受付・承認の取り次ぎ | `@リン ログインの問題を3人で調べて直して` |
| **シオリ** | 調査（Research） | `@しおり 待機時間の根拠を教えて` |
| **タクミ** | 開発（Dev） | `@タクミ タイムアウトを修正して` |
| **ミオ** | 検査（QA） | `@ミオ 現在の基準版で検査して` |

ひらがなでもカタカナでも呼べます。`!members` で担当を、`ghostco names` で初期設定を確認できます。呼び名は [4人まとめて変更](docs/office.md#呼び名を変える) できます。3人構成での修正は必ず調査と独立した検査を通ります。

## 社員ごとにモデルを選ぶ

受付のリンは Qwen で会議室の案内を読み、開発のタクミは GLM で修正案を考えます。どちらも受信側の PC で OpenCode を経由して動かせます。[設定例](examples/harnesses-opencode-local.json)では、前者を `office`、後者を `engineering` と登録しています。

リンとの本人 DM で `!models` と送ると、登録済みの接続名が分かります。リンには `!models set single office`、タクミには `!models set dev engineering` と送ってください。次の新しい会話から切り替わり、進行中のスレッドは元の接続先を使い続けます。

<p align="center">
  <a href="assets/screens/v0.4.3/models.png"><img src="assets/screens/v0.4.3/models.png" alt="リンの新規の単独依頼に適用するモデル名と、接続をまだ確認していないことを分けて表示" width="340"></a>
  <a href="assets/screens/v0.4.3/answer.png"><img src="assets/screens/v0.4.3/answer.png" alt="新しい質問にリンが受付端末で選ぶ英字の名前だけを回答" width="340"></a>
</p>

保存しただけでは接続できるかわかりません。別の質問を送ると、リンが OpenCode 経由でローカルの Qwen を使い、案内文から受付端末で選ぶ **LANTERN** と答えました。[設定手順](docs/harnesses.md) · [検証結果](docs/guides/v0.4.3.md)

### 社員ごとの接続先を確認する

`!models` で4人の接続先と、認証などの不足を確認できます。長い識別子は本人用の資料で開けます。手順を整理したい時は「準備することを二つ教えて」のように頼むと、見出しと箇条書きで返せます。

[![長い登録一覧でも4人の接続名を本文に表示し、詳細だけを本人用資料に保存](assets/screens/v0.4.2/directory.png)](assets/screens/v0.4.2/directory.png)

## 複数の担当に相談する

検索欄の横の **会社 → 本人用ツール** を開きます。リンとの DM で `!desk` と送っても操作を確認できます。新しい親投稿で `!consult ログインの待機時間を変える前に何を試す？` と送ると、2〜3人の担当が質問だけを受け取って個別に答えます。この操作ではファイルを開いたり変更したりしません。回答は本人 DM から「報告.txt」を開いて読みます。

<p align="center">
  <a href="assets/screens/ja/owner-tools.png"><img src="assets/screens/ja/owner-tools.png" alt="本人用ツールで利用量と費用を開き、元の案件に戻る手順を確認した画面" width="320"></a>
</p>

「最新の案件をDMで開く」の番号を確認し、元の依頼の返信欄で `!usage` を送ると担当別の回数とトークン数が分かります。単価を設定したときは推定額を、未設定なら不明と表示します。[新しい会社メニューと本人用ツールの撮影](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50607540517)では、検証用の Mattermost から実際のモデルに接続しました。[7つの操作と設定方法](docs/guides/v0.1.13.md)で詳しく説明しています。

## 依頼した修正を確認する

依頼の下の「返信」で進捗を読み、「この案件のDMを開く」から、リンと自分だけの承認スレッドへ進みます。「案件」からも同じ場所に戻れます。開発と検査はそれぞれ別に承認します。

<p align="center">
  <a href="assets/screens/ja/thread.png"><img src="assets/screens/ja/thread.png" alt="開発と検査の承認待ちが別々に並ぶスレッドと本人DMのボタン" width="266"></a>
  <a href="assets/screens/ja/cases.png"><img src="assets/screens/ja/cases.png" alt="完了した案件から部屋の返信と本人DMに移動できる" width="266"></a>
  <a href="assets/screens/v0.4.2/decision.png"><img src="assets/screens/v0.4.2/decision.png" alt="案件と提出版を明記し、採用を記録しても元の作業先には未反映と案内" width="266"></a>
</p>

検査に合格したら、同じ DM の返信欄に `!review` を送ります。「変更と検査-1.txt」を開いて差分と検査内容を読み、続きは `!review 2` で確認します。最終ページにある短い番号付きの操作を返信すると、その版に対して採否が記録されます。

## 使い方を選ぶ

| やりたいこと | 最初に開く場所 | 必要なもの |
| --- | --- | --- |
| 承認の前後で何が変わるか試す | [ローカルデモ](#まずは手元で試す) | Python 3.11 以上、Git |
| 検索欄で担当を選び、案件を開く | [依頼と案件](docs/guides/v0.1.7.md) | プラグインを入れられる管理者、Web ブラウザ |
| 表示言語を切り替える | [会社メニューと管理画面](docs/guides/v0.1.11.md) | ブラウザで日英を選択。承認の原文は保持 |
| 予定を立てる | [カレンダーと予定一覧](docs/guides/v0.1.10.md) · [保存と制限](docs/plans.md) | 本人の Mattermost 設定に保存。時刻は日本時間 |
| 組織図を見る、スキルから依頼を作る | [会社メニュー](docs/guides/v0.1.9.md) · [使える9件](docs/skills.md) | Web 用プラグイン。本人が確認してから送信 |
| 配色を変える、図を描く | [パステルと図の表示](docs/guides/v0.1.8.md) · [Markdown・Mermaid・SysML の投稿例](docs/diagrams.md) | Web 用プラグイン。承認対象は原文表示 |
| スマホのチャットから依頼する | [本人 DM での起動](#本人の-dm-から動かす) | Linux、Docker、専用 Bot、モデル |
| 登録したページを質問する | [ブラウザの分離と共有設定](docs/browser.md) | Chromium、個人用ページには別の OS ユーザーも必要 |
| 調査、修正、検査を順に頼む | [3人構成](#3人で修正案を作る) | 専用 Git リポジトリ、名簿、検査の定義 |
| グループで社員を呼ぶ | [CEO の指示と部屋の登録](#グループで社員に依頼する) | 3人構成、グループ DM または非公開チャンネル |
| 3人を実ユーザー名で指名する | [社員ごとのアカウント](#社員ごとのアカウントを使う) | 受付 Bot と社員 Bot 3つ、各 Bot のトークン |
| 本人 DM で Ghost Bot に相談し、PC で行動ルールを試す | [導入と操作](docs/ghost-runtime.md) · [82項目の確認範囲](docs/comparison/ghost-v080.md) | 本人 DM と運用者の保存先は別 |
| Ghost Bot の人格や記憶を確認する | [手元での管理](#ghost-bot-を管理する) | The Harness の専用環境 |
| 他のツールとの違いを知る | [Ghost Bot 82項目・M3 Code 94項目](docs/comparison.md) · [追加機能](docs/coverage.md) | v0.3.0との比較、コマンドとツールの一覧、その後の変更 |

初期状態では本人 DM だけを受け付けます。グループは管理者が登録したときだけ有効です。[開発側の自動検査](docs/guides/v0.1.12.md)では、リンへのDMと開発室での全員指名を実モデルで確認しました。別に、固定20課題のすべてで結果を照合しました。

## まずは手元で試す

Python 3.11 以上と Git を使います。デモは外部サービスに接続しません。DM、モデルの提案、承認は模擬し、固定プログラムによるファイル作成と再配送の検査を実際に行います。

```sh
git clone --branch v0.8.2 --depth 1 https://github.com/Sunwood-ai-labs/ghost-company-ai.git
cd ghost-company-ai
python3 -m venv .venv
. .venv/bin/activate
python -m pip install .
ghostco --version
ghostco demo --output ../ghostco-demo
cat ../ghostco-demo/hello.txt
```

<details>
<summary>Windows の PowerShell で試す</summary>

```powershell
git clone --branch v0.8.2 --depth 1 https://github.com/Sunwood-ai-labs/ghost-company-ai.git
Set-Location ghost-company-ai
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install .
.\.venv\Scripts\ghostco.exe --version
.\.venv\Scripts\ghostco.exe demo --output ..\ghostco-demo
Get-Content -Encoding utf8 ..\ghostco-demo\hello.txt
```
</details>

承認前はファイルが0件、承認後は `hello.txt` が1件になり、中身は「テスト」です。指定した保存先がすでに存在する場合は停止します。保存せず何度も試すときは `ghostco demo` を使ってください。

## 本人の DM から動かす

まず、[資料の保存機能が入ったプラグイン](docs/drive.ja.md)を専用の Mattermost に導入します。破棄できる Linux 環境、専用 Bot、本人のユーザー ID、ローカルの Docker Engine、Chat Completions 対応モデルを用意してください。受信プログラムから Mattermost へ接続するため、インターネットから受信するポートを開ける必要はありません。

| 設定 | 指定方法 |
| --- | --- |
| `GHOSTCO_HOME` | 台帳・設定・成果物の専用ディレクトリ。Linux は所有者のみアクセス可。新規環境の既定は `~/.ghostco` |
| `GHOSTCO_WORKSPACE` | 実行対象だけを置いた既存ディレクトリの絶対パス。保存先と重ねない |
| `MM_URL` | Mattermost の HTTPS サイト。`/api/v4` を付けない。HTTP はループバック限定 |
| `MM_OWNER_ID` | 本人のユーザー ID。表示名やメールアドレスは不可 |
| `MM_BOT_TOKEN` | 専用 Bot のトークン。対話端末なら省略して起動時に非表示入力する。サービス起動時は秘密管理から渡す |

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

本人から専用 Bot に「hello.txt に テスト と書いて」と新規 DM を送ります。本人 DM に表示された2つの「資料を開く」から、指定された版の Python 全文と実行条件を読み、意図どおりなら **その返信と同じスレッド** で承認します。ホストで `cat "$GHOSTCO_WORKSPACE/hello.txt"` を実行し、結果も照合してください。

| DM での操作 | 動作 |
| --- | --- |
| 新規の自然文 / 同じスレッドへの追記 | 依頼を開始 / 直前の会話を使って追加依頼 |
| `!approve 1a2b3c4d` | その返信欄で示された版のプログラム1件を許可。番号は例 |
| `!reject 1a2b3c4d` | 提案を拒否。別の実行には新しい承認が必要 |
| `!status` | 状態、経過時間、残りの承認期限、配送結果、記録済みの版を確認 |
| `!stop` | 停止を要求。書き込み済みの変更は残る |
| `!help` / `!members` | 使い方 / この構成で呼べる担当を表示 |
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

QA の実行には開発時とは別の承認が必要です。`!review` で検査した版の差分を開き、最終ページに表示される `!adopt`（採用）、`!decline`（見送り）、`!revise`（再修正）を短い番号ごと返信すると、[判断を1度だけ記録](docs/workflow.md#採否を記録する)できます。採用した変更は[別の作業先で確認](docs/delivery.md)できます。元のリポジトリには自動で反映しません。

差し戻しは1回、合計5工程まで。`!status` の「進捗.txt」にあるジョブ番号と、採用後は「採否の記録.txt」にある完全な提出版を使い、`ghostco review "$JOB_ID" "$PATCH_REF"` で [手元の差分と検証記録](docs/workflow.md) を読めます。元の作業ツリーへの反映、マージ、公開、本番反映は自動で行いません。

## Mattermost で担当とスキルを選ぶ

PC は検索欄の隣の「会社」、スマホ幅は上部の Ghost から[組織図とスキル](docs/guides/v0.1.9.md)を開けます。社長が決裁し、リンが受付を担当します。シオリの調査をもとにタクミが修正案を作り、ミオが別の環境で検査します。問題があれば開発へ戻します。同席者は進捗を確認できます。

「入力チェックを直す」などの[スキル](docs/skills.md)を開いて「下書きに入れる」を押すと、空の投稿欄にだけ依頼文を入れます。入力済みの文と添付ファイルを保護し、自動送信はしません。

## 自分の予定から依頼を準備する

「会社」で[カレンダーまたは予定一覧](docs/plans.md)を開きます。日・週・月・年で見る、予定を検索する、毎週の予定を翌日に移す、取り消しから戻す、といった操作ができます。登録した部屋の依頼主は、予定を開いて下書きを作れます。自分用のメモは含めず、部屋への送信は自分で行います。時刻による自動実行はありません。

<p align="center">
  <a href="assets/screens/ja/calendar.png"><img src="assets/screens/ja/calendar.png" alt="月表示で日付を選ぶとミオの予定が表示される" width="266"></a>
  <a href="assets/screens/ja/schedule.png"><img src="assets/screens/ja/schedule.png" alt="毎週の繰り返し予定を1件で表示している予定一覧" width="266"></a>
  <a href="assets/screens/ja/colors.png"><img src="assets/screens/ja/colors.png" alt="パステルを選択した5色の配色メニュー" width="266"></a>
</p>

## Mattermost の検索欄から依頼と案件を開く

管理者が [Linux amd64 用のサーバー機能付きプラグイン](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases/download/v0.8.2/ghost-company-v0.8.2.tar.gz) を有効にすると、チャンネルの先頭に4人のイラスト、会話の背景に薄い Ghost 柄が表示されます。初回の配色はクリーム色と薄紫の「パステル」です。PC では検索欄の右、スマホ幅では Ghost の「配色」から、パステル・すみれ・ミント・あんず・Mattermost標準を選べます。柄は「案内」で個別に消せます。以前に選んだ配色はそのままです。

- 「依頼」で全員か1人を選ぶと、書きかけの下書きの先頭に宛先が入ります。内容を確認して自分で送信してください。
- 「案件」はこの部屋で読み込んだ最新30スレッドまでを表示します。通知時刻を確認し、[部屋の返信や本人の DM へ移動](docs/chat-design.md)できます。
- 依頼の下の「返信」で進捗を読めます。依頼主は「この案件のDMを開く」でリンとの専用スレッドへ移動します。通知が古い場合は DM で同じ案件番号を探してください。
- 案内から担当表、承認手順、差分と検査、資料の共有設定、開発予定、最新版を開けます。背景はタブごとに消せます。
- [導入方法と個人用の拡張機能](docs/guides/v0.1.5.md) を参照してください。ネイティブのスマホアプリは対象外です。

### 図と原文を見比べる

[投稿例](docs/diagrams.md)の Markdown、Mermaid、SysML v2 の部品と接続を表示できます。「原文を表示」で記法を確認し、「図を表示」で戻ります。長い投稿は「もっと見る」で展開します。

<p align="center">
  <a href="assets/screens/ja/mermaid.png"><img src="assets/screens/ja/mermaid.png" alt="チャット本文で表示したMarkdownの表とMermaidのフローチャート" width="318"></a>
  <a href="assets/screens/ja/sysml.png"><img src="assets/screens/ja/sysml.png" alt="投稿を展開するとSysML v2の部品図と拡大操作も見える" width="318"></a>
</p>

### 資料の共有を管理する

「会社」の「設定と共有」から手順を確認します。ブラウザを管理する PC で `ghostco panel` を起動し、同じ PC で画面を開きます。右上で表示言語を変更できます。仕事用・個人用の共有には OS のユーザー分離が必要です。共有を取り消しても、送信済みの内容は取り消せません。

<p align="center">
  <a href="assets/screens/ja/panel.png"><img src="assets/screens/ja/panel.png" alt="PCの管理画面で仕事用・個人用・公開ページの共有範囲を確認"></a>
</p>

## グループで社員に依頼する

**CEO がグループで指示すると、3人の担当が順に作業します。** CEO は `MM_OWNER_ID` の本人です。専用 Bot をグループ DM または非公開チャンネルに招待してください。本人 DM と同じ環境変数を設定して部屋 ID を渡すと、現在の参加者から [設定の候補](examples/office.example.json) を作れます。

```sh
umask 077
# 作業先の外に用意した設定ディレクトリに保存する
ghostco room "$CHANNEL_ID" --output /srv/ghost-config/office.json
```

`members` の全員を確認し、次のコマンドで受け付けを開始します。候補の作成だけでは Bot は投稿しません。参加者の ID を含むファイルは公開しないでください。

```sh
ghostco serve --roster /srv/ghost-config/roster.json \
  --checks /srv/ghost-config/checks.json \
  --office /srv/ghost-config/office.json
```

| CEO の投稿例 | 担当と動作 |
| --- | --- |
| `@all ログインの待機時間を調べて、修正と検査までお願いします` | Research が根拠を確認 → Dev が修正案を作成 → QA が提出された版を検査 |
| `指示：ログイン時の不具合を直して` | `@all` と同じ3人に依頼。全員へのメンションを避けられる |
| `@Research 待機時間の根拠は？` | 許可した資料だけで調査。回答は本人 DM へ |
| `@Dev タイムアウトを直して` | 調査と QA を含む修正手順で対応 |
| `@QA 現在の基準版を検査して` | Git HEAD の専用コピーに登録した検査を実施 |
| `!members` / `!status` / `!stop` | 担当を表示 / 同じスレッドの進捗を確認 / その依頼を停止 |

グループには担当の交代、`タクミの承認待ち`、`ミオの承認待ち`、完了などが届きます。**コードと承認番号は、Bot が作った本人 DM のスレッドに届きます。** そのスレッドで Dev と QA を別々に承認してください。グループに自分で書いた内容は同席者にも見えます。

参加者の変更、部屋ごとの停止・再開、指示の別名、応答がないときの調べ方は [グループの運用ガイド](docs/office.md) にまとめています。

## 社員ごとのアカウントを使う

1. 同じ招待制の部屋に、本人・受付 Bot・Research・Dev・QA を参加させます。既存の1アカウント構成も引き続き使えます。
2. `ghostco room` で参加者を取得し、[4アカウントの例](examples/office-speakers.example.json) に沿って `speakers` を追加します。役割と**ユーザー ID** を対応させます。ID はトークンと別の値です。
3. 受付用の `MM_BOT_TOKEN` に加え、サービスの秘密管理から `GHOSTCO_RESEARCH_BOT_TOKEN`、`GHOSTCO_DEV_BOT_TOKEN`、`GHOSTCO_QA_BOT_TOKEN` を渡します。起動コマンドは上の `ghostco serve` と同じです。
4. 部屋で `!members` を送り、表示された実ユーザー名を文頭に指定します。たとえば `@shiori 待機時間の根拠を確認して` で調査だけを依頼できます。

`ghostco avatars ./ghost-avatars` は、王冠の社長 Ghost（`ceo.png`）、受付、社員のアイコン計5点を新しいフォルダーに保存します。Playwright と Chromium が必要です。[導入、画像の設定、投稿者の確認](docs/office.md#社員ごとに投稿者を分ける) を参照してください。

**社員 Bot が部屋に送るのは担当別の定型文です。** 実際の調査・修正・検査はひとつの受信プロセスが順に管理します。社員同士が自由に会話したり、互いの処理を承認したりすることはありません。

## Ghost Bot を管理する

本人 DM と運用者の管理画面を使う場合は、受信機のホームを選んで `ghostco native install` で導入し、`ghostco native check` で照合します。[初回の相談、メモ、予定、行動ルールの確認手順](docs/ghost-runtime.md)を参照してください。

### 既存の8操作を使う場合

[専用環境の導入手順](docs/upstream.md) に従い、`GHOSTCO_HARNESS_VENV` を設定します。The Harness 0.93.0 と agent 0.7.0 を使います。通常の DM やデモには不要です。

```sh
ghostco ghost --help
ghostco ghost list --json
ghostco agent about --identity shiori
```

`shiori` は作成済みの人格 ID に置き換えます。[同じ4人をローカルで作る手順](docs/upstream.md#4人の表示名を確認する) もあります。`new`、`use`、`list`、`about`、`card`、`memory`、`usage`、`doctor` の8操作を管理端末から呼び出せます。記憶やカードには個人情報が含まれ得ます。チャットで管理コマンドを実行する機能はありません。この選択は3人の社員名簿とは独立しています。

## 困ったとき

| 症状 | まず確認すること |
| --- | --- |
| 依頼に反応しない | 1対1の DM で `!help`、登録した部屋で `!members` を試し、`MM_OWNER_ID` と参加者の一致を確認。編集や再配送では開始しない |
| 社員 Bot の起動に失敗する | 全員のユーザー ID、各トークンの組み合わせ、Bot の重複・改名、全員の参加を確認。[担当を分ける手順](docs/office.md#社員ごとに投稿者を分ける) |
| 承認できない | 本人の同じスレッドで、最新の8桁の番号と期限を確認。過去の番号、他の依頼、別工程では無効 |
| `UNKNOWN` のまま | 同じスレッドで `!status`。ホスト記録と照合できるまで実行を保留。[中断時の照合](docs/isolation.md#中断後の照合) |
| Docker で書けない | イメージ、専用ディレクトリの ACL、UID 65534 の権限を確認。QA のコピーは読み取り専用 |
| 資料を読めない | `ghostco panel` で本人確認・共有設定を見直し、閲覧用スレッドで `!check`。初期状態は共有オフ |
| 担当の割り当てが保留される | 名簿の3担当、許可した操作、基準コミット、検査ファイルの場所を確認。[名簿と提出版](docs/team.md) |
| 旧設定と衝突する | 旧プロセスを停止し、保存先を明示。コピーで [移行と復元](docs/migration.md) を確認 |

## 運用上の注意

- **送信範囲**　DM は Mattermost に残り得ます。依頼、実行出力、共有を許可したページ本文は設定したモデルに渡ります。外部モデルには HTTPS と `--key-env MY_MODEL_API_KEY` のような環境変数名を使います。キーの値を設定ファイルやコマンドに書かないでください。
- **結果が不明なとき**　`UNKNOWN` は終了を確認できない状態です。同じ作業先の新規実行を保留します。元のスレッドの `!status` でホストと Docker の終了記録を照合します。自動再実行や自動巻き戻しは行いません。[実行記録と復旧](docs/isolation.md) を参照してください。
- **旧環境からの移行**　本配布版は `ghostco` と `nekoshift` の両方を提供します。[移行・切り戻し](docs/migration.md) と [受信履歴の抽出](docs/export-receipts.md) を用意しました。旧版の実データとの互換性は未確認です。

## 検証と開発

```sh
python -m pip install '.[test,browser]'
python -m pytest -q tests
node --test tests/test_*.cjs
python -m tools.check_docs --tag v0.8.2
python -m tools.check_gallery
python -m tools.check_release_screens
ruff check src tests tools
```

[本人 DM の通信](docs/lab.md) · [実モデルと Docker](docs/inference-lab.md) · [Chromium と HTTPS](docs/browser-lab.md) · [Linux の権限分離](docs/broker-lab.md) · [受け渡しの仕様](docs/team.md)

[検証ワークフロー](.github/workflows/verify.yml) は使い捨ての Ubuntu で手動実行します。個人の端末やアカウントは不要です。Chrome のタッチ入力を使う [自動検査](docs/guides/v0.1.12.md) と、元のキットの [任意調査](docs/acceptance.md) は分けて記録します。

変更は [develop](https://github.com/Sunwood-ai-labs/ghost-company-ai/commits/develop/) で公開し、[Git Flow](CONTRIBUTING.md) に沿って検証した版を `main` でタグ付けします。[すべてのリリース](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases) · [MIT License](LICENSE)
