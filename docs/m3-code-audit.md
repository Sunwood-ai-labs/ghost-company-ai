# M3 Codeの機能とGhost Companyの対応状況

> この表は調査開始時の記録です。[v0.3.0 の再調査と、その後の変更](comparison.md)で現行の判定を確認できます。

[開発タスクと判定根拠](tasks.md) · [画面ごとの差](ghost-pages.md)

> これ以降に追加された機能は [版ごとの差分](coverage.md) で確認できます。

[M3 Codeの公開版 b04a104][m-README] と [Ghost Companyの基準版 303b7b4][g-README] を比較した。両方で、自然文で依頼し、実行を承認し、変更内容を確認できる。大きな違いは、誰に何を任せられるかにある。M3 Codeでは別の会話を参照したり、モデルを選んで子に仕事を渡したりできる。Ghost Companyでは本人のDMから1件ずつ受け付け、チーム構成では調査・開発・検証の順に進める。

## 読み方

利用者の操作を74項目に整理した。相当6件、一部12件、対象外10件、未実装44件、未検証2件。関連する操作はまとめているため、コマンド数や対応率を示す集計ではない。各項目を開発要件にするかどうかは別途判断する。

- **相当** は行に示した目的を両方で達成できる仕様。**一部** は対応する操作に範囲や手順の違いがある。
- **未実装** は基準版のDM処理、CLI、関連モジュールに該当操作の入口が見当たらないもの。任意のPythonを書けば実現できる処理は数えない。
- **対象外** はクライアント固有の機能など、今回のBotとの比較から外したもの。**未検証** は利用時の結果を判断する証拠が足りないもの。

左列のリンクはM3 Codeの利用者向け文書または実装、右列のリンクはGhost Companyの実装または仕様を示す。これは固定版の静的調査で、両製品を起動しての比較試験は行っていない。[既存の検証記録][g-verification]には別コミットの実接続結果も含まれる。基準版以降の変更、提供元ごとの動作差、全OSでの再現性は判定に含めない。

## チャットとメンション

