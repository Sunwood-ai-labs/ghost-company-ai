# Ghost Bot の機能と Ghost Company 基準版の対応

> この表は調査開始時の記録です。[v0.3.0 の再調査と、その後の変更](comparison.md)で現行の判定を確認できます。

[開発タスクと判定根拠](tasks.md) · [画面ごとの差](ghost-pages.md)

> これ以降に追加された機能は [版ごとの差分](coverage.md) で確認できます。

The Harness v0.93.0 の [Ghost Bot 概説](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md)・[コマンド一覧](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/commands.toml)・[実装](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/cli.py) と、Ghost Company [303b7b4](https://github.com/Sunwood-ai-labs/ghost-company-ai/tree/303b7b43ca3397b534c76a61d3efa36d043c9fbc) のコードとテストを照合した。基準版より後の変更は含めていない。

**CEOがグループで社員を呼ぶ場面**では、原典の Commons に所有者と複数のBotが参加し、全員宛てや個別宛てを識別できる。「CEO」はここでの利用例で、専用の権限や全員の応答を保証するものではない。基準版は本人とBotのDMだけを受け付ける。チームモードでは一つの依頼が調査、開発、品質確認の順に進む。社員が同じ部屋で会話する機能は含まれない。

## 判定の読み方

全65項目。相当機能3件、一部18件、未実装37件、設計上対象外6件、未検証1件。別名や同じ対象の管理操作はまとめて数えた。

- **相当機能**は表に示した目的を満たす処理とテストを基準版で確認したもの。**一部**は目的の一部に対応し、利用条件や範囲に差があるもの。
- **未実装**は基準版の公開入口と処理経路で該当機能を確認できなかったもの。**設計上対象外**は受信条件や実行方式が明示的に除外するもの。**未検証**は比較に必要な観察がないもの。
- 静的な比較であり、テストの再実行、実サービスへの接続、コードの由来や互換性の証明は行っていない。表の英字は末尾の基準版の参照先を示す。未実装の行では近い機能との境界を示し、非対応をテストしたという意味は持たない。

## 機能別の照合

| 番号 | 原典の機能・入口 | 原典の根拠 | 判定 | 基準版の根拠と制約 |
|---:|---|---|---|---|
| 1 | Commonsで所有者と複数Botが部屋を作り、読む・送る・リアクションする | [commons](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/places/commons.py) | 設計上対象外 | M · 本人とBotの二者だけ。グループDMも拒否 |
| 2 | CEO役から全員へ呼びかける（@all）、ID・表示名で指名、返信で宛先を示す | [commons](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/places/commons.py#L1088-L1102) | 設計上対象外 | M · CEO専用権限や全員への配信経路はない |
| 3 | 他者宛の呼びかけで無関係なBotの起動を抑える | [tree_git](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/tree/tree_git.py#L930) | 設計上対象外 | M · 参加者が複数いる部屋を受け付けない |
| 4 | 外部チャットのグループ一覧・参加設定・退出、グループ別履歴 | [channels](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/places/channels.py) | 設計上対象外 | M · G・O・Pの各種チャンネルを除外 |
| 5 | channels の種類・追加・設定・接続試験・所有者のペアリングと解除・削除 | [sdk](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/sdk.py) | 一部 | M · Mattermost接続時にBot・本人・メンバーを照合。汎用接続管理はない |
| 6 | 本人の私信を受け、依頼元に回答する | [life_chats](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/runtime/life_chats.py) | 相当機能 | M · Mattermostの同じDMスレッドに返信 |
| 7 | 複数経路の本人チャットを一つに統合し、場所別に記録・既読管理 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L47-L76) | 未実装 | R · DMの起点ごとに独立 |
| 8 | Showcaseで作品を一覧・閲覧・掲載・削除 | [showcase](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/places/showcase.py) | 未実装 | T · 提出パッチのレビューに限定 |
| 9 | feeds でRSS・Atom・JSON・Webを購読、巡回、閲覧、解除 | [feeds](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/places/feeds.py) | 未実装 | B · 登録先の都度閲覧だけ |
| 10 | CLIの the-harness / harness × ghost / agent、旧 agent "TEXT"、--identity | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L5-L19) | 未実装 | C · 独自の ghostco / nekoshift が同じCLIを起動 |
| 11 | 端末の /ghost と /agent、設定の ghost.* と agent.* | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L5) | 未実装 | C · 固有の設定とDMコマンド |
| 12 | HTTPの /api/ghost/* と /api/agent/*、単発の /api/tasks との分離 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L222-L232) | 未実装 | C · ブラウザ管理用パネルに互換APIはない |
| 13 | Python SDKの Ghost / Agent で作成・会話・設定・移送 | [sdk](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/sdk.py) | 未実装 | C · 同じ呼び出し契約を提供していない |
| 14 | new・use・list・about・rename・delete、固定IDと表示名、未選択時の解決 | [cli](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/cli.py#L181-L204) | 未実装 | T · 名簿の社員IDはBotの切替機能を持たない |
| 15 | 個体の鍵生成と公開鍵の指紋表示 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L23-L31) | 未実装 | C · 実行承認のコードとは用途が異なる |
| 16 | SOUL.md と USER.md による人格・呼称、スタイルとアバターの指定 | [cli](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/cli.py#L186-L192) | 一部 | T · 役割ごとの指示はあるが人格・所有者情報の継続読込はない |
| 17 | 記憶を除いて人格・スキル・反応を複製する --from | [cli](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/cli.py#L184) | 未実装 | T · 社員の複製操作なし |
| 18 | Character Card V1～V3のPNG・JSON取込とV3書出し | [cards](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/identity/cards.py) | 未実装 | C · カードを扱う入口なし |
| 19 | 個体の常駐、排他ロック、複数フロントエンドから同一プロセスへ接続 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L42-L52) | 一部 | C · serve と設定の排他制御はあるが個体ごとの接続機構はない |
| 20 | say・セッション指定・会話継続 | [cli](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/cli.py#L138-L146) | 一部 | R · 通常モードではDM返信で追記。直近8スレッドをメモリに保持 |
| 21 | chats の新規作成・改名・固定と解除・保管と復帰・削除・場所指定 | [cli](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/cli.py#L147-L166) | 一部 | R · 新規DMで起点を作れる。会話一覧の管理はない |
| 22 | チャット別モデル選択、環境の接続、コンテキストの確認・要約 compact | [sdk](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/sdk.py) | 未実装 | R · 通常会話の履歴を回答時に直近32メッセージへ切り詰める |
| 23 | チャット内の順次処理と別チャットの並行処理、デスクトップの排他 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L57-L63) | 設計上対象外 | R · 実行は全体で1件。処理中の別依頼には再送を求める |
| 24 | queue の一覧・編集・削除・全消去・即時送信・再開 | [cli](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/cli.py#L167-L173) | 未実装 | R · 受信IDの重複防止だけで待ち行列を編集できない |
| 25 | /steer で実行中に追記し、進行中のプログラムを維持 | [session](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/runtime/session.py) | 未実装 | R · 処理中の通常入力は保留されない |
| 26 | stop で進行中の処理を止める | [cli](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/cli.py#L177) | 相当機能 | R · 同じスレッドの !stop で停止し、終了不明なら再照合 |
| 27 | 全体の一時停止・再開、記録のみ継続、自発行動だけの停止 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L64-L76) | 未実装 | R · 停止したジョブを再開する操作はない |
| 28 | 再起動時のキュー復元、古いイベントの要約、休眠中の会話復帰 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L64-L74) | 一部 | L · 実行状態と受信IDを保持。中断した対話の自動再開はない |
| 29 | 記憶の登録・忘却・履歴、private / project / chat / scoped と更新版の照合 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L211-L230) | 一部 | R · 会話と直近の変更情報をスレッドで分離。永続的な意味記憶はない |
| 30 | タスクの状態・公開範囲・更新競合と送信待ちの管理 | [task_board](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/memory/task_board.py) | 一部 | L · ジョブ状態・配送結果を記録。共有ボードはない |
| 31 | 継続TaskRunで自然文応答・Python実行・結果を踏まえた続行・無言終了 | [session](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/runtime/session.py) | 一部 | R · 提案と結果を往復。毎回承認し、常駐Kernelや自発ターンはない |
| 32 | delegate で別担当へ作業を委ねる | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L207-L217) | 一部 | T · Research → Dev → QA の固定順。差し戻しは1回まで |
| 33 | フォルダ・ブラウザ・デスクトップ等を場所として接続 | [places](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/places/places.py) | 一部 | B · 固定作業先と !profile・!check・!ask による登録先の閲覧 |
| 34 | 所有者のデスクトップ操作中にBotの入力を抑止 | [行動木](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/tree/tree_git.py#L519-L531) | 設計上対象外 | B · 任意のデスクトップ入力を公開していない |
| 35 | 依頼元で権限を決定し、混在時は最低権限を使う。他者はそのチャット限定で、所有者の端末・ファイル・アカウントの利用と承認は不可 | [権限](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L126-L131) | 一部 | M · 送信者を照合して本人以外を除外。複数権限の合成はない |
| 36 | 送信・公開・支払い・削除等を効果別に判定し、ログインを本人に委ねる | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L113-L132) | 一部 | R · 承認対象は提示したPython単位。操作の効果別判定とは範囲が違う |
| 37 | 短いコードで承認・拒否し、先着の判断を確定、未回答なら失効 | [approvals](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/safety/approvals.py) | 相当機能 | L · !approve / !reject と8桁の16進コード。本人・スレッド・内容に結び付け、最長300秒 |
| 38 | 承認カード・私信・システム通知、予算到達・失敗・認証切れの通知 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L133-L139) | 一部 | R · DMで承認と結果を通知。承認依頼の配送失敗で中止 |
| 39 | Git管理の4面の行動木と T_min、条件の優先順位・割込み | [tree_git](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/tree/tree_git.py) | 未実装 | T · 案件の固定工程のみ |
| 40 | 時刻・イベント・結果・状況の条件を組み合わせ、起動・停止・通知・スキル実行 | [reactions](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/tree/reactions.py) | 未実装 | R · 受信コマンドと実行結果で分岐 |
| 41 | 指名・失敗や結果不明・承認待ちへの標準反応と無効化 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L85-L95) | 一部 | R · 失敗・結果不明・承認待ちを扱うが反応を編集できない |
| 42 | 所有者の指示を反応と好みに分け、木の閲覧・追加・移動・有効化・削除 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L94-L111) | 未実装 | T · 会話から工程を変更しない |
| 43 | 時刻やイベントを指定した意図、滞留イベントでの自発起動 | [life_tree](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/runtime/life_tree.py) | 未実装 | R · 依頼を受けて開始 |
| 44 | PolicyCompiler による経験からの方針生成 | [policy_compiler](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/tree/policy_compiler.py) | 未実装 | T · QA差し戻しで恒久的な方針は生成しない |
| 45 | CDLの検証・取込・書出し、スキルと部分木の交換 | [cdl_codec](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/tree/cdl_codec.py) | 未実装 | C · cdl コマンドなし |
| 46 | doctor・upgrade による木と状態の診断、スキーマ更新・巻き戻し | [cli](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/cli.py#L205-L213) | 未実装 | C · 設定移行の対象に行動木は含まれない |
| 47 | 常駐サービスの破損状態を隔離し、再起動・診断を試みる | [recover](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/runtime/recover.py) | 一部 | L · 未確定の実行を照合。モデルによるサービス修復はない |
| 48 | skills の一覧、配布元の追加・試験・更新・削除 | [sources](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/memory/sources.py) | 未実装 | C · スキル配布元の設定なし |
| 49 | SKILL.md の必要時読込、プログラムとテストの保存・版管理 | [learning](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/memory/learning.py) | 未実装 | T · QAが対象にするのは案件のパッチ |
| 50 | 自己テスト・リプレイ・実績に応じた評価と降格 | [learning](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/memory/learning.py#L10-L15) | 未実装 | T · QA判定を再利用スキルの評価に転用しない |
| 51 | 静かな時間の振り返り、反応・記憶・練習・スキルの提案と夢見による整理 | [learning](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/memory/learning.py) | 未実装 | T · 案件終了後の学習処理なし |
| 52 | on・review_first・frozen・off・replay_always、学習結果の一覧と取消 | [learning](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/memory/learning.py) | 未実装 | C · 実行承認は学習内容の承認とは別 |
| 53 | calendar の一覧・追加・更新・移動・削除・復元、単発・日次・週次 | [calendar](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/places/calendar.py) | 未実装 | C · ジョブ期限のみ |
| 54 | 予定で起動、停止中に逃した直近分の処理、予定変更からの記憶 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L141-L153) | 未実装 | R · 期限到来で処理を終了 |
| 55 | 行動・拒否・休眠履歴をカレンダーに表示し、朝の要約を会話と DREAMS.md に残す | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L141-L155) | 一部 | L · !status で直近案件の状態と配送結果を照会。日報なし |
| 56 | 自発行動を個体と場所別に制限し、所有者用予算を確保 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L99-L108) | 未実装 | R · 自発行動用の予算枠なし |
| 57 | usage の日・週・月集計、料金の実績・推計、予算変更・当日増額 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L182-L193) | 未実装 | L · 金額や日別集計なし |
| 58 | モデル呼出前の上限確認、子タスク分を含む日次管理と日替わりリセット | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L184-L193) | 一部 | L · 案件ごとに主モデル24回、承認込み900秒。日次会計なし |
| 59 | 旧schema 1の人格・記憶・個人設定を原本を残して移行 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L195-L203) | 未実装 | C · migrate は自製品の旧設定用。Ghost Bot形式は扱わない |
| 60 | share で人格・画像・スキル・反応を配布、記憶は任意、秘密情報検査と公開確認 | [take](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/identity/take.py) | 未実装 | C · 受信IDの書出しは個体配布に使えない |
| 61 | adopt で新しい鍵を発行、移入したプログラムをテストし反応を無効状態から開始 | [take](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/identity/take.py) | 未実装 | C · 外部個体の採用操作なし |
| 62 | backup・restore による鍵・接続情報を含む暗号化バックアップと復元 | [take](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/identity/take.py) | 未実装 | C · 旧設定の退避と復元のみ。個体の暗号化移送には対応しない |
| 63 | retire・unretire による移送元の稼働停止と再有効化 | [cli](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/cli.py#L709-L713) | 未実装 | C · 個体単位の稼働管理なし |
| 64 | import openclaw / hermes で人格・記憶・スキルだけを移入 | [take](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/identity/take.py) | 未実装 | C · 外部形式の変換なし |
| 65 | 原典アプリのチャット一覧・承認カード・木の表示との視覚的な一致 | [README](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L106-L139) | 未検証 | B · 両製品を同条件で表示比較していない |

## 基準版の参照先

ファイル名は基準版のリポジトリを起点とする。テスト名は確認した条件を追える代表例。

| 記号 | 実装 | テストと観察点 |
|---|---|---|
| M | `src/ghostco/mattermost.py` | `tests/test_mattermost.py` の test_thread、test_rejected_events、test_identity_and_delivery。投稿者、二者間DM、返信先を照合 |
| R | `src/ghostco/router.py` | `tests/test_router.py` の test_approve_and_followup、test_reject、test_cancel_and_replay_stop、test_approval_delivery_failure。別スレッドの判断、重複、処理中の入力、停止を確認 |
| L | `src/ghostco/ledger.py`、`src/ghostco/router.py` | `tests/test_ledger.py` の test_binding_and_storage、test_deadlines、test_budgets、test_recovery。承認対象・期限・回数・復旧を照合 |
| T | `src/ghostco/team.py`、`src/ghostco/workflow.py` | `tests/test_team.py` の test_roster、`tests/test_workflow.py` の test_rework_once_and_fresh_history。固定の役割と差し戻しを確認 |
| B | `src/ghostco/browser/engine.py`、`src/ghostco/router.py` | `tests/test_browser.py` の test_reject_arbitrary_targets_and_operations、`tests/test_router.py` の test_browser_thread。登録先と操作の制約を確認 |
| C | `pyproject.toml`、`src/ghostco/cli.py`、`src/ghostco/config.py` | `tests/test_config.py` の test_both_entry_points_and_export、test_scoped_migration、test_interrupted_transfer_and_restore。起動名と旧設定の移行範囲を確認 |

## 原典の記述に差がある箇所

[READMEの学習説明](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/README.md#L157-L180)には定時処理や未使用期間に応じた保管の説明がある。一方、[学習実装の冒頭](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/memory/learning.py#L10-L25)は行動木の条件で見直しを行い、経過日数だけでは自動保管しないと説明する。固定時刻・日数を動作保証には含めていない。学習モードと、プログラムを実行できる条件も別々に扱った。
