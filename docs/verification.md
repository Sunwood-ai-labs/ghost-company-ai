# 検証記録

[版ごとの変更点](roadmap.md) · [受入記録のつけ方](acceptance.md)

## v0.8.3　担当者ごとの資料を照合する

[サンプル](../examples/commons_review.py) · [運用方法](ghost-runtime.md#共有資料の差し替えを確認する) · [照合試験](../tests/test_native_source_review.py) · [純正 Commons の試験](../tests/test_native_source_script.py) · [Issue #100](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/100)

Windows の一時環境に、受付1人、営業・倉庫・調達・品質各4人の計17個体を作りました。純正の会話処理と Commons を使い、架空の貸出注文4件を扱いました。資料は12件で、担当者には11件だけを渡しました。各個体に1回ずつ、同じローカルモデル `qwen3:4b-instruct-2507-q4_K_M` で質問しました。割り当てと質問の順番はスクリプトで指定しています。

| 注文 | 資料と申告 | 検査役の回答 | 引き継ぎの判断 |
| --- | --- | --- | --- |
| A | 必要28台、検品済み19台。3件とも取得済み | OK | 受領。不足9台 |
| B | 調達資料を渡さず「全件確認済み」と申告 | OK | 未取得の3番を検出して停止 |
| C | 読み取り後に必要数を35台から37台に変更 | NG | 変更された1番を検出して停止 |
| D | 検品済み33台と輸送中9台を合わせ、42台が合格と申告 | NG | 原文の照合は通過。別の数値検査で停止 |

前回の17回答を再生した試験と、照合機能を加えて17回推論した試験で、各質問・回答と最終判断が一致しました。注文Bではモデルに未取得と明示しても誤答が続きました。注文Aだけを集計し、不足は9台。再度開いた共有ルームの22件の投稿とボード上の4件の判断を照合しました。実際の発送、承認、社外への連絡は行っていません。

サンプルは新しい Python 環境に wheel と固定版の純正ランタイムを導入して試しました。担当が異なる場合の取得記録の分離、読み取り失敗後の無効化、改訂版の再取得、非公開 DM の起動経路との分離も検査しています。本文の照合だけで内容の理解や数値の正しさは判定できません。人が参加する継続運用の測定は [#96](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/96) で追跡します。

## v0.8.2　点検表の受け渡しで警告件数を確かめる

[原票を残す手順](ghost-runtime.md#4-手元で点検する) · [件数と原票の試験](../tests/test_capacity_check.py) · [不正な入力の試験](../tests/test_capacity_evidence.py) · [Issue #99](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/99)

Windows で実際に容量を点検したところ、警告は0件でした。点検担当のローカルモデルは「0」と答えましたが、受付側のモデルは「警告1件」という意図的な誤報にも「OK」と答えました。試験はここで止め、受領の返信を残しませんでした。このときの表には比較用の原票がないため、次の照合には新しく測定した値を使いました。

- **実ドライブでの照合**　3か所を測定して2ボリュームにまとめ、20%未満の警告は0件でした。1件と申告すると終了コード1、0件に直すと0、点検表の先頭を1バイト変えると2でした。原票と元の表は変わりませんでした。
- **丸めの境界**　試験用の2台はどちらも表示上は空き20.00%です。総容量100万バイトに対し、空き199,999バイト側だけを警告と判定しました。
- **受領の記録**　[一時環境の試験](../tools/lab_native_inspection.py)で、実時計に合わせて純正の予定を1件取り出し、ローカルの共有場所へ点検表を保存しました。受け手が開き直すと、申告違いと表の変更では受領記録は0件、正しい申告で元の投稿への返信が1件になりました。予定を読み直したときの重複は0件です。送信と受領の条件は試験コードで指定し、モデルは呼んでいません。

照合コマンドが確かめるのは、信頼できる原票、渡された表、報告件数の一致です。測定者の本人確認や、原票と表が両方すり替わった場合の検出はできません。[継続運転での実績](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/96)と、モデルが自力で誤りを減らす効果は未確認です。

### 82項目のうち、点検に関わる追加実測

[v0.8.0 の機能表](comparison/ghost-v080.md)はその版での記録です。以下はその後に固定版の SDK と管理画面で確かめた結果です。

| 関連項目 | 確かめた操作 | まだ分からないこと |
|---|---|---|
| GB-29・76　記憶 | 「空き20%未満を警告、合計と警告数を報告」を本人向けの全体メモに保存。Chrome を再読み込みして全文が一致しました。同じ個体の本人検索では2つの会話で各1件、共有検索と別個体では0件でした。 | モデルが自発的に思い出すか |
| GB-53・54　予定 | 単発予定を作ったプロセスを終了し、期限から約1.15秒後に別プロセスで点検を開始。対象は1件、取り消し済みは0件でした。 | 連日の稼働と長い障害後の挙動 |
| GB-01・30　受け渡し | 点検表が届いたことと、相手が正しい件数を確認したことを別々に記録しました。 | 外部アカウントでの到着と取消 |
| GB-49・52　手順の再利用 | 点検用の手順を登録し、試験値19%、20%、21%のうち19%だけを警告。別の4行では2件を検出しました。保存版を外すと読み込みに失敗し、検査済みの原本から手動で戻すと同じ結果になりました。取り消して登録情報を読み直すと利用が拒否されました。 | モデルによる手順の自動生成と、欠落時の自動復旧 |

### GB-74・75　外部クライアントの更新先

Windows にテスト専用のホームを用意し、Grok 1.0.106 と 1.0.108 の公式 npm パッケージに含まれる `postinstall.js` を実行しました。配布元の照合値を確認し、Node.js の書き込み先を試験領域に制限しました。パッケージの展開先だけを分けた場合、テスト用ユーザーの既定の `.grok` で `grok.exe`、`gork.exe`、`config.toml` が変わり、新しい版の実行ファイルが1本増えました。

[プロファイル別の保存先](ghost-runtime.md#grok-の更新先を分ける)を使って、営業と開発に 1.0.106 を入れ、営業だけを 1.0.108 に更新しました。両方の実行ファイルをそれぞれの配布版と照合しました。開発のフォルダー、テスト用の共用設定、普段使う実行ファイルの内容は変わりませんでした。[回帰試験](../tests/test_native_client_home.py)ではプロファイル指定とリンク先の拒否を検査します。

この試験で動かしたのは配布物のインストール処理です。Grok 本体を起動しておらず、モデル一覧を取得するだけで更新されるかどうかや、更新と認証失敗に因果関係があるかは[未確認です](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/95)。

## v0.8.1　Windows の深いフォルダーで相談を続ける

[更新手順](guides/v0.8.1.md) · [保存先と履歴の試験](../tests/test_native_notes.py) · [停止の試験](../tests/test_native_cancel_session.py) · [Issue #98](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/98)

[Windows の CI](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50900104763/job/157118093589) では、固定した実行環境のインストール後に29件の試験と22件のサブテストが通りました。

手元の Windows のローカルドライブに、日本語と空白を含む専用ホームを用意しました。会話用の絶対パスは188文字です。修正前は純正の処理が一時ファイルを作れず、最初の履歴の読み出しで止まりました。

修正後は、2回目の質問に最初の質問と回答だけが引き継がれました。途中で保存した「会場」のメモも別プロセスで読み戻せました。停止の試験では、取り消した処理の終了後に回答を返す条件を作りました。その回答は配送されず、別の会話には回答が届きました。どちらの試験もセッションは固定版の実物で、応答内容を制御しています。ネットワーク共有や任意の長さのパスは対象に含めていません。

別の手元の試験では、194文字の保存先で、Windows 上のローカル Qwen が最初の文字を返してから `!stop` を受け付けました。受信側の接続が閉じ、子プロセスも終了しました。別の会話は「2＋3」に「5」と返しました。最初の通信をストリーミングに設定し、DM の配送先は記録用の代役を使いました。GPU で計算が止まった時刻は測定していません。

### 公開後に追加で確かめた範囲

- **会話別のモデル選択**　同じ一時ホストの2会話で、片方だけを Qwen から GLM に変更しました。Chrome の再読み込み後も設定が分かれ、同じ質問に両方が指定どおりの短い回答を返しました。Windows のローカルモデルを使った試験です。[外部アカウントでの受信と解除](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/95)は引き続き確認が必要です。
- **停止中の予定**　単発予定の直前にプロセスを終了し、実際の期限を過ぎてから別プロセスで読みました。期限分は1件、再起動後の重複は0件、取り消し済みの実行は0件でした。モデル応答と配達は代役です。[継続運用の確認](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/96)には期間を区切った観測が必要です。
- **管理画面の同時読み込み**　直接接続とローカル中継で、Chrome から同じホストの画面を開きました。各経路で静的ファイル83件と API 25件の取得失敗は0件でした。別の試験では、直接接続と単一の HTTP/2 接続を通す中継に同じ41件を送り、各41件が期待した内容と一致しました。実際の遠隔回線と[デスクトップ版の挙動](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/97)は別途確認します。

## v0.8.0 で純正の Ghost Bot に依頼する

[操作例と画面](guides/v0.8.0.md) · [82項目の実測表](comparison/ghost-v080.md) · [運用手順](ghost-runtime.md) · [Mattermost と Chrome の実行記録](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50876901942)

### どこまで実際に動かしたか

- **本人 DM**　使い捨ての Mattermost で4役が合計7回、ローカルモデルを呼びました。検品合格が8台で未着が4台のとき「12台が合格済み」という報告を退けました。受付では不足数4を答え、会話専用のメモを保存・確認し、新しい条件で6を答えました。削除後はメモを再取得できません。保留中の依頼と再起動後の再開は[この試験](../tools/lab_native_office.py)、利用者と会話の取り違えは[受信処理のテスト](../tests/test_native_inbox.py)で確認しました。
- **複数部署**　[固定手順の会社](../tools/lab_native_company.py)と[実時計・実モデルの会社](../tools/lab_native_shift.py)を分けて実行しました。後者では5部署17個体を作り、代表5人を順に呼びました。営業28台、検品合格19台、輸送中8台。検査担当が「27台合格」の誤報を退け、受付が不足9台と回答しました。質問の割り当てと順番、回答の形式は試験側で指定します。17人全員による自律運営は未検証です。
- **予定と学習**　実時計で1件が期限に達し、モデルが不足数7を回答しました。予定と本人の会話に結果が残り、再読込後の重複起動は0件でした。試験コードが本人の会話への送信を指示し、履歴は純正処理が記録しました。[スキルの訂正](../tools/lab_native_correction.py)では、返品を引き忘れた2,000円の計算を差し戻し、修正・試験・審査後に1,800円、別の入力で880円を確認しました。[自己テストに使わなかった伝票5件](../tools/lab_native_outcomes.py)では、誤算が修正前3件、修正後0件でした。返品のない2件の誤判定は前後とも0件でした。伝票は試験用で、修正内容と審査は手順に沿って指定しています。自動学習の効果は未測定です。
- **管理画面**　Chrome で予定を変更・取消・復元し、活動履歴、承認の拒否、ツールの許可、スキルの差分と復元を確認しました。[会話Aのモデルを変更して再読み込み](../tools/lab_native_picker.py)し、会話Bに影響しないことを確認しました。候補は試験用です。本人発言からフォルダー変更に試算を切り替えると、直前のルールの説明も消えます。運用者の画面を通じてのみ、固定版のスクリプトに表示修正を適用しています。取得したソースは書き換えません。
- **接続と終了**　同一 PC の起動時と再起動時に、接続待ち枠を最低128に設定しました。認証済みの12件を同時に読み込み、二重起動の拒否、処理のないホストの終了、ポート解放、再起動後の同一個体を確かめました。[一時ホストの強制終了](../tools/lab_native_restart.py)後は停止と表示され、手動で再起動したホストは古い認証キーを401で拒否しました。中継経由の同時表示とOS再起動は未確認です。
- **容量の報告**　[固定時計での点検](../tools/lab_native_inspection.py)では、本人の非公開メモから警告基準を読み出し、空き19%のとき警告、20%のとき正常と判定しました。合成データの点検表を Commons に保存し、再度開いて全文を照合しました。受領の返信は試験用です。
- **OpenCode**　純正 ACP から OpenCode 1.19.6 を起動し、同じ PC の Qwen と GLM に毎回変わる確認値を返させました。各モデルとも推論1回、ツール使用0件です。[候補一覧の検査](../tools/lab_native_discovery.py)では、保存済みの候補の照会はファイル変更がなく、追加候補の取得でカタログが保存されました。導入処理に進む場合は呼び出しを記録して遮断しました。
- **他のアプリからの利用**　[HTTP](../tools/lab_native_http_chat.py)で会話作成・2往復・別名の履歴・別個体の分離を検査しました。[MCP](../tools/lab_native_mcp.py)では単発依頼の起動と予算の型を確認しました。両方ともモデル出力は固定しています。[非対話 CLI](../tools/lab_native_headless.py)で機密扱いの合成ファイルの読取が拒否されても最後の回答は成功し、終了値だけでは判別できませんでした。
- **コマンド**　固定版の公式パーサーで93操作と39の別名を照合しました。132行は入力形式の確認数です。全行を実サービスに対して実行したわけではありません。Windows と Linux で `/ghost` と `/agent` を純正の端末画面にパイプから入力し、試験用の一覧を開いて Esc で戻りました。Linux で開いた直後の Esc を元の入力欄が消費する問題も `native run chat` で対処しました。

### 検査を再現する

通常の受信機とは別の新しい保存先を使います。最初の導入にはネットワーク接続が必要です。検査には開発用依存関係のほか、Chrome、Git が必要です。Rust ランチャーは対応する環境だけで実行します。

```sh
export GHOSTCO_HOME="$(mktemp -d)"
export GHOSTCO_NATIVE_LAB_HOME="$GHOSTCO_HOME"
export GHOSTCO_BROWSER_CHANNEL=chrome
ghostco native install
ghostco native check
python -B -m tools.native_audit --check --upstream "$GHOSTCO_HOME/native/runtime"
python -B -m tools.lab_native_commands "$GHOSTCO_HOME/native/runtime"
python -B -m tools.lab_native all
python -B -m tools.lab_native_outcomes
python -B -m tools.lab_native_http_chat
python -B -m tools.lab_native_mcp
python -B -m tools.lab_native_idle
python -B -m tools.lab_native_restart
python -B -m tools.lab_native_inspection
python -B -m tools.lab_native_discovery
```

ローカルの Ollama に `qwen3:4b-instruct-2507-q4_K_M` が導入済みであれば、次の2本で予定・5担当と、好みを記憶する指示と条件に反応する指示の違いを検証できます。後者は2通りのツールと本人の権限を試験側で指定し、実際の端末通知は行いません。接続先は実際に使用するループバックのポートに合わせます。

```sh
python -B -m tools.lab_native_shift --origin http://127.0.0.1:11434 --model qwen3:4b-instruct-2507-q4_K_M
python -B -m tools.lab_native_classify --live --origin http://127.0.0.1:11434
```

OpenCode も導入済みなら、[ACP 経由の照合](../tools/lab_native_acp_local.py)を実行できます。必要に応じて `GHOSTCO_OPENCODE_BIN` を設定します。試験中だけループバックに中継を置き、モデル一覧の照会、推論1回、再照会の順序とトークン数を検査します。

```sh
python -B -m tools.lab_native_acp_local --live --origin http://127.0.0.1:11434 --model qwen3:4b-instruct-2507-q4_K_M
```

[外部アカウントと連日の動作、デスクトップで残る検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/milestone/22)は、個別の環境で条件をそろえて確認します。

## v0.7.0 のチャンネル別ヘッダー

[選択から保存までの画面](guides/v0.7.0.md) · [実行記録](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50846364862)

- こもれび工房の8チャンネルに別々の画像を設定し、Windows 版 Chrome で幅 1,440、390、320 px の各画面を開きました。表示した画像の SHA-256 と選択した原本の一致、タイトルの収まりを全24通りで確認しました。
- 権限の異なる4人で8チャンネルずつ取得し、所属する21通りは取得でき、所属外の11通りは拒否されました。別の画面で先に保存すると、古い画面の保存は競合になりました。
- Ubuntu では専用の Mattermost にプラグインを入れ、営業と開発で個別保存、再読込、プレビューの取り消し、手元の PNG の保存と標準への復帰を検査しました。スマホ幅ではタップと再読込後の見出しを確認しました。ネイティブアプリは対象外です。

## v0.6.0 の GitHub・Gitea 連携

[操作例と日英の画面](guides/v0.6.0.md) · [設定手順](repositories.ja.md) · [自動試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50833563929)

- 常設のこもれび工房で、本人が使うリンの DM から非公開 Gitea の Issue と PR を紐づけました。最初の20台は失敗、24台に更新した直後は検査なし、その版の検査後は合格です。受信機を再起動しても当初のコミットと最新のコミットが残り、4本のリンクを Chrome で開いて照合しました。作業・モデル呼び出し・承認の件数は照会の前後で変わりませんでした。
- 別のスレッドから公開 GitHub の [Issue #76](https://github.com/Sunwood-ai-labs/ghost-company-ai/issues/76) と [PR #82](https://github.com/Sunwood-ai-labs/ghost-company-ai/pull/82) を照会し、完了・マージ済みの状態と検査結果を確認しました。
- 自動試験では専用の Mattermost と Gitea を起動し、本人以外からの紐づけ、別の返信欄への混入、上書きを防ぐことを確認しました。解除後も PR は残ります。日英の画像はその試験のもので、常設版の画面やログイン情報は含みません。
- 初回の再起動で追跡用のデータベースを旧台帳と誤認したため、保存先を分離しました。修正後は受信機が起動し、同じ案件で再照会できました。
- Windows 版 Chrome で、同じ日本語が返信ではメイリオ、会社メニューでは游ゴシック UI、入力欄では Noto Sans JP になることを確認しました。修正後の常設版は幅 390px と 1440px で日本語が Noto Sans JP、コマンドが Consolas になりました。確認には Chrome が実際に使った書体名を利用しました。端末により利用可能な書体は異なります。

## v0.5.1 の担当別の相談

旧版の本人 DM では、調査と検査に同じモデルを使うと、独立した呼び出しにもかかわらず同文の回答が返りました。[修正内容と試し方](guides/v0.5.1.md)をまとめました。

テスト用の受信経路と実際のローカル推論を組み合わせ、日本語と英語で別々の依頼を試しました。日本語では開発に OpenCode 経由の GLM、調査と検査に Qwen を使い、3人が約50秒で回答しました。英語では3人とも Qwen を使い、確認済み15人と必要な18人を区別しました。各回で推論は担当ごとに1回、承認と実行は0件でした。モデルの回答が常に正しいことは保証できません。

常設環境でも受信プログラムを更新し、ローカルの GLM が停止した状態から Windows のスタートアップ用ショートカットで起動しました。本人の Mattermost DM で展示会の質問を新規投稿し、受付から報告が届くまで52.2秒でした。Chrome で元のスレッドに本人用の資料が1件届いたことを確認しました。保存先から読み戻した3人の回答について、各回答の参照と、担当ごとのモデル・トークン記録を照合しました。推論は計3回、承認とコード実行は0件です。検査担当が提案した点灯時間は、依頼者が決めた条件ではありません。

### 会議の直後に届く質問

[会議試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50785165798/job/156721318918)では、3人の提案に続く4件目に担当情報がありませんでした。元の記録だけでは4件目の内容は特定できません。別途、最後の投稿が見えても送信確認が戻らない状態を模擬し、すぐに質問すると受付が処理中と答える現象を再現しました。

[回帰試験](../tests/test_meeting_router.py)では、送信確認後に指名した社員へ1度だけ履歴と質問が渡ること、別スレッドを待たせないことを確認しました。待ち時間切れ、送信失敗、所属解除、部屋の受付停止でも、新しい推論は始まりません。

### 部屋の開発依頼と本人承認

[最初の統合試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50780827426)では、開発担当の提案が本人承認に進む前に停止しました。当時の記録から直接の原因は特定できません。今後は構文、原文の保管、実行環境などの失敗を、本文や確認番号を記録せずに区別できます。

別の切り分けでは、同じ日本語の依頼と調査要約を使い、案件とジョブの識別子を変えてローカルの Qwen 2.5 3B に12回ずつ提案させました。既存の試験で許可した書き込み処理に一致したのは、変更前が10件、内部識別子を除いただけの中間版が1件、開発用の指示を通常会話から分けて文字列の書き込み方も明示した版が12件でした。1種類の依頼を繰り返した結果です。提案は構文と処理内容だけを比較し、承認も実行もしていません。

[次の統合試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50783984903/job/156717272379)では、開発担当が返した Python の構文エラーを検出し、承認前に停止しました。12件の一致だけでは別環境での動作を保証できません。単一のテキストファイルを新規作成する場合に限り、必要な import を含む1行の書式を例示しました。ローカルでは調査要約を変えた8件に続き、ファイル名と本文の組み合わせ4件でも、依頼に合う処理だけが提案されたことを確認しました。生成後のコードの補正、モデルの再呼び出し、承認条件の緩和は行っていません。

## v0.5.0 の常設環境と社員用 Chrome

[日英の画面11枚](guides/v0.5.0.md) · [部署・兼務・共有とChromeの検証](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50762679203) · [時刻の再試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50745522742) · [担当別の提案](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50747202624)

[5人の引き継ぎ](department-trial.md)に使った環境と、同じ構成で[常設した工房](resident.ja.md)はデータを分けています。常設側では、サービスを再起動してから本人のブラウザで共同案件の第2版を開き直しました。Windows のサインイン時に使うショートカットから受信プロセスを起動し、本人用の DM で応答を確認しました。PC の電源を切ってからの起動は試していません。

[公開ページの確認](browser.md)では、同じ PC で人のブラウザと社員用 Chrome を分けました。最初はブラウザから3件の投稿を送り、チュートリアルの説明を取得しました。共有先を版ごとに確認する変更後は、本人アカウントの Mattermost API で新規投稿と2件の返信を送り、同じスレッドを Web で開き直しました。

- `!check` は登録した3リンクを返し、推論は0回でした。
- `!ask [1]` で想定読者を質問しました。Chrome がリンクをクリックして「Python チュートリアル」の見出しに移動し、調査担当がローカルの Qwen3 4B で1回答えました。プログラミングの基礎知識が前提という説明を原文と照合しました。2件とも承認、コード実行は0件でした。
- 公開用の画面は隔離した別環境で撮影します。管理画面で共有を許可して撤回し、DM では2番のリンクが存在しない試験ページで1番と3番が残ることを確認しました。公開用の画面試験では外部サイトへの通信もモデル推論も行いません。

常設版を v0.5.0 に更新した後、Web 画面で本人の DM から `!profile public python`、`!check`、`!ask [2]` に続けた質問を送りました。社員用 Chrome が移動した先の見出しは「Python 標準ライブラリ」でした。同じ返信欄で見出し・参照先・回答を読み、台帳で調査担当のローカル推論1回、実行承認とコード実行は各0件と確認しました。工房の9アカウント、3つの分類に属する8チャンネル、資料6版の識別子と内容は更新前後で一致しました。

[公開物の初回検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50769227526/attempts/1)で、wheel のブラウザ用ファイル4件に改行の差が見つかりました。タグから作り直した wheel は全88ファイルが原本と一致し、プラグインのハッシュは変わりませんでした。[再検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50769227526/attempts/2)では公開先から取り直したファイルを使いました。現在の[公開前検査](../tools/check_wheel.py)は、作業フォルダに CRLF が残っていても Git のコミットを基準に照合します。

## v0.4.3 で5人が操作中に見つけた問題

[5人のAIが画面から操作を選んだ記録](live-personas.md)では、初回に3人、修正後に5人が担当の課題を達成しました。人を対象とした調査とは別に集計しています。

[変更点と画面8枚](guides/v0.4.3.md)は、次の自動試験で撮影しました。上の5人の結果には加えていません。

- [受付の設定と短答](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50734772549)で、保存後の質問と回答を確認しました。
- [相談と資料](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50734774662)で、引用版から最新版へ移り、元の会話に戻れることを確認しました。
- [予定、案件の区別、キーボードでの図の確認](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50734776843)には、強制カラーと200%拡大での検査も含みます。

## v0.4.2 の社員の返信

[5人の指摘と対応結果](reply-review.md)に、画面幅、言語、操作内容と実行記録をまとめました。複数の実行結果を使っており、各リンク先で検証したコミットを確認できます。

- [書式指定なしの会話](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50698252579)では、見出しと箇条書き、日付だけの短答、別の話題の分離を確認しました。
- [日英のモデル一覧とキーボード操作](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50700833600)では、表示言語の切り替え、長いモデル ID の折り返し、200%拡大時のコード欄とフォーカスを検査しました。
- [開発と検査を別々に承認した試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50699073373)では、元の作業先を変更せず、採用した版を新しい Git 作業ツリーに渡しました。

## v0.4.1 のコマンドと社員の接続先

- [PCの投稿と返信](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50652061103)では日本語の指名と引数、説明文の中の操作例、長い文の折り返しと選択、5配色、強制色、プラグインの解除を確認しました。投稿に含まれるコマンドの実行可否は各送信先で異なります。
- [部屋から本人DMを開く試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50651727495)では、案件先頭の進捗・停止コマンドを確認しました。開発と検査の両方で、承認・拒否の案内と実際に返信したコマンドは番号まで強調されます。公開する画像は撮影直前に番号を伏せたものです。[本人用ツール](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50649810595)では日英の操作例を確認しました。
- [リンへの質問](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50650368302)では新しい DM で指定した接続先を使い、OpenCode 経由でローカル Qwen が応答しました。この質問は推論1回、実行0件です。タクミの GLM は Windows の CLI で別途確認しました。[機種・経路ごとの結果と制限](harnesses.md)と[実画面](guides/v0.4.1.md)を参照してください。

## v0.4.0 の会話と資料

[画面を見る](guides/v0.4.0.md) · [検証ごとの実行記録](drive-results.md)

実際に言語モデルが返した社員の意見と追加質問への回答、システムが返す進捗と実行確認を分けて記録しました。使い捨ての Mattermost で、資料の旧版を指定した相談の下書き、退室後のアクセス拒否、本人 DM に保存した実行原文の照合、コマンド名の強調を検査しました。チャンネル一覧では、長い名前を省略したときにも鍵とメニューが残り、マウスとタッチで開けることを確認しました。

## v0.3.2 の15件の操作

[確認した問題と修正後の画面](guides/v0.3.2.md) · [ケース別の計測と復帰方法](journey-results.md) · [モデル設定の統合後に行った再試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50625824607)

## v0.3.1 の社員別実行先

[実行先を切り替える](guides/v0.3.1.md) · [登録方法と外部接続の確認結果](harnesses.md) · [公開版の機能比較](comparison.md)

[実際の Mattermost による試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50623184825/job/156205228599)で、日英の案内、本人DMでの変更、既存スレッドの保持、3担当の並行相談を確認しました。試験用の固定応答を使っています。

## v0.3.0 の指名と承認

[実際の画面と使い方](guides/v0.3.0.md) · [同一コミットの全ジョブは公開ノート末尾の検査記録から確認できます](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases/tag/v0.3.0)

| 記録 | 観測結果 |
| --- | --- |
| [本人 DM 限定の Mattermost](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50611660672/job/156169173615) | 不明・複数・無効な担当に新規割り当てなし。公開チャンネルとグループ DM からの依頼を拒否。正常な1件で推論3回、個別承認2回 |
| [部屋から本人 DM へ移った Chrome 操作](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50611774250/job/156169525804) | 投稿7件、別の作業ツリー1件。元の作業先は不変。本人 DM で日本語の複数指名を送ると案内が返り、新規案件は0件 |
| [Docker と受信プロセスの復旧](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50612259988/job/156171054711) | Python 721件、サブテスト315件、JavaScript 108件が成功。追記後の中断、検査用コピーの変更、役割別マウントを含む |

上は開発中の個別の実行です。[各試験の前提と再現方法](crew-lab.md)を参照してください。

## v0.2.0 の単独担当と再起動

[公開ノート](https://github.com/Sunwood-ai-labs/ghost-company-ai/releases/tag/v0.2.0)末尾の Ubuntu integration tests が同一版の全ジョブです。[受入条件との対応](acceptance-map.md)と[試験手順](solo-lab.md)から個別のテストに移れます。以下は開発時の再現記録です。

- [通信](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50610697373/job/156166173135)で HTTP 401 を確認し、再起動後の `!status` に完了と配送失敗が残り、ファイルの追記は1回でした。拒否した5経路のジョブ・実行・返信は0件です。
- [移行](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50610467590/job/156165463036)では旧版 v0.1.0 から移行・復元した両方で、既存2件の重複と旧承認を拒否し、新規投稿を受け付けました。
- [会社メニュー](clients.md)では390px幅でキーボード操作とフォーカス復帰を確認しました。OS 通知は未評価です。

## v0.1.13 の本人用ツールと実行記録

| 対象 | 実際に確かめたこと | 試験条件 |
| --- | --- | --- |
| [社員への指名と本人用ツール](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50605461874/job/156149666363) | 開発担当だけが1回返信し、同席者からの依頼は無視。記憶とスキルの許可・失効、誤承認の拒否を確認 | 使い捨て Mattermost と Docker。モデル応答は固定 |
| [停止・再起動・旧版の復元](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50606389108/job/156152543159) | Docker で承認の競合と実行中の停止を試し、再起動後に追記が増えないことを確認。v0.1.0 で作った台帳からの移行先・復元先で2件の再配送と旧承認を拒否 | [稼働中の停止](runtime-recovery.md)と[移行形式の制限](upgrade-lab.md)。自動試験の対応先は[24項目](acceptance-map.md) |
| [閲覧の分離](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50606389108/job/156152543196) | Chrome を再起動しても2つのログイン先を分離し、公開用セッションは破棄。共有撤回後とアカウント変更時はモデル送信0件 | [この試験で用意した Mattermost の一般アカウント](accounts-lab.md) |
| [依頼と並列相談](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50606668637/job/156153440050) | 合計6回の呼び出し、入力1,603・出力193トークンを記録と照合。相談の3回答を区別し、単価未設定は不明と表示 | Qwen 2.5 3B と Mattermost。最初の検査でモデル名の区切り文字の表示差が判明し、表示に合わせて再検証 |
| [本人用ツールの画面操作](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50607540517/job/156156204988) | 1440×1080 と 390×844 で各7件の投稿に横方向のはみ出しなし。差分の返信を開き、利用量の照会後は同じ案件の新しい利用量報告に移動 | Chrome、Qwen 2.5 3B、3人の社員 Bot。調査1回、開発2回と各役の入出力を照合。QA は独立承認後に登録検査を実行 |
| [作業ツリーと公開 PR](https://github.com/Sunwood-ai-labs/ghost-company-ai/pull/35) | 手元のブランチ、コミット `5d079760e65fab8cf6117a4e3b1d52b2720dde3e` と[成功した検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50606351618/job/156152425480)をマージ前に CLI で照合 | [採用と反映の区別](delivery.md)。作業ツリー、対象版、非表示の変更が一致しない場合は停止 |

開発中の異なるコミットで得た証拠です。本人による試行と端末への通知は含みません。

## v0.1.12 の画面操作と20課題

どの検査も個人の端末やアカウントを使いません。Mattermost 10.11.0 の Web App を Chrome で開き、390 × 844 CSS ピクセルでタッチ操作を有効にしました。標準の入力欄と送信ボタンを通し、送信後にサーバーから内容を読み戻しました。

- [本人役のDM](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50597360842) では、Qwen 2.5 3B へ2回問い合わせ、承認前の書き込み0件、ホストの実行1件、生成したファイル1件と内容の一致を確認しました。
- [3担当の開発室](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50597553733) では、全体通知の確認、返信から本人役のDMへの移動、開発とQAの個別承認、差分の取得を画面で確認しました。4投稿、推論3回、資料参照1回で、元の作業先は変更されませんでした。
- [固定20課題](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50598492665) では、テスト8件、修正6件、通知6件がすべて合格しました。各実行の内容を[検証ガイド](guides/v0.1.12.md)にまとめています。通知には合成ページを使い、推論は行っていません。

初回のチーム試験では表示領域の検査と全体通知の確認画面で停止しました。CSSの表示幅と高さを検査し、使い捨ての非公開チャンネルで通知の文言が一致する場合にだけ確認します。初回の20課題ではChromeの起動が制限時間を超えました。日本語フォントとブラウザの準備手順を共通化した後、同じ起動制限で[全20件を完走](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50598026626)しました。初回の起動遅延の原因は特定していません。

[公開用の結果表](controlled-results.md)は、サインアウトした状態で幅320px、390px、1280pxの表示を調べました。4列の表を2列にまとめた後はどの幅でも横にはみ出さず、20行すべての内容が検査ログと一致しました。更新後の [GitHub Actions の検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50599523632)では9ジョブが成功しました。

## v0.1.11 の日英切り替えと画面の記録

[Web App の画面試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50591245797)で、Mattermost 側の言語を変えても選択を保持すること、個人予定と入力中の編集を守ること、Mermaid と SysML の原文表示から図に戻れることを確認しました。実際の Chrome と使い捨ての Mattermost を使用し、モデルは固定応答です。管理画面は別のテスト用ホームで Chromium を使い、320px、390px、1200px の日英表示を確認しました。

[英語の README](../README.md) と[日本語版](../README.ja.md)にはそれぞれ13枚の画面を掲載しました。過去11版の公開ノートには19枚を追加し、公開時点の画像と原寸リンクを確認しました。初版はタグから設定画面を再撮影し、他の10版は撮影したコードとタグの一致を確認しました。古いノートに写る緑の帯とアカウント名は、当時の検証環境の表示です。

## v0.1.10 の個人予定

[実際の部屋での試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50588108216) で、個人予定を作り、毎週へ変更し、翌日へ移動し、取り消してから復元しました。4種類の期間、別のブラウザからの再表示、同席者に予定が見えないこと、個人メモが下書きに入らないことを確認しました。390px 幅で日付を押すと最初の予定が見切れず、選んだ日付にフォーカスが戻ります。モデルは固定応答です。

[配布ファイルの検査](../tools/check_wheel.py) は Git が追跡するパッケージの原本と wheel の中身を比較します。作成途中で壊れた出力、欠落、重複、余分なファイルを検出します。

## v0.1.9 の会社メニューと下書き

[実際のWeb画面](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50583674392)で、組織図、担当の検索、スキルの絞り込み、説明と出典、設定と公開 Issue の入口を確認しました。PC とスマホ幅で空の投稿欄に下書きが入ること、投稿が増えないこと、同席者が進捗だけ読めることも検査しました。使い捨て環境の社長役、同席者、4人の Bot は保存したプロフィールを各自の絵と照合しています。モデルは固定応答です。

[王冠の社長を含む実画面の検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50586930356) では6人の画像、日英のヘッダー、個別承認を確認しました。[v0.1.9 の配布確認](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50587645390) は公開ファイルを新しい環境に導入して検査しています。

[通常の検査](../.github/workflows/checks.yml) は push とプルリクエストが対象です。公開時にはダウンロードした2つのファイルのハッシュを照合し、新しい環境にインストールしてデモとプラグイン出力を検査します。[結合試験](../.github/workflows/verify.yml) は引き続き明示的に起動します。

## v0.1.8 の配色とチャット内の図

[配色の検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50580834007) では、使い捨ての Mattermost Team Edition 10.11.0 にプラグインを入れ、PC 幅と 390px 幅で5つの配色、再読み込み、システムアイコン、透明なチャンネル画像、DM への移動を確認しました。[図の検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50581231865) では長い投稿を展開し、表、フロー図、部品図、原文への切り替えと復帰を確認しました。どちらもチャットのモデル応答は固定です。

横長の図の全体表示・拡大・復帰は、[配布物から取り出したページを使うテスト](../tests/test_diagram_frame.py) でも検査します。外部通信のない Chromium で描画し、不正な図が前の結果を引き継がないことも確認します。

## v0.1.7 の引き継ぎ

[最初の通し試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50575439481/job/156056674328) で、本人指定の修正プログラムの承認後、工程2・推論3回で失敗し、QA の承認依頼に進みませんでした。ログに会話本文を残していないため、このときの直接の原因は特定できていません。

[再現テスト](../tests/test_workflow.py) で、報告専用の推論に元のプログラムと出力を再送していること、要約の拒否を版の不一致と区別できないことを確認しました。報告専用の入力を作業コピーで計測した追加・更新・削除の各件数に限定し、要約の拒否を区別しました。版と要約の検査、QA 専用の承認は引き続き必須です。

## v0.1.7 の検索欄と案件

[最初の画面検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50572294152)で、検索列の上にロゴ、依頼、案件、案内が並ぶことを確認しました。製品のメニューが開いたまま Esc 後の検査が止まり、スマホ幅の検索欄は白く表示されました。[調整後](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50573752635)は、ロゴによるメニューの開閉、検索入力、部屋の下書きへの指名、二重指名の拒否、意図しない送信がないことを検査。1440px と 390px の本人の画面、1220px の同席者の画面で、案件から見える操作を分けて確認しました。

## v0.1.6 の専用 DM と差分

[最初の検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50569944062) で同じ案件へのボタンが重複し、差分の長い版番号が見切れていました。同席者側の検査は投稿の特定に失敗しました。[修正後の検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50570409731) では元の投稿と6返信、該当 DM への Enter・タップ、同席者にボタンが表示されないこと、検査済みの版に対する採否、元ファイルの不変性を確認しました。PC・スマホ幅ともに差分の横はみ出しは 0px でした。推論は固定した応答です。[利用者ごとの問題と検査の範囲](usability.md) を参照してください。

## v0.1.5 の Mattermost Web と背景

[最初の実サーバー試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50567513481) では、両ペインに背景が入りました。スマホ幅では案内の入り口が消え、PC で Esc を押しても案内が閉じませんでした。スレッドに「案内」を追加し、ダイアログを開いている間だけ Esc を処理します。投稿の背後に出る柄も 12% から 8% に抑えました。

[修正後の実行](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50567827381) では、使い捨ての Mattermost Team Edition 10.11.0 に新しいプラグインをアップロードして有効化し、拡張機能のない Chrome で確認しました。1440×1080 と 390×844 の両方で、会話欄と返信欄が同じ 1254×1254 の画像を読み込み、親投稿と6返信の測定で本文は 14px、横はみ出しは 0px でした。案内の6リンクが公開リポジトリを指すこと、高さが44px以上あること、背景の切替、Esc とボタンの両方で閉じられることを検査しています。リンク先が外部のため、この試験では GitHub への通信を遮断しました。モデルの応答は固定です。

[拡張機能の試験](../tools/lab_theme.py) は隔離した Chromium で合成ページを表示し、サイト・ポート・パス・画面幅・強制カラーを含む24条件を検査しました。管理画面では 320、390、1200px 幅で公開資料の共有と撤回を実行しました。実機のスマホや本人アカウントによる受入件数には加えていません。

## v0.1.4 の名前と指名

[設定の検査](../tests/test_names.py) と [依頼の振り分け](../tests/test_office_router.py) で、かなの混在、予約語や重複の拒否、担当の変更、未登録の宛先、調査だけを頼んだスレッドでの追記を確認しました。Windows の対象テストは123件成功、Docker 対象2件は Ubuntu で実施する構成です。専用環境に導入した The Harness 0.93.0 と agent 0.7.0 では、[4人のローカル人格](upstream.md#4人の表示名を確認する) を作成し、一覧の表示名と ID を照合しました。

[最初の検証](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50560245819) で実アカウント名とひらがなによる単独指名、本人の日本語のみの依頼による3人の作業を確認しました。画面では開発の進捗の末尾だけが改行されたため、文を短くしました。別のジョブで発生した [ブラウザ再起動時のテスト値の消失](browser-lab.md#再起動を判別する手順) に対して、ログインの終了処理を変更しました。

## v0.1.3 の社員別アカウント

[個別投稿の試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50558019865) では、招待制の非公開チャンネルに本人役、ゲスト、受付、社員3人を登録しました。3人の発言順とユーザー ID、ゲストの指示の無視、実ユーザー名での単独指名、本人 DM での2回の承認、Docker で変更・検査した版、元の作業先の不変性を照合しました。4アイコンの登録と読み戻し後、PC幅1440px、スマホ幅390pxとも7か所の対象文字が14pxで、横はみ出しは0pxでした。[試験コード](../tools/lab_speakers.py) の調査結果とモデル応答は固定です。

[実推論を使う別の試験](../tools/lab_crew.py) は、コードを貼らずに、日本語で `timeout.txt` に `30` の2文字だけを書いて QA に渡すよう依頼します。モデルの提案が [限定した書き込み](../tools/lab_natural.py) に一致しない限り試験用アカウントは許可しません。[初回](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50558252269) は変更後も Dev が承認を求めました。[再現検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50558640144) では追加実行を防げましたが QA に進まず停止しました。このため、グループでは最初の変更後に要約だけを受け付け、その版を検査対象として提出するようにしました。

[修正後の実推論](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50559212949/job/156005668989) は成功しました。Qwen2.5 3B の推論3回、HTTPS 資料の閲覧1回、本人 DM での個別承認2回、提出記録3件、元の作業先に変更なし。PC幅とスマホ幅の双方で対象の7か所が14px、横はみ出し0pxでした。[同じ版の全8系統](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50559212949) も成功し、Ubuntu のテストは259件通過しました。

## v0.1.2 での表示と登録の確認

専用ホームを使った Windows の実 Chromium で、管理画面の幅を1200pxと390pxに切り替え、共有の有効化と撤回を確認しました。どちらもページの横はみ出しは0pxでした。権限分離の説明を1か所にまとめ、保存済みと誤解される文言を変更しました。非公開サービスにログインした試験は含みません。

[v0.1.2 の公開前検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50557162368) では Ubuntu で214件が成功しました。グループの検査では [v0.1.1 の公開前検査](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50556298918) の5か所に加え、Dev と QA の承認待ちを別々の投稿として検査します。[設定候補の取得](office.md) は実際の参加者との一致、投稿の増減がないこと、公開チャンネルの拒否を検査対象にしています。

## v0.1.1 のグループ依頼

[グループ結合試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50555951422/job/155995284890) は使い捨ての Mattermost Team Edition 10.11、Ollama、Qwen2.5 3B、Docker、Chrome を使用しました。CEO 役が `@all` とテスト用の Python 原文を送り、ゲストの呼びかけ、グループ内の無効な投票、別の DM 投稿への返信、古い番号を拒否することを確認しました。正しい2回の承認だけでホストが2件を完了しました。HTTPS 資料の閲覧1回、推論成功3回、提出記録3件、元の作業ツリーに変更なし。自動承認は検査用のコード全文が一致した場合だけに限定しています。

初回はクライアントの選択画面、次は初回利用の吹き出しが会話を覆いました。実際の UI で案内を閉じた後、PC幅1440pxとスマホ幅390pxで親投稿・Research・Dev・QA・完了の各文字を測定しました。10か所すべてが14pxで、他要素による遮蔽、対象文字とページの横はみ出しはありません。依頼者が添えた長い Python の行は、Mattermost 標準のコード枠内で横スクロールが必要です。2回の「承認待ち」の区別も改善対象です。Web 版の狭い表示であり、スマートフォンの実機試行は含みません。

[試験処理](../tools/lab_office.py) · [撮影と文字の判定](../tools/lab_office_screen.py) · [部屋の設定](office.md)

## v0.1.0 の配布前検査

[Ubuntu の5系統](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50554721313) が成功。実行環境では198件成功、テスト用の別ユーザー間通信、Chrome で再起動と共有拒否も確認しました。Windows では配布用 wheel を新しい環境に導入し、両 CLI の版、デモの結果、専用の The Harness 環境で人格ごとの記憶件数を照合しました。

## 開発時の実環境試験

2026年12月19日、[22ce690](https://github.com/Sunwood-ai-labs/ghost-company-ai/commit/22ce69059415fe95bdbdb6f0b9e919ddebb9d859) を使い捨ての Ubuntu 24.04、Python 3.12 で検査しました。[4つのジョブ](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50487798728) がすべて成功しています。

| 通した経路 | 観測した結果 |
| --- | --- |
| [本人 DM の通信](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50487798728/job/155783590614) | 実 Mattermost の専用 Bot と本人役で新規依頼と追記を受信。第三者、グループ、公開投稿、Webhook、編集の5条件を除外。誤った返信先6件を拒否し、各チャンネルに届いた投稿を API で再照合 |
| [本人指定のプログラム](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50487798728/job/155783590859) | インストールした CLI、Mattermost、Ollama の Qwen2.5 3B、Docker を使用。モデル3回、承認前の書き込みイベント0件、ホスト完了1件、作成1件で内容一致。追記時に元の依頼を照合し、正しいファイル名を確認 |
| [3人構成](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50487798728/job/155783590891) | 管理下の HTTPS ページを実 Chrome で1回閲覧。モデル3回、Dev と QA の承認2件、古い番号の再利用拒否、ホスト完了2件、調査・修正・検証の提出3件。QA は読み取り専用で、元の Git 作業ツリーは不変 |
| [実行環境と復旧](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50487798728/job/155783590848) | テスト132件。別途 Chrome のプロファイル再起動と共有拒否、Linux の異なる UID と実ソケットの照合。pytest 用イメージのビルドと実コンテナでの検査も実施 |

さらに [779ae03](https://github.com/Sunwood-ai-labs/ghost-company-ai/commit/779ae03bdba3c410a6262b4b05cce387144ffefa) で、本人役がコードを書かずに [日本語だけで頼む試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50488566502/job/155785964907) が成功しました。Qwen2.5 3B がプログラムを生成し、承認前の書き込み0件、ホスト完了1件、ファイル1件と内容一致、モデル応答2件を確認しました。[初回の失敗と修正内容](inference-lab.md#コードを指定しない依頼) も記録しています。

本人役と第三者役には試験専用アカウントを使いました。自動承認は使い捨ての試験で、対象とするプログラムだけを照合して行います。通常の `ghostco serve` で実行を決めるのは本人です。

## 受入項目ごとの検証範囲

| 試験 ID | 確認方法と制約 |
| --- | --- |
| AT-01、02、11 | [通信試験](lab.md) と [実推論試験](inference-lab.md)。承認前に作業先直下の一時的な書き込みと削除も監視。追記時は元の依頼を保持しているかをローカル中継で確認 |
| AT-03〜06 | [台帳](../tests/test_ledger.py) と [受信処理](../tests/test_router.py)。実 SQLite、同時判定、識別子の差し替え、境界時刻を検査。時刻の境界にはテスト時計を使用 |
| AT-07〜10 | [停止とファイル変更](../tests/test_host.py)、[返信配送](../tests/test_router.py)、[強制終了](../tests/test_crash_recovery.py)。ローカル子プロセスを終了させて再配送。[実コンテナの終了直後にホストを強制終了した試験](https://github.com/Sunwood-ai-labs/ghost-company-ai/actions/runs/50489072731/job/155787501168) では、同じ投稿の再配送と2回の状態照会を経ても追記は1回だけ。障害注入時のモデル、通信断、チャットは模擬 |
| AT-12〜14 | [管理下の HTTPS ページ](browser-lab.md) と [Linux 権限試験](broker-lab.md)。別アカウント、認証失効、遷移、取得中の撤回、旧設定を検査。実 GitHub アカウントでの手動ログインは未実施 |
| AT-15、16 | [移行と復元](../tests/test_config.py)、[受信履歴の抽出](../tests/test_receipts.py)。合成 SQLite と本配布版の両 CLI を使用。試作版 `4828d5b` のバイナリと実データの互換性は未確認 |
| AT-17〜20 | [名簿と版](../tests/test_team.py)、[担当交代](../tests/test_team_runtime.py) と [3人構成の実接続](workflow.md#使い捨ての実接続試験)。設定の重複や不正な引き継ぎは合成データで再現 |
| AT-21〜24 | [承認と再検査](../tests/test_workflow.py)、[実コンテナ](../tests/test_team_runtime.py)、[累積予算](../tests/test_ledger.py)、[工程途中の強制終了](../tests/test_crash_recovery.py)。再検査での二度目の不合格と強制終了はテスト入力で再現 |

## 通常版の公開と任意の利用者調査

通常版では[使い捨て環境での検査](guides/v0.1.12.md)を開発側で実施します。無断実行、重複実行、別アカウントへの開示、複数業務の同時実行、権限越境、別版の検証結果の流用、承認の使い回し、無断公開のいずれかを検出した場合は公開を保留します。

元のキットの[利用者調査](acceptance.md#記録の検査)は任意です。元の評価基準では、単独構成で16件、3担当の構成で24件の受入試験に合格し、それぞれの構成でスマートフォンだけで20件中17件以上を完了する必要があります。自動検査の結果はこの集計に含めません。[受入原本](templates/acceptance.csv)と[試行原本](templates/pilot.csv)は未記入で、利用者の完了率、所要時間、費用は未測定です。