| 番号 | M3 Codeの操作・機能（原典） | 判定 | Ghost Companyで確認した範囲（根拠） |
| --- | --- | --- | --- |
| 1 | [自然文で作業を依頼][m-composer] | 相当 | 本人と専用BotのDMで受け付ける。 [router.py][g-router] |
| 2 | [同じ会話で追加依頼][m-composer] | 相当 | 直近8スレッドをメモリに保持。再起動後は新規依頼が必要。 [README.md][g-README] |
| 3 | [Markdownの入力支援とコードブロック][m-composer] | 対象外 | Markdownの入力支援はクライアント側。Python原文の照合は別機能。 [router.py][g-router] |
| 4 | [返答の引用、送信文の呼び出し、下書きの退避][m-composer] | 対象外 | 入力欄はMattermostが提供する。 [mattermost.py][g-mattermost] |
| 5 | [画像・動画・ファイルをモデルに渡す][m-composer] | 未実装 | 受信した本文から依頼を組み立てる。添付をモデルへ転送する処理はない。 [mattermost.py][g-mattermost] |
| 6 | [エージェントからの質問にファイルで回答][m-question-attachments] | 未実装 | 承認への回答は番号付きの文字列。 [router.py][g-router] |
| 7 | [実行中の指示変更や次の依頼の予約][m-composer] | 未実装 | 同時に扱う依頼は1件。別件を保留せず再送を案内する。 [README.md][g-README] |
| 8 | [過去の指示を編集し会話を巻き戻す][m-composer] | 未実装 | 停止しても書き込みは残る。 [router.py][g-router] |
| 9 | [スラッシュコマンドとスキルの呼び出し][m-composer] | 一部 | 固定の !help、!status など。追加スキルの選択はない。 [router.py][g-router] |
| 10 | [/goal で達成条件まで複数ターンを継続][m-composer] | 一部 | モデルとの反復は時間・回数制限付き。継続目標の登録はない。 [README.md][g-README] |
| 11 | [ファイルパスやスキルを本文中の参照に変換][m-mentions] | 未実装 | 本文のパスを参照オブジェクトとして解決しない。 [router.py][g-router] |
| 12 | [@で別スレッドの履歴を必要時に参照][m-composer] | 未実装 | 会話は現在のDMスレッドが単位。別会話を選ぶ参照機構はない。 [router.py][g-router] |
| 13 | [@でモデルや提供元を指名][m-composer] | 未実装 | 接続先とモデルを設定から読む。M3でもこの記法自体は現スレッドのモデルを切り替えない。 [model.py][g-model] |
| 14 | [#でPRを検索して本文に挿入][m-composer] | 未実装 | 番号をPRに解決する処理はない。 [router.py][g-router] |
| 15 | [端末の出力・差分コメント・画面注釈を本文に挿入][m-composer] | 未実装 | 構造化した参照を受け取る入力経路がない。 [mattermost.py][g-mattermost] |
| 16 | [音声で指示を入力][m-voice-input] | 対象外 | 端末の音声入力は比較に含めない。 [mattermost.py][g-mattermost] |
| 17 | [リンクから依頼文を開く][m-prompt-links] | 未実装 | 依頼文を取り込むリンクの入口がない。 [cli.py][g-cli] |

## スレッド管理と複数エージェント

| 番号 | M3 Codeの操作・機能（原典） | 判定 | Ghost Companyで確認した範囲（根拠） |
| --- | --- | --- | --- |
| 18 | [プロジェクトなしで会話を開始][m-thread-sidebar] | 一部 | 単独依頼は名簿不要。実行用の作業先は事前に指定する。 [README.md][g-README] |
| 19 | [固定・並べ替え・グループ化][m-thread-sidebar] | 対象外 | 会話一覧はMattermost側で管理する。 [mattermost.py][g-mattermost] |
| 20 | [完了整理・アーカイブ・後で再表示][m-thread-sidebar] | 未実装 | 案件の終了状態を照会できるが、整理や再通知の指示はない。 [router.py][g-router] |
| 21 | [スレッド検索・設定変更・移送][m-thread] | 未実装 | 現在の会話での操作に限る。 [router.py][g-router] |
| 22 | [親の文脈を使った並行相談と回答の取り込み][m-thread-sidebar] | 未実装 | 別件を同時に実行できない。 [README.md][g-README] |
| 23 | [提供元の変更や分岐時に会話を引き継ぐ][m-portable-handoffs] | 未実装 | 担当間で引き継ぐのは案件の記録と版。会話の移植機能はない。 [team.md][g-team] |
| 24 | [独立した複数のトップレベルスレッドを起動][m-orchestrator] | 未実装 | 1つの実行枠を共有する。 [router.py][g-router] |
| 25 | [モデルと権限を指定して子に委任][m-orchestrator]。子の権限は親の範囲内で、親の履歴は自動で引き継がない | 一部 | Research、Dev、QAの役割と操作を固定。任意の子は作れない。 [team.md][g-team] |
| 26 | [子ごとの進捗取得・キャンセル][m-orchestrator] | 一部 | !status と !stop は案件単位。子を選択できない。 [router.py][g-router] |
| 27 | [他スレッドの読取・送信・待機・割り込み][m-orchestrator] | 未実装 | 返信は受信元のチャンネルと親投稿に結び付く。 [mattermost.py][g-mattermost] |
| 28 | [複数担当の成果を次工程に渡す][m-workflows] | 相当 | 調査記録、提出差分、検証結果を参照で結ぶ。差し戻しは1回まで。 [team.md][g-team] |
| 29 | [任意の工程を定義し再起動後に途中から再開][m-workflows] | 未実装 | 最大5工程の固定手順。Labsの汎用ワークフローに対応する定義機能はない。 [workflow.md][g-workflow] |
| 30 | [時刻指定・Webhookによる起動][m-project-settings] | 未実装 | 本人のDMが起点。外部イベントの受付はない。 [mattermost.py][g-mattermost] |
| 31 | [外部エージェントにMCP経由で操作権を付与][m-outside-agents] | 未実装 | Botと管理用CLIが入口。外部向けMCPサーバーはない。 [cli.py][g-cli] |
| 32 | [ゲストに1会話を共有し質問を仲介][m-guest-links] | 未実装 | 本人とBotの1対1に制限する。 [mattermost.py][g-mattermost] |

## プロジェクト、Git、レビュー

| 番号 | M3 Codeの操作・機能（原典） | 判定 | Ghost Companyで確認した範囲（根拠） |
| --- | --- | --- | --- |
| 33 | [複数リポジトリを1プロジェクトで扱う][m-multi-repo-projects] | 未実装 | 1つのGitルートから通常ファイルを取り出す。サブモジュールは含まない。 [team.md][g-team] |
| 34 | [委任先ごとにGit worktreeを分ける][m-orchestrator] | 一部 | DevとQAに別コピーを用意する。Git worktreeや子ブランチは作らない。 [team.md][g-team] |
| 35 | [worktreeの一覧・状態・引き渡し][m-worktree] | 未実装 | 受け渡しは提出物の参照と再構成したコピーを使う。 [team.md][g-team] |
| 36 | [専用worktreeをチェックポイントに復元][m-composer] | 未実装 | 停止に自動復元は伴わない。 [README.md][g-README] |
| 37 | [変更内容を差分で確認][m-source-control] | 相当 | ジョブ番号と提出版を指定してローカルで確認する。対象は提出差分。 [review.py][g-review] |
| 38 | [ホスティングアカウント接続・複製・公開][m-source-control] | 未実装 | 既存の専用リポジトリを用意する。 [cli.py][g-cli] |
| 39 | [コミット・プッシュ・PR作成][m-source-control] | 未実装 | 提出物はローカルで確認する。公開工程はない。 [workflow.md][g-workflow] |
| 40 | [PRへの返信・レビュー・マージ][m-pullRequests] | 未実装 | QA結果の閲覧はローカルの提出版が対象。 [review.py][g-review] |
| 41 | [PRの関連付け・監視、CIログ取得・再実行][m-pullRequests] | 未実装 | 登録済みの検査をQAが実行する。外部CIとは連動しない。 [workflow.md][g-workflow] |
| 42 | [Issue管理と積み重ねたPRの追跡][m-source-control] | 未実装 | 案件と提出版は外部IssueやPRにひも付かない。 [cli.py][g-cli] |

## 権限、モデル、設定

| 番号 | M3 Codeの操作・機能（原典） | 判定 | Ghost Companyで確認した範囲（根拠） |
| --- | --- | --- | --- |
| 43 | [実行前に許否を選ぶ][m-permission-modes] | 相当 | 提示されたPython単位で承認・拒否する。承認は最長300秒。 [router.py][g-router] |
| 44 | [監督付き・編集自動承認・自動判定・全権の切り替え][m-permission-modes] | 未実装 | 通常実行は承認とコンテナによる制限を前提にする。 [isolation.md][g-isolation] |
| 45 | [管理者による権限・接続先・更新の一括制限][m-managed-policy] | 一部 | 名簿と検査項目を管理者が固定。クライアント全体の配布ポリシーはない。 [team.md][g-team] |
| 46 | [秘密情報の参照と対話的な入力要求][m-secrets] | 一部 | モデル鍵は環境変数名で指定しBotトークンは起動時に入力できる。実行中の要求機能はない。 [README.md][g-README] |
| 47 | [ローカル推論サーバーの利用][m-local-models] | 相当 | Chat Completions互換のURLとモデル名を設定する。 [model.py][g-model] |
| 48 | [ローカルサーバーの自動検出・再探索][m-README] | 未実装 | setupで接続先を手動登録する。 [cli.py][g-cli] |
| 49 | [推論ゲートウェイと予備サーバー][m-README] | 未実装 | 設定から1つの接続先を読む。 [model.py][g-model] |
| 50 | [提供元ごとのエージェント選択][m-local-models] | 未実装 | 共通のHTTPインターフェースを使用。提供元別のCLIを起動しない。 [model.py][g-model] |
| 51 | [タイトルやコミット文用のモデル指定][m-text-generation] | 未実装 | 補助文章の生成先を分ける設定はない。 [cli.py][g-cli] |
| 52 | [トークン・キャッシュ・推定費用・契約上限の表示][m-usage] | 未実装 | 主モデルの呼び出し上限はあるが、費用集計とは別の制限。 [README.md][g-README] |
| 53 | [ローカル推論の計算状況を確認][m-usage] | 未実装 | 案件状態の照会にハードウェアの統計は含まれない。 [router.py][g-router] |
| 54 | [環境の既定値とプロジェクト別の上書き][m-project-settings] | 一部 | 起動時に名簿・検査・実行環境を指定。設定を継承する画面はない。 [cli.py][g-cli] |
| 55 | [テーマと表示の調整][m-appearance] | 対象外 | DM画面の外観はクライアント側で決まる。 [mattermost.py][g-mattermost] |
| 56 | [キーボード操作の割り当て][m-keybindings] | 対象外 | DM入力画面の操作設定は比較に含めない。 [mattermost.py][g-mattermost] |

## プレビューと統合ツール

| 番号 | M3 Codeの操作・機能（原典） | 判定 | Ghost Companyで確認した範囲（根拠） |
| --- | --- | --- | --- |
| 57 | [シェルを選び履歴を参照する統合端末][m-terminal] | 未実装 | 承認済みプログラムの実行に限定。対話端末は提供しない。 [isolation.md][g-isolation] |
| 58 | [作業中の活動とツール実行を確認][m-activity-log] | 一部 | 進捗返信と状態照会がある。ツールごとの表示切替はない。 [router.py][g-router] |
| 59 | [ブラウザでページを開き内容を確認][m-preview] | 一部 | 登録ページの照合と共有を許可した本文の要約に限る。 [browser.md][g-browser] |
| 60 | [任意の遷移・クリック・スクリプト評価][m-preview] | 未実装 | DMから任意URLや操作を指定できない。 [browser.md][g-browser] |
| 61 | [表示サイズや外観の変更、操作録画][m-preview] | 未実装 | 閲覧専用の指示に録画や画面設定はない。 [browser.md][g-browser] |
| 62 | [他ブラウザのログイン状態の取り込み][m-browser-import] | 未実装 | 専用プロファイルを分離して使う。 [browser.md][g-browser] |
| 63 | [会話内でHTMLの図表やMCPアプリを表示][m-html-renders] | 未実装 | 結果の返信はテキスト。共有設定用の管理画面は別用途。 [mattermost.py][g-mattermost] |
| 64 | [iOSシミュレーター・Androidエミュレーターの表示と操作][m-devices] | 未実装 | 端末を選択して操作する入口はない。 [cli.py][g-cli] |
| 65 | [デスクトップ画面を取り込む][m-snap-shot] | 対象外 | 専用デスクトップクライアントの機能。 [mattermost.py][g-mattermost] |
| 66 | [アプリ自身の問題を調査しIssue作成を支援][m-triage] | 未実装 | 既知の問題の検索や起票に対応しない。実行記録の照合は別機能。 [router.py][g-router] |

## モバイル、遠隔接続、運用

| 番号 | M3 Codeの操作・機能（原典） | 判定 | Ghost Companyで確認した範囲（根拠） |
| --- | --- | --- | --- |
| 67 | [別端末から作業を依頼・確認][m-remote-access] | 一部 | Mattermost経由でホストに依頼する。環境のペアリングは行わない。 [README.md][g-README] |
| 68 | [SSH環境や複数マシンをリンクして作業を振り分ける][m-remote-access] | 未実装 | serveを動かすホストが実行先。遠隔環境の選択機能はない。 [cli.py][g-cli] |
| 69 | [遠隔操作の通信経路制限とエンドツーエンド暗号化][m-encrypted-remote-control] | 対象外 | M3専用の遠隔接続方式。DMはMattermostに残り得る。 [README.md][g-README] |
| 70 | [モバイルでオフライン送信を予約][m-composer] | 対象外 | 端末側の再送機能は比較に含めない。 [mattermost.py][g-mattermost] |
| 71 | [完了・失敗・承認要求の端末通知][m-mobile-notifications]。バックグラウンド通知には T3 Connect が必要 | 未検証 | DMへの返信経路はある。実端末の通知と遷移は確認していない。 [verification.md][g-verification] |
| 72 | [スマートフォンで依頼から結果確認まで操作][m-README] | 未検証 | 基準版の検証記録ではスマートフォン試行が未測定。 [verification.md][g-verification] |
| 73 | [旧版の会話を移行して継続][m-thread-migration] | 未実装 | 設定・受信済みID等を移行できるが、過去の会話を復元して継続する機能はない。 [migration.md][g-migration] |
| 74 | [クライアントの更新管理][m-updating] | 対象外 | Pythonパッケージの導入とBot運用が比較対象。 [cli.py][g-cli] |

[m-composer]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/composer.md
[g-router]: https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/303b7b43ca3397b534c76a61d3efa36d043c9fbc/src/ghostco/router.py
[g-README]: https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/303b7b43ca3397b534c76a61d3efa36d043c9fbc/README.md
[g-mattermost]: https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/303b7b43ca3397b534c76a61d3efa36d043c9fbc/src/ghostco/mattermost.py
[m-question-attachments]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/question-attachments.md
[m-mentions]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/web/src/composer-editor-mentions.ts
[g-model]: https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/303b7b43ca3397b534c76a61d3efa36d043c9fbc/src/ghostco/model.py
[m-voice-input]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/voice-input.md
[m-prompt-links]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/prompt-links.md
[g-cli]: https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/303b7b43ca3397b534c76a61d3efa36d043c9fbc/src/ghostco/cli.py
[m-thread-sidebar]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/thread-sidebar.md
[m-thread]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/thread/tools.ts
[m-portable-handoffs]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/portable-handoffs.md
[g-team]: https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/303b7b43ca3397b534c76a61d3efa36d043c9fbc/docs/team.md
[m-orchestrator]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/orchestrator/tools.ts
[m-workflows]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/workflows.md
[g-workflow]: https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/303b7b43ca3397b534c76a61d3efa36d043c9fbc/docs/workflow.md
[m-project-settings]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/project-settings.md
[m-outside-agents]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/outside-agents.md
[m-guest-links]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/guest-links.md
[m-multi-repo-projects]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/multi-repo-projects.md
[m-worktree]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/worktree/tools.ts
[m-source-control]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/source-control.md
[g-review]: https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/303b7b43ca3397b534c76a61d3efa36d043c9fbc/src/ghostco/review.py
[m-pullRequests]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/pullRequests/tools.ts
[m-permission-modes]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/permission-modes.md
[g-isolation]: https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/303b7b43ca3397b534c76a61d3efa36d043c9fbc/docs/isolation.md
[m-managed-policy]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/managed-policy.md
[m-secrets]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/secrets.md
[m-local-models]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/local-models.md
[m-README]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/README.md
[m-text-generation]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/text-generation.md
[m-usage]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/usage.md
[m-appearance]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/appearance.md
[m-keybindings]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/keybindings.md
[m-terminal]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/terminal.md
[m-activity-log]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/activity-log.md
[m-preview]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/apps/server/src/mcp/toolkits/preview/tools.ts
[g-browser]: https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/303b7b43ca3397b534c76a61d3efa36d043c9fbc/docs/browser.md
[m-browser-import]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/browser-import.md
[m-html-renders]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/html-renders.md
[m-devices]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/devices.md
[m-snap-shot]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/snap-shot.md
[m-triage]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/triage.md
[m-remote-access]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/remote-access.md
[m-encrypted-remote-control]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/encrypted-remote-control.md
[m-mobile-notifications]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/mobile-notifications.md
[g-verification]: https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/303b7b43ca3397b534c76a61d3efa36d043c9fbc/docs/verification.md
[m-thread-migration]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/thread-migration.md
[g-migration]: https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/303b7b43ca3397b534c76a61d3efa36d043c9fbc/docs/migration.md
[m-updating]: https://github.com/MiaAI-Lab/m3code/blob/b04a1049af3a1d33ac37f7da6d01d90894575278/docs/user/updating.md
