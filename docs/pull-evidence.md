# 手元のコミットと公開 PR の検査結果を照合する

マージ前の公開 PR を対象に、レビューするブランチの作業ツリーを指定すると、PR の URL、手元の HEAD の完全な SHA、成功した PR 検査のジョブ URL を返します。結果を見て、反映するかどうかは本人が決めます。コミット、push、PR 作成、承認、マージは行いません。

```sh
ghostco verify-pr "$NEW_TREE" "$PR_URL"
```

```python
from pathlib import Path
from ghostco.pull_evidence import verify

print(verify(Path.cwd(), "https://github.com/owner/repo/pull/7"))
```

例の URL を対象の PR に置き換えてください。作業先には信頼できる Git 作業ツリーのルートを使います。未追跡ファイルを含めて Git の状態がクリーンで、ブランチ上にあり、origin が `https://github.com/owner/repo.git` と完全に一致する必要があります。確認の前後にローカルの状態を読みます。`assume-unchanged` や `skip-worktree` のある作業先は、差分を見落とすおそれがあるため照合を止めます。

統合後に GitHub の検査結果から PR 番号が外れる場合があります。マージ後や対応が欠けた状態で合格とは判定しません。

## 成功と判定する条件

- PR の head と base が同じ公開リポジトリを指し、head のブランチと SHA が手元と一致する。
- 同じ SHA の GitHub Actions に対象の PR 番号と結び付いた `pull_request` 実行があり、全実行が完了して成功している。push だけの成功は対象外。
- 検査と実行の check suite ID が対応し、各実行に成功したジョブがある。リリース専用の `published` は同じ実行の `checks` が成功したときだけスキップを許容する。スキップは成功の一覧に含めない。
- 従来のコミットステータスがある場合は全項目が成功している。ステータスが 0 件のときは GitHub の集約値 `pending` を未実行の検査として数えない。

同じワークフローとイベントの重複、同じ実行の同名ジョブ、別フォーク、情報不足、外部 CI の Check Run、検査中の変更など、照合できない場合は `ValueError` で停止します。再実行の履歴が重複している場合も対象外です。PR の承認状況、マージ可否、検査内容の妥当性は判定しません。

## 通信範囲

`api.github.com` の公開 REST API に匿名 HTTPS GET を最大4回送ります。対象は PR、Actions 実行、Check Runs、コミットステータスです。トークン、環境変数のプロキシ、Cookie、リダイレクトは使いません。通信の各操作はタイムアウト8秒、応答は各400万バイトまで、一覧は各100件までです。ページの続きがある場合や API 制限時には停止します。結果は照合時点の記録です。
