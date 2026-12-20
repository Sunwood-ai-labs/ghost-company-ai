# Ghost Bot Desktop の画面と Ghost Company v0.1.6 の対応範囲

[Desktop の起動元](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/index.html)は空の body に app.js を読み込む。[左欄](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/sidebar.js)と[遷移処理](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/app.js#L623-L702)を固定版で照合した。以下はコードと文書の確認結果。実機での表示・操作は未確認。

[Ghost Company の画面対応表](tracking/screens.csv) · [開発タスク](tasks.md) · [版ごとの変化](coverage.md)

## 左欄から開く主画面

| 入口 | 遷移先 | 画面内の区分 |
|---|---|---|
| New Conversation | chat の新規下書き | プロジェクトや既存会話を選ぶと同じ領域で会話を開く |
| Calendar | calendar | 左欄から直接開く |
| Commons | commons | [Rooms・Showcase・Feeds の3タブ](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/commons.js#L13-L17) |
| Customizations | customizations | [6タブ](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L53-L62)。初期値は Skills、以後は前回のタブを保持 |

[起動時の指定](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/app.js#L1627-L1635)は `?chat=会話ID` で会話を開き、`view` があれば続けて切り替える。以下の値は起動時の指定例で、クリックごとのURL変更は未確認。

- Commons の `commons:commons` は Rooms。部屋を選ぶと会話を表示。`commons:showcase` は作品一覧と詳細、`commons:feeds` は購読情報。作品詳細は Showcase 内のサブビュー。
- Customizations の `customizations:skills` は Skills。`rules` は Rules、`memory` は Memory、`tree` は Behavior Tree、`connectors` は MCP & Connectors、`packages` は Packages。後者5つにも `customizations:` を付ける。
- Behavior Tree のキャンバスとリストは同じタブ内の表示切替。Rules・Memory・Skills は[会話内の参照からも開ける](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/app.js#L1531-L1536)。

## 会話に付随する操作と設定

- 左欄の戻る・進むは会話履歴。検索・アーカイブは会話一覧の絞り込み。左下の Switch identity は人格を切り替えるメニュー。
- [会話の右パネル](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/panel.js#L20-L32)に Overview、Timeline、Review / Changes、Files、Terminal、Browser がある。ファイルやブラウザーはパネル内のタブで開く。下部端末にも別の開閉操作がある。
- 左下の [Settings](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/settings.js) は元画面に重ねて開閉する設定モーダル。主画面の view と別に section を保持する。起動指定は `?view=settings:general`。
- [全体設定](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/i18n.js)は General、Models & Providers、Safety & Defaults、Integrations、Data & About。[Integrations](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/pages/integrations.js) から接続先・拡張パッケージの管理タブへ移る。
- 人格別設定は Profile & Persona、Budget & Autonomy、Usage、Channels & Sources、Learning & Memory。[Learning & Memory](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/pages/learned.js) の管理先は Skills、Behavior Tree、Memory の各タブ。

## Mattermost から使える範囲

- [v0.1.6 の操作ガイド](https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/883ebf93f7d19b28518b23c763efb5d8187c2f2f/docs/guides/v0.1.6.md)では、登録した部屋で `@all` → 返信で進捗確認 →「この案件のDMを開く」→ 本人DMで `!approve` と番号を送信 → 検査後に `!review` で差分を読む。採否の記録だけでは元の作業先は変わらない。
- [Web プラグインと管理CLI](https://github.com/Sunwood-ai-labs/ghost-company-ai/blob/883ebf93f7d19b28518b23c763efb5d8187c2f2f/README.md)では、PCは右端の👻、スマホ幅ではスレッドの「案内」から使い方を表示。人格の切替・記憶・使用量などの管理操作は管理端末に限られる。
- 部屋での会話や差分確認には対応する。Desktop の Commons と Mattermost の部屋の同期、Showcase・Feeds、Calendar、Customizations の6タブ、右パネルや設定モーダルに相当する操作画面は、上記の v0.1.6 資料では確認できない。内部機能の有無は判定していない。

## Skills と Behavior Tree の詳細
固定コミット `92b71df667a90050b459d26f0abfa158da6bd160` の静的調査。

### 入口と画面の区別
[Web版の起動点](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/index.html#L22)から読み込む [app.js](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/app.js#L686-L696) が、[サイドバーの Customizations（自定义）](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/sidebar.js#L414)を開く。
[Skills（技能）と Behavior Tree（行为树）](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L52-L75) は同列のタブ。初期値は Skills で、以降は前回の選択を使う。
行動木は条件に応じて何をするかを決める。スキル実行は[葉ノードの処理の一つ](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L1110-L1118)。[skill_tree.js](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/skill_tree.js#L1-L8) が描くのはこの行動木で、スキル同士の習得順を示す図ではない。

### Skills でできること
- 選択中の identity ごとに一覧を取得し、名前・説明から検索する。[一覧と検索](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L276-L311)
- 詳細に使用回数、承認・アーカイブ状態、有効な出典チャットへのリンクを表示。SKILL.md と名前が test で始まらない最初の Python ファイルを色付きでプレビューする。[詳細](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L319-L348)
- 状態に応じた承認、復元または前版への取り消し、差分表示、確認付き削除を実装。このタブ内に本文を直接編集・保存するフォーム、任意の過去版を選ぶ一覧、単体共有ボタンは見当たらない。[操作と送信先](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L335-L375)

### Behavior Tree でできること
- [Tree／リスト、検索、表示切替](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L1265-L1285) と [SVG・PNG出力](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L2225-L2236) がある。画像出力と再取込用の共有データは別。
- [ノード追加・条件JSONと処理の編集](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L2008-L2035)、[移動・有効化・無効化・削除](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L2625-L2653)、[イベントと事実を渡すシミュレーション](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L2065-L2075)に対応。hard、core、編集不可指定では[編集に制約](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L1110-L1115)がある。
- [Git利用可能時のキャンバス](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L1274-L1285)に履歴を表示。[50件ずつの取得](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L2130-L2136)、[コミット差分](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L2200-L2208)、[ブランチ切替](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L2243-L2255)は[バックエンドにも処理あり](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/host.py#L1010-L1044)。
- [全体またはカスタム部分木](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L2415-L2422)を対象に、関連スキルの同梱を選択可能。[共有コード、JSON、確認後の非掲載Gist](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L2424-L2483)に対応。Gistへの書き込みには[認証済みghまたは権限のあるトークン](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/tree/share.py#L1142-L1199)が必要。
- 取込は[マージの事前表示](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L1748-L1756)と[適用](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/customizations.js#L2535-L2565)を分離。[サーバー側の分岐](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/host.py#L1060-L1148)も確認。

## Calendar と Schedule の詳細
固定コミット 92b71df667a90050b459d26f0abfa158da6bd160 の実装を照合。画面表示、保存、実行、復元の実動作は未確認。予定の登録や自動化は行っていない。

- 左サイドバーの [Calendar（日历）](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/sidebar.js#L412) から[カレンダーを開く](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/app.js#L666-L674)。Schedule（日程）はその中の一覧表示。[Day / Week / Month / Year / Schedule](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L31-L36) の初期値は週で、[選択を記憶](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L859-L864)。
- [Schedule](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L322-L344) は[基準日の7日前から60日後までを取得](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L93-L99)し、planned が真で ID が log- から始まらない項目を開始順に並べ、同じ ID は先頭の1件だけ表示。空なら「Create schedule」。
- [表示対象の切替](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L101-L105)で別の identity や全員の重ね表示を選ぶと閲覧専用。[編集・削除](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L79-L81)は現在の identity の予定で source がないものに限る。作成者が本人かどうかだけでは判定しない。
- [Create](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L161-L179) または [C](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L865-L870) で詳細フォームへ。空き枠の[クリックや範囲ドラッグ](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L796-L801)では[簡易入力と More options](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L543-L565)を開く。
- [詳細フォーム](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L655-L703)はタイトル、種類（Task / Reminder / Goal）、終日、開始・終了、繰り返しなし／毎日／毎週、メモ。繰り返しの編集は全体に、時刻変更はその回から適用と案内。ドラッグ移動・長さ変更は繰り返し以外。
- [予定カードの Edit / Delete](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L580-L595) または一覧から操作。削除は ID 指定の remove。同じ ID で restore するのが[直前の削除の Undo（Z）](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L261-L288)。[完了履歴の削除は不可](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L903-L907)。
- [通常表示のフィルター](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L161-L170)は Scheduled / Autonomous / Learning / Paused・Asleep。[分類](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L61-L78)ではエージェントの未来の計画を自律側に含め、reaction・tree は非表示。[カード](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L568-L595)で作成者や実行区分、結果、拒否、期限切れを区別し、関連会話があり閲覧専用でなければ開ける。
- 予定登録と実行済みは別の状態。[時刻が来た予定は行動木の選択候補](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/places/calendar.py#L471-L485)。[過去の時刻で missed として保存された場合は実行されない旨を表示](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L707-L713)。指定時刻の実行保証や一時停止中の個別予定の扱いは未確認。
- [GET /api/agent/calendar](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L138-L147) は予定と履歴を取得。[同APIのPOST](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/host.py#L1194-L1226) は move、ID 省略の restore（直近）、pause_own / resume_own にも対応。画面は移動に update、復元に ID 付き restore を使い、[自律実行の一時停止スイッチ](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L201-L214) は別の POST /api/agent/own に on=false を送る。個々の予定の有効・無効を切り替える操作ではない。
- [APIは終了なしを許容](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/agent/harness_agent/places/calendar.py#L202-L215)する一方、[画面の詳細フォーム](https://github.com/EvolvingLMMs-Lab/the-harness/blob/92b71df667a90050b459d26f0abfa158da6bd160/packages/app/ui/static/js/calendar.js#L690-L703)は開始とそれより後の終了を必須とする。

以上は固定した版の原典を読んだ結果です。外部共有や原典の実画面の操作は未検証です。
