# 採用した修正案を別の作業ツリーで確認する

本人が DM の `!review` で変更と QA 結果を読み、最終ページの `!adopt R-XXXX-XXXX` を実際の番号で返信した後、ローカルで実行します。
採用の記録だけでは Git に何も書き込みません。AI の判断や QA 合格だけでは適用できません。

## Python からの使用例

```python
from pathlib import Path
from ghostco.delivery import prepare

# home と workspace は案件を受け付けた環境の設定値を使う。
# job_id と patch_ref には「進捗.txt」と「採否の記録.txt」にある完全な値を使う。
print(prepare(home, workspace, job_id, patch_ref))
print(prepare(home, workspace, job_id, patch_ref, Path("../review-001")))
```

1 回目は読み取り専用です。戻り値は提出版、現在の HEAD、追加・更新と削除の件数を含む文字列です。
2 回目は同じ検査を繰り返し、指定先と新しい `ghostco/…` ブランチを結果に加えます。
指定先は親が存在する未作成のディレクトリにしてください。元の作業ツリー内と案件・台帳の保存先内は選べません。

元のブランチ、インデックス、作業ファイルを保ち、共有 Git 管理領域にブランチと worktree の登録を追加します。
変更は未ステージ、未コミットです。新規ファイルは Git の無視設定の影響も受けるため、結果のファイルを直接確認してください。
テスト実行、コミット、push、PR 作成、公開は行いません。

## 適用を止める条件

- 台帳の作業先、完了状態、提出履歴、最新の QA 合格、本人の採用版または保存内容のハッシュが一致しない。
- 元の Git に競合、ステージ済みの変更、未保存の差分、未追跡ファイル、検査を省略するインデックス設定がある。
- 現在の HEAD から TeamCase と同じ条件で取得したファイル名・内容が基準版と異なる、または追加先が既存ファイルと競合する。
- リンク、サブモジュール、外部フィルター、設定の読み込み指定など、安全に扱えない構成がある。

基準版に記録したコミット ID と HEAD の一致も必須です。同じ内容の別コミットも停止します。過去に作られたコミット ID のない案は閲覧できますが、自動的には適用できません。
ローカル台帳と Git 自体は信頼できる環境で使い、実行中の並行編集は避けてください。
Git フック、fsmonitor、リモート通信を無効にし、ユーザーとシステムの Git 設定を読みません。
失敗時は `ValueError` になります。作成開始後の I/O 障害などでは新しいディレクトリや登録が残る可能性があるため、再実行前に指定先と `git worktree list` を確認してください。

## 端末で確認してから反映する

```sh
ghostco prepare-delivery "$JOB" "$PATCH" --workspace "$REPO"
ghostco prepare-delivery "$JOB" "$PATCH" --workspace "$REPO" --destination "$NEW_TREE"
git -C "$NEW_TREE" status --short
```

採用した案件の本人 DM で `!status` を送り、**進捗.txt** から `JOB` を取得します。`PATCH` には **採否の記録.txt** の完全な提出版参照（`P` で始まる値）を使います。採否の短い番号は使えません。
`REPO` は登録済みの作業先、`NEW_TREE` は新規フォルダーです。公開後は[公開 PR と CI の照合](pull-evidence.md)で同じコミットか確認できます。
