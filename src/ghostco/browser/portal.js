// These pages share one native dialog and the active room. Static links open only on a click.
function companyPages({lang, company, covers, content, put, make, show, items, c, team, portrait, canDraft, inThread, insert, project, guide, ownerCase, openOwner}) {
    const roles = {all: tr("みんな","Everyone"),research:team[1],dev:team[2],qa:team[3]};
    const labels = {all:tr("全工程", "Full workflow"),research:tr("調査", "Research"),dev:tr("開発", "Development"),qa:tr("検査", "QA")};
    const heading = (title, detail) => {
        const wrap = put(content,"header","","gc-section");
        put(wrap,"h3",title);
        if (detail) commandNote(put(wrap,"p","","gc-note"), detail);
    };
    function link(parent, label, path) {
        const a = put(parent,"a",label);
        a.href = project + path;
        a.target = "_blank";
        a.rel = "noopener noreferrer";
        return a;
    }
    function home() {
        const waiting = items.filter(item => item.post.props.ghostco_state === "WAITING").length;
        heading(tr("会社メニュー", "Company"), tr("この部屋で読み込んだ案件 " + items.length + "件　承認待ち " + waiting + "件",
            items.length + (items.length === 1 ? " case" : " cases") + " in this room · " + waiting + " awaiting approval"));
        const group = put(content,"div","","gc-directory");
        function route(id, title, sub, action) {
            const button = make(group,"",action || (()=>show(id)), "gc-destination");
            button.dataset.go = id;
            put(button,"strong",title);
            put(button,"span",sub);
        }
        route("departments",tr("部署の登録・切替","Departments"),company ?
            company + (c?.display_name && ["O","P"].includes(c.type) ? " · " + c.display_name : "") :
            tr("所属する部署の部屋を開く","Switch between department channels"));
        if (covers) route("covers",tr("ヘッダー画像","Channel header"),c.display_name);
        route("skills",tr("スキル", "Skills"),tr("担当やキーワードで手順を探す", "Find a template by role or keyword"));
        route("assign",tr("社員と依頼", "New request"),tr(team[0]+"が受付、担当を指名","Choose a teammate with "+team[0]));
        route("structure",tr("組織図", "Who does what"),tr("社長と4人の役割・承認権限", "Meet the CEO and four AI teammates"));
        route("cases",tr("案件と承認", "Cases and approvals"),tr("進捗と依頼主のDMを開く", "Follow progress or open your DM"));
        route("drive",tr("共有ストレージ","Shared drive"),tr("案件の資料・旧版を開く","Open files and earlier versions"));
        route("calendar",tr("カレンダー", "Calendar"),tr("日・週・月・年から予定を選ぶ", "Browse by day, week, month or year"));
        route("schedule",tr("予定一覧", "Schedule"),tr("自分の予定を検索・変更・復元", "Find, change or restore plans"));
        route("palette",tr("配色", "Colors"),tr("パステルなど5つのテーマ", "Pastel and four other themes"));
        route("settings",tr("設定と共有", "Settings and sharing"),tr("背景、ブラウザ、資料の共有", "Wallpaper and page access"));
        route("desk",tr("本人用ツール", "Owner tools"),tr("受付と1対1で相談・モデルを変更", "Talk to the coordinator or change models"));
        route("development",tr("開発状況", "Project"),tr("ロードマップと公開Issue", "Roadmap and open issues"));
        put(content,"p",tr("承認や検査結果は依頼主と受付のDMに届きます。同席者は依頼の下の「返信」から進捗を読めます。", "The requester receives approvals and QA results by DM. Everyone in the room can follow the replies under the request."),"gc-note");
    }
    function library() {
        const catalog=ghostSkills(lang);
        heading(tr("スキル", "Skills"),tr("依頼文のひな形を選び、【 】の部分を書き換えて使います。", "Choose a template and replace the text in [brackets] before sending."));
        const filters = put(content,"div","","gc-filters");
        const search = put(filters,"input");
        search.type = "search";
        search.placeholder = tr("スキルを検索", "Search skills");
        search.setAttribute("aria-label", tr("スキルを検索", "Search skills"));
        const select = put(filters,"select");
        select.setAttribute("aria-label",tr("担当で絞り込む", "Filter by teammate"));
        put(select,"option",tr("すべての担当", "All teammates")).value = "";
        for(const [key,name] of Object.entries(roles)) {
            put(select,"option",name+tr("・"," · ")+labels[key]).value=key;
        }
        const summary = put(content,"div","","gc-count");
        summary.setAttribute("role","status");
        const rows=put(content,"div","","gc-skill-list");
        function draw() {
            rows.replaceChildren();
            const q=search.value.trim();
            const matches=catalog.search(q, select.value);
            summary.textContent=matches.length ? matches.length+tr("件のスキル",matches.length===1?" skill":" skills") : tr("一致するスキルはありません。検索語を短くするか担当を変えてください。", "No matching skills. Try a shorter search or a different teammate.");
            for(const item of matches) {
                const card=put(rows,"details","","gc-skill");
                card.dataset.id=item.id;
                const title=put(card,"summary");
                const role=put(title,"span",roles[item.role],"gc-member");
                role.dataset.role=item.role;
                put(title,"strong",item.title);
                const body=put(card,"div","","gc-skill-body");
                put(body,"p",item.brief);
                put(body,"p",requestPrefix(item.role,team)+" "+item.instructions,"gc-template");
                link(body,tr("出典　", "Source · ")+item.source+"  ↗","blob/develop/"+item.source);
                put(body,"small",tr("ひな形 v", "Template v")+item.version);
                if (canDraft) {
                    const draft=make(body,tr("下書きに入れる", "Use in draft"),()=>insert(item.role,item.instructions),"gc-primary");
                    draft.dataset.insert=item.id;
                } else {
                    put(body,"p",inThread
                        ? tr("スレッドを閉じ、部屋の上のGhostからスキルを選ぶと、空の投稿欄に下書きを入れられます。", "Close this thread and open Ghost at the top of the room to use a skill in an empty draft.")
                        : tr("下書きを作れるのは、登録された部屋の依頼主です。", "Only the requester can prepare a draft in a registered room."),"gc-note");
                }
                card.addEventListener("toggle",()=>{
                    if (!card.open) return;
                    for (const other of rows.children) if(other!==card) other.open=false;
                    card.scrollIntoView({block:"nearest"});
                });
            }
        }
        search.addEventListener("input",draw);
        select.addEventListener("change",draw);
        draw();
    }
    function desk() {
        heading(tr("本人用ツール", "Owner tools"), tr(
            "依頼主は"+team[0]+"とのDMで !desk を送ると、使える操作を確認できます。部屋の同席者に内容は届きません。",
            "Message "+team[0]+" with !desk to see the available commands. Only the requester receives private replies."
        ));
        put(content, "p", tr(
            "「"+team[0]+"、」で始めた新規DMは受付だけが回答します。続きはその投稿に返信します。実行やチームへの依頼は別の新規DMで送ってください。",
            "Begin a new DM post with “"+team[0]+", ” for a private answer. Reply in that thread to continue. Start a separate post for team work or execution."
        ), "gc-note");
        if (ownerCase) {
            const button = make(content, tr("最新の案件をDMで開く　","Open latest case in DM · ")+ownerCase.ticket, openOwner,"gc-primary");
            button.dataset.private = "case";
        }
        const rows = put(content,"div","","gc-skill-list");
        const tools = [
            ["!models", tr("社員とモデル","Employee runtimes"), tr("受付とのDMで !models を送ります。登録した接続先から選び、!models set dev 登録名 で開発担当を変更します。過去の会話は元の接続先に残ります。","Send !models in the coordinator DM. To switch the developer, send !models set dev NAME using a listed connection. Existing conversations keep their original connection."), "harnesses"],
            ["!ghost", tr("純正 Ghost Bot と話す","Chat with Ghost Bot"), tr("導入済みのPCで使えます。受付のDMで !ghost single の後に質問を書き、続きは同じ返信欄へ。会話はPCに保存され、直近の履歴を担当のモデルに渡します。!ghost info で直近の担当とモデル、!ghost notes でメモ一覧を確認できます。!ghost use の後にメモ名と質問を書くと、そのメモも担当のモデルに送ります。待ち件数は !ghost queue 、この会話の停止は !stop です。","Requires the optional runtime. In a new coordinator DM post, type !ghost single followed by a question. Continue in the same thread. Chats are stored on the host. Recent turns go to the assigned model. Check !ghost info for the last model call or !ghost notes for saved notes. Use !ghost use followed by a note name and a question to send that note to the model. Use !ghost queue to see waiting requests or !stop to stop this conversation."), "ghost-runtime"],
            ["!consult", tr("みんなに相談","Ask for advice"), tr("新しいDMに !consult と質問を書きます。2〜3人が別々に回答します。実行はありません。","Start a new DM with !consult and a question. Two or three roles answer independently. They cannot run code."), "delegation"],
            ["!repo", tr("Issue・PR と検査結果","Issues, PRs and checks"), tr("受付とのDMで !repo list を送って登録名を確認します。対象の返信欄で !repo link NAME issue 12 pr 15 の登録名と番号を置き換えて送ると、以降は !repo で現在の版と検査を確認できます。","In the coordinator DM, use !repo list to find a name. In the case thread, replace NAME and the numbers in !repo link NAME issue 12 pr 15. Send !repo to check the current commit and its checks."),tr("repositories.ja","repositories")],
            ["!usage", tr("利用量と費用","Usage and cost"), tr("元の依頼の返信欄で !usage を送信します。実測トークンと推定費用を確認できます。","Reply with !usage in the request thread to see token counts and estimated cost. Missing prices stay unknown."), "usage"],
            ["!identity", tr("社員と人格","Employee identities"), tr("!identity show で社員Botに紐付けた人格を確認します。","Send !identity show to check which persona is linked to each employee bot."), "people"],
            ["!memory", tr("記憶の確認と削除","Review or erase memory"), tr("!memory list dev で開発担当の記憶を一覧にします。再利用は個別に許可します。","Use !memory list dev to review the developer’s notes. Authorize reuse one note at a time."), "people"],
            ["!skill", tr("スキルの審査と履歴","Review skill versions"), tr("!skill list で登録した手順を確認します。審査した版だけを下書きに使えます。","Use !skill list to review saved instructions. Only a reviewed version can produce a draft."), "skillbook"],
            ["!rule", tr("予定と条件の確認","Check a planned action"), tr("!rule help で設定と判定の例を確認します。予定を登録しても自動では動きません。","Send !rule help for examples. A rule can explain what would happen. It never starts a scheduled job."), "rules"],
            ["!tools", tr("連携先と権限","Tools and permissions"), tr("!tools で設定済みの連携先を確認します。!tools browser では共有を外す手順も読めます。","Send !tools to list connections. Use !tools browser to find out who can revoke access and how."), "integrations"]
        ];
        for (const [cmd, label, note, doc] of tools) {
            const details = put(rows,"details","","gc-skill");
            details.dataset.command=cmd;
            const title=put(details,"summary");
            put(title,"code",cmd,"gc-member");
            put(title,"strong",label);
            const body=put(details,"div","","gc-skill-body");
            commandNote(put(body,"p"),note);
            const help = (doc === "harnesses" || doc === "repositories") ? "Read setup instructions ↗" : "Read instructions in Japanese ↗";
            link(body,tr("手順を読む ↗",help),"blob/develop/docs/"+doc+".md");
        }
    }
    function settings() {
        heading(tr("設定と共有", "Settings and sharing"),tr("配色と背景はブラウザごとに変更できます。", "Choose wallpaper and colors for this browser."));
        const bar=put(content,"div","","gc-settings");
        make(bar,tr("配色を選ぶ", "Choose colors"),()=>show("palette"));
        make(bar,tr("案内で背景を切り替える", "Wallpaper settings"),guide);
        put(content,"h3",tr("ブラウザで読む資料", "Pages shared with the browser"));
        put(content,"p",tr("ブラウザ担当のPCで ghostco panel を起動し、そのPCに表示されたアドレスを開きます。そこで登録先や共有の許可・撤回を設定します。", "Run ghostco panel on the computer that hosts the browser. Open the address on that computer to check registered pages, share them or revoke access."));
        put(content,"p",tr("変更後は新しいDMで !profile を選び、同じスレッドで !check を送って確認してください。", "After a change, select a profile with !profile in a new DM. Send !check in the same thread."));
        link(content,tr("設定と共有撤回の手順 ↗", "Set up or revoke sharing ↗"),"blob/develop/docs/browser.md");
    }
    function development() {
        heading(tr("開発状況", "Project"),tr("公開中のGitHubで計画と検証の進み具合を確認できます。リンクは新しいタブで開きます。", "Follow development and testing on GitHub. Links open in a new tab."));
        const list=put(content,"div","","gc-settings");
        for (const [title,path] of [[tr("公開した版", "Releases"),"releases"],[tr("開発ロードマップ", "Roadmap"),"blob/develop/docs/roadmap.md"],
            [tr("開発タスク一覧", "Task list"),"blob/develop/docs/tasks.md"],[tr("未完了のIssue", "Open issues"),"issues"],[tr("マイルストーン", "Milestones"),"milestones"],
            [tr("検証の記録", "Test results"),"blob/develop/docs/verification.md"]]) link(list,title+" ↗",path);
    }
    function structure() {
        heading(tr("組織図", "Who does what"),tr("社長1人とAI社員4人。受付から調査、開発、検査へ引き継ぎます。", "One CEO and four AI teammates. Each request moves from coordination to research, development and QA."));
        const chart=put(content,"ol","","gc-org");
        for (const [key,title,text] of [
            ["ceo",tr("社長（人間）", "CEO (human)"),tr("仕事を依頼し、開発と検査を別々に承認します。修正案の採否も決めます。", "Requests work, approves development and QA separately, then decides whether to adopt the change.")],
            ["coordinator",team[0]+tr("（受付）", " · Coordinator"),tr("依頼を振り分け、社長のDMに承認依頼と結果を届けます。", "Routes work and sends approvals and results to the CEO by DM.")],
            ["research",team[1]+tr("（調査）", " · Research"),tr("登録した資料から根拠を集め、開発に渡します。", "Gathers evidence from registered sources for the developer.")],
            ["dev",team[2]+tr("（開発）", " · Development"),tr("修正案を作り、検査する版を固定します。", "Prepares a change and freezes the revision for QA.")],
            ["qa",team[3]+tr("（検査）", " · QA"),tr("別の環境で検査し、問題があれば開発に戻します。", "Checks the revision in isolation and returns issues to the developer.")]
        ]) {
            const row=put(chart,"li");
            row.dataset.role = key;
            portrait(row, key);
            const info=put(row,"div");
            put(info,"strong",title);
            put(info,"span",text);
        }
        put(content,"p",tr("同席者は進捗を確認できます。実行の承認は依頼主だけに届きます。採用を記録しても、元のファイルは変わりません。", "Room members can see progress. Only the requester can approve a run. Recording adoption leaves the original files unchanged."),"gc-note");
        make(content,tr("担当を選ぶ", "Pick a teammate"),()=>show("assign"),"gc-primary");
    }
    return {home, skills:library, settings, development, structure, desk};
}
