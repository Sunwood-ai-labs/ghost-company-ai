# Mattermost で試した業務と検証範囲

[タスク表](tasks.md) · [シナリオと端末条件](roadmap.md) · [修正と再試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/46)

一つのケースで指定した操作と結果を確認してから、その行を完了とします。ジョブ全体が失敗していても、成功した操作と失敗した操作を分けて記録します。使い捨ての Mattermost 10.11 と Chrome を使い、検証者が同じ手順で再現できるようにしています。参加者の感想、実端末の通知、外部モデルの性能の評価は含みません。

シナリオと課題は次の組み合わせで確認できます。

- [真奈・社長](personas/ceo.md) · [#41](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/41)
- [ハル・新入社員](personas/newcomer.md) · [#42](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/42)
- [遥・開発責任者](personas/lead.md) · [#43](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/43)
- [奏・運用担当](personas/ops.md) · [#44](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/44)
- [葵・キーボード利用者](personas/access.md) · [#45](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/45)

| ケース | 結果の根拠 | 実際に確認した内容 |
| --- | --- | --- |
| CE-01〜03 | [初回の社長の操作](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50619026613/job/156192217991) | 390×844。本人が開発と検査を別々に許可し、複数指名をやり直し、別スレッドへの誤送信と前の承認の再利用を拒否した。モデルの提案は固定、実行はDocker。 |
| NE-01〜03 | [タブレット幅での再試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50621386074/job/156199619459) | 英語表示で担当とスキルを探し、閉じた会話から進捗を開いて戻り、同席者用の表示を確認した。事例の投稿は試験用。 |
| OP-01〜03 | [予定と下書き](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50621386074/job/156199619459)・[共有撤回](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50619026613/job/156192217991) | 取消と復元、別室への入力と元の下書き保護を確認。案内の発見と、管理画面で撤回してから旧・新DMで拒否されることは別セッションで確認した。 |
| LD-02・03 | [開発責任者の操作](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50621386074/job/156199619459) | 案件を識別後、差分2ページを調べ、旧版を拒否。採用記録を保持し別のGit作業先へ展開した。最初に最新案件を出すLD-01では問題が残った。 |
| AX-01・02 | [200%表示と強制カラー](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50621386074/job/156199619459) | キーだけで会社メニューを往復し、言語と配色を切り替えて再読み込みした。AX-03では図と原文を往復した後、別投稿の構文エラーにフォーカスできなかった。 |
| DRIVE | [共有ストレージのサーバー試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50621241350/job/156199169606) | 2人で同じ資料を更新。古い版からの書き込みを拒否し、プラグイン再起動後に2版と分割保存したデータを照合。退室者の一覧、旧版取得、追加を拒否した。画面操作は別項目で追跡する。 |

初回に歓迎パネルで止まった箇所は[操作直前の画面](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50619917740/job/156194980827)を検証用に記録し、案内を閉じる操作を追加しました。[その後の試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50620729462/job/156197555105)で確認した誤判定は、スレッドの親投稿の識別方法、Mermaidの矢印の構造、承認番号を含む要素のマスクを修正して再確認しました。画面の原本は暗号化し、操作に使った識別子を公開しません。
