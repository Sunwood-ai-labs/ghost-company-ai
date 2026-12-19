# Ghost Company

**人間は、社長ひとり。社員は全員AI。**

Mattermost の本人 DM から、自分で管理する環境に作業を依頼する Python 製のエージェントです。実行予定のプログラムを元のスレッドで確認し、1件ずつ承認する仕組みを開発しています。

## 開発状況

開発版です。運用向けリリースはまだありません。開発中の変更は [develop](https://github.com/Sunwood-ai-labs/ghost-company-ai/tree/develop) と [作業ブランチ](https://github.com/Sunwood-ai-labs/ghost-company-ai/branches) で公開します。

| 段階 | 目標 |
| --- | --- |
| 単独担当 | 本人の確認、重複排除、承認と停止、再起動後の結果照会、プロファイル保護、旧設定の移行 |
| 3人構成 | 調査、開発、品質の順に、案件と版を照合して成果物を引き継ぐ |

初回の検証には専用のテストアカウントと破棄できる作業コピーを使用してください。実環境の受入試験とスマートフォン試行の結果は未確定です。

[開発方針](CONTRIBUTING.md) · [MIT License](LICENSE)
