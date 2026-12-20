# 共有ドライブ付きプラグインの導入

共有ドライブを使うには、既存ユーザーもサーバー同梱版への更新が必要です。従来のブラウザ版だけでは、共有ドライブの読み書きを処理できません。

## ビルドと書き出し

対象は Linux x86_64（amd64）で動く Mattermost 10.11.0 以降です。ビルドには Python 3.11 以降の仮想環境と Go 1.24.3 以降を用意します。リポジトリのルートから POSIX シェルで実行してください。

~~~sh
python -m pip install .
mkdir -p dist
(
  cd server || exit 1
  CGO_ENABLED=0 GOOS=linux GOARCH=amd64 go build -trimpath -o ../dist/ghost-drive .
) && ghostco plugin --server dist/ghost-drive --output dist/ghost-company-drive.tar.gz
~~~

`CGO_ENABLED=0` で C 言語のライブラリに依存する cgo を無効化します。cgo が必須の依存関係は使えません。この配布物のサーバーは ARM64、Windows、macOS には対応しません。

`--server` には信頼できるビルドで生成した実行ファイルを指定してください。CLI はファイルの大きさ（64 バイト以上、64 MiB 以下）と ELF ヘッダーの一部を検査します。シンボリックリンクは指定できません。署名や起動可否の検証は行いません。出力先には未使用のファイル名を指定します。

## Mattermost に反映する

1. システム管理者がシステムコンソールのプラグイン管理で `dist/ghost-company-drive.tar.gz` をアップロードします。既存の Ghost Company を更新する場合も同じプラグイン ID を使います。
2. Ghost Company を有効にし、サーバーログに起動エラーがないことを確認します。
3. Web 画面を再読み込みし、参加中の非公開チャンネルで共有ドライブにテスト用ファイルを保存して、再読み込み後に開けることを確認します。

共有ドライブが不要な場合は、従来どおりブラウザ版だけを書き出せます。

~~~sh
ghostco plugin --output dist/ghost-company-web.tar.gz
~~~
