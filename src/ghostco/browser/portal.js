// These pages share one native dialog and the active room. Static links open only on a click.
function companyPages({content, put, make, show, items, c, team, portrait, canDraft, inThread, insert, project, guide}) {
    const roles = {all: "みんな",research:team[1],dev:team[2],qa:team[3]};
    const labels = {all:"全工程",research:"調査",dev:"開発",qa:"検査"};
    const heading = (title, detail) => {
        const wrap = put(content,"header","","gc-section");
        put(wrap,"h3",title);
        if (detail) put(wrap,"p",detail,"gc-note");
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
        heading("会社メニュー", "この部屋で読み込んだ案件 " + items.length + "件　承認待ち " + waiting + "件");
        const group = put(content,"div","","gc-directory");
        function route(id, title, sub, action) {
            const button = make(group,"",action || (()=>show(id)), "gc-destination");
            button.dataset.go = id;
            put(button,"strong",title);
            put(button,"span",sub);
        }
        route("skills","スキル","担当やキーワードで手順を探す");
        route("assign","社員と依頼",team[0]+"が受付、担当を指名");
        route("structure","組織図","社長と4人の役割・承認権限");
        route("cases","案件と承認","進捗と依頼主のDMを開く");
        route("calendar","カレンダー","日・週・月・年から予定を選ぶ");
        route("schedule","予定一覧","自分の予定を検索・変更・復元");
        route("palette","配色","パステルなど5つのテーマ");
        route("settings","設定と共有","背景、ブラウザ、資料の共有");
        route("development","開発状況","ロードマップと公開Issue");
        put(content,"p","承認や検査結果は依頼主と受付のDMに届きます。同席者は依頼の下の「返信」から進捗を読めます。","gc-note");
    }
    function library() {
        const catalog=ghostSkills();
        heading("スキル","依頼文のひな形を選び、【 】の部分を書き換えて使います。");
        const filters = put(content,"div","","gc-filters");
        const search = put(filters,"input");
        search.type = "search";
        search.placeholder = "スキルを検索";
        search.setAttribute("aria-label", "スキルを検索");
        const select = put(filters,"select");
        select.setAttribute("aria-label","担当で絞り込む");
        put(select,"option","すべての担当").value = "";
        for(const [key,name] of Object.entries(roles)) {
            put(select,"option",name+"・"+labels[key]).value=key;
        }
        const summary = put(content,"div","","gc-count");
        summary.setAttribute("role","status");
        const rows=put(content,"div","","gc-skill-list");
        function draw() {
            rows.replaceChildren();
            const q=search.value.trim();
            const matches=catalog.search(q, select.value);
            summary.textContent=matches.length ? matches.length+"件のスキル" : "一致するスキルはありません。検索語を短くするか担当を変えてください。";
            for(const item of matches) {
                const card=put(rows,"details","","gc-skill");
                card.dataset.id=item.id;
                const title=put(card,"summary");
                const role=put(title,"span",roles[item.role],"gc-member");
                role.dataset.role=item.role;
                put(title,"strong",item.title);
                const body=put(card,"div","","gc-skill-body");
                put(body,"p",item.brief);
                put(body,"p","@"+roles[item.role]+" "+item.instructions,"gc-template");
                link(body,"出典　"+item.source+"  ↗","blob/develop/"+item.source);
                put(body,"small","ひな形 v"+item.version);
                if (canDraft) {
                    const draft=make(body,"下書きに入れる",()=>insert(item.role,item.instructions),"gc-primary");
                    draft.dataset.insert=item.id;
                } else {
                    put(body,"p",inThread
                        ? "スレッドを閉じ、部屋の上のGhostからスキルを選ぶと、空の投稿欄に下書きを入れられます。"
                        : "下書きを作れるのは、登録された部屋の依頼主です。","gc-note");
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
    function settings() {
        heading("設定と共有","配色と背景はブラウザごとに変更できます。");
        const bar=put(content,"div","","gc-settings");
        make(bar,"配色を選ぶ",()=>show("palette"));
        make(bar,"案内で背景を切り替える",guide);
        put(content,"h3","ブラウザで読む資料");
        put(content,"p","ブラウザ担当のPCで ghostco panel を起動し、そのPCに表示されたアドレスを開きます。そこで登録先や共有の許可・撤回を設定します。");
        put(content,"p","変更後は新しいDMで !profile を選び、同じスレッドで !check を送って確認してください。");
        link(content,"設定と共有撤回の手順 ↗","blob/develop/docs/browser.md");
    }
    function development() {
        heading("開発状況","公開中のGitHubで計画と検証の進み具合を確認できます。リンクは新しいタブで開きます。");
        const list=put(content,"div","","gc-settings");
        for (const [title,path] of [["公開した版","releases"],["開発ロードマップ","blob/develop/docs/roadmap.md"],
            ["開発タスク一覧","blob/develop/docs/tasks.md"],["未完了のIssue","issues"],["マイルストーン","milestones"],
            ["検証の記録","blob/develop/docs/verification.md"]]) link(list,title+" ↗",path);
    }
    function structure() {
        heading("組織図","社長1人とAI社員4人。受付から調査、開発、検査へ引き継ぎます。");
        const chart=put(content,"ol","","gc-org");
        for (const [key,title,text] of [
            ["ceo","社長（人間）","仕事を依頼し、開発と検査を別々に承認します。修正案の採否も決めます。"],
            ["coordinator",team[0]+"（受付）","依頼を振り分け、社長のDMに承認依頼と結果を届けます。"],
            ["research",team[1]+"（調査）","登録した資料から根拠を集め、開発に渡します。"],
            ["dev",team[2]+"（開発）","修正案を作り、検査する版を固定します。"],
            ["qa",team[3]+"（検査）","別の環境で検査し、問題があれば開発に戻します。"]
        ]) {
            const row=put(chart,"li");
            row.dataset.role = key;
            if (key === "ceo") {
                put(row,"span","♛","gc-crown").setAttribute("aria-hidden","true");
            } else portrait(row, key);
            const info=put(row,"div");
            put(info,"strong",title);
            put(info,"span",text);
        }
        put(content,"p","同席者は進捗を確認できます。実行の承認は依頼主だけに届きます。採用を記録しても、元のファイルは変わりません。","gc-note");
        make(content,"担当を選ぶ",()=>show("assign"),"gc-primary");
    }
    return {home, skills:library, settings, development, structure};
}
