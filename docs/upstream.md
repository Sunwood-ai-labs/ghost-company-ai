# 純正 Ghost Bot を手元で管理する

[v0.8.0 の82項目と検査範囲](comparison/ghost-v080.md) · [v0.7.0 時点](comparison/ghost-v070.md) · [本人 DM と管理画面の使い方](ghost-runtime.md)

このページは従来の `ghostco ghost` と `ghostco agent` の8操作を扱います。`ghostco native` から導入した環境と保存先は独立しています。

Ghost Company の管理端末から、[The Harness v0.93.0 の agent](https://github.com/EvolvingLMMs-Lab/the-harness/tree/v0.93.0/packages/agent) を別プロセスで呼び出します。入口は `ghostco ghost` と同じ機能の `ghostco agent` です。引数なしならヘルプを表示します。Mattermost の DM、Office、モデルのツールにはこの入口を登録しません。

## 導入

Python 3.11 以上を使います。コアの PyPI 配布物には Ghost Bot が含まれないため、同じリリースのソースから `packages/agent` を丸ごとコピーします。コアは **0.93.0**、拡張は **0.7.0** です。拡張側の互換範囲は `>=0.93.0,<2` ですが、この入口は両方の版を固定しています。

次は Windows PowerShell で、まだ存在しない専用フォルダーを用意する例です。事前に上記リリースを展開し、そのルートで実行してください。Ghost Company 自体は通常の環境にインストールしておきます。

```powershell
$root = Join-Path $env:LOCALAPPDATA 'ghostco-ghost-093'
if (Test-Path -LiteralPath $root) { throw '新しい専用フォルダーを指定してください' }
python -m venv $root
& "$root\Scripts\python.exe" -m pip install 'the-harness==0.93.0' 'agent-space-protocol==0.1.0'
Copy-Item -LiteralPath .\packages\agent -Destination "$root\agent" -Recurse
$env:GHOSTCO_HARNESS_VENV = $root
ghostco ghost new sora --name ソラ --style friendly
ghostco agent use sora
ghostco ghost list --json
ghostco ghost about
ghostco ghost card --identity sora
ghostco ghost memory
ghostco ghost usage --range week --json
ghostco ghost doctor
```

専用環境を activate せず、通常の Ghost Company 側から実行します。次のセッションでも `GHOSTCO_HARNESS_VENV` に同じ絶対パスを指定すると、同じ人格を使えます。Linux/macOS では専用環境の `bin/python` を使い、同じ配置にします。実機確認は Windows で行いました。

### 4人の表示名を確認する

The Harness 0.93.0 と agent 0.7.0 を入れた新しい専用環境を `GHOSTCO_HARNESS_VENV` に指定し、次のコマンドを実行します。

```powershell
ghostco ghost new rin --name リン --style friendly --json
ghostco ghost new shiori --name シオリ --style friendly --json
ghostco ghost new takumi --name タクミ --style friendly --json
ghostco ghost new mio --name ミオ --style friendly --json
ghostco ghost list --json
```

一覧の `id` と `name` がそれぞれ `rin`（リン）、`shiori`（シオリ）、`takumi`（タクミ）、`mio`（ミオ）になっていることを確認します。ここで作成するのは専用環境内のローカル人格です。Mattermost のアカウントは作成されず、既存アカウントにも紐づきません。

## 対応範囲

すべてのコマンドで末尾に `--json` を付けられます。`about` 以降の5項目は `--identity ID` で対象を指定できます。省略すると選択中の人格か、唯一の人格を使います。複数あって未選択なら `use` で選びます。

| コマンド | 動作 |
| --- | --- |
| `list` | 人格一覧と選択状態。初回は上流が default を作ることがあります。 |
| `new ID [--name 表示名] [--style スタイル]` | 専用領域に人格と鍵を作成。自発動作は off に固定します。 |
| `use ID` | 選択中の人格を変更します。 |
| `about` | 人格の詳細、セッション数、記憶件数などを表示します。 |
| `card` | 上流の `share_card` の確認用プレビューから名前と人格文を JSON で表示。ファイル出力も送信も行いません。独立した友人カード管理コマンドはこの版で確認できず、対象は Character Card V3 です。 |
| `memory` | 専用領域の記憶を JSON で表示します。 |
| `usage [--range today|week|month]` | 上流の独立コマンド `usage` からこの人格の費用と呼び出し数を表示。Ghost Company の利用額は含みません。 |
| `doctor` | 振る舞いと状態スキーマの診断。修復や更新は行いません。 |

ID は先頭が半角英数字、以後は半角英数字・ハイフン・アンダースコアで合計64文字以内です。Windows の予約デバイス名は使えません。スタイルは `default`、`professional`、`friendly`、`candid`、`efficient`、`cynical` から選べます。

## 保存場所と通信

- 専用環境直下の `ghostco-home` が作業ディレクトリ兼ホームです。`install` が HARNESS_HOME、`data` が HARNESS_DATA です。仮想環境を消すと人格・鍵・記憶も失われます。共有フォルダーやモデルの作業領域には置かず、所有者だけが読み書きできるようにしてください。記憶や人格文などの表示には私的な内容が含まれ得ます。
- 導入時のパッケージ取得は外部通信を伴います。管理時はシェルを使わず、標準入力を閉じて Python を分離モードで起動し、30秒で打ち切ります。環境変数は専用ホーム・パッケージ位置と Windows の SystemRoot から組み立てます。Bot トークン、プロキシ、API キー、親の PATH や通常の Harness 設定は引き継ぎません。
- 子プロセスでは上流の読み込み前に Python の監査フックでソケットとプロセス起動を拒否します。OS のサンドボックスや署名検証は提供しません。専用 Python、パッケージ、保存領域は信頼できるものだけを使ってください。既存データやリンクを持ち込まないでください。
- 上流の自由文入力は送信に解釈されるため、許可した引数だけを組み立てます。自由会話、送信、ホスト接続を伴う chats・queue、サーバー、外部共有、移入・移出、改名、削除、予算変更、更新、バックアップ、任意ファイル指定や実行は対象外です。

## ライセンス

[上流の MIT License](https://github.com/EvolvingLMMs-Lab/the-harness/blob/v0.93.0/LICENSE) は Copyright (c) 2026 The Harness contributors です。この連携には上流ソースを同梱していません。上流を再配布する場合は著作権表示と許諾文を保持してください。
