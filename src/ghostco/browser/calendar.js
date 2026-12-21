// Private planning is independent of the job queue. Only an explicit draft
// action can copy a title and an occurrence's start time to the current room.
function calendarCount(n, unit) {
    return n + " " + unit + (n === 1 ? "" : "s");
}

function scheduleStateText(showCancelled, en) {
    return en ? (showCancelled ? "Showing: Canceled plans" : "Showing: Active plans") :
        (showCancelled ? "表示中：取消済みの予定" : "表示中：有効な予定");
}

function scheduleToggleText(showCancelled, en) {
    return en ? (showCancelled ? "Show active plans" : "Show canceled plans") :
        (showCancelled ? "有効な予定を表示" : "取消済みの予定を表示");
}

function calendarStateText(mode, en) {
    const names = en ? {day:"Day view", week:"Week view", month:"Month view", year:"Year view"} :
        {day:"日表示", week:"週表示", month:"月表示", year:"年表示"};
    return en ? "Showing: " + names[mode] : "表示中：" + names[mode];
}

function calendarLoadErrorText(error, en) {
    if (["team", "site", "origin"].includes(error?.message)) {
        return en ? "Plans are unavailable here. Open this team from the approved Mattermost site. " +
            "This page is not an allowed plan destination; ask your administrator for the managed site link." :
            "この画面は予定の管理先として許可されていません。管理者が案内するチームのMattermost画面から開いてください。";
    }
    return en ? "Open a team and check your connection and sign-in. Saved plans have not changed." :
        "チームを開き、接続とログイン状態を確認してください。保存済みの予定は変更していません。";
}

function ghostSiteBase(location, teams) {
    const team = teams?.teams?.[teams.currentTeamId]?.name;
    if (!/^[a-z0-9][a-z0-9-]{0,63}$/.test(team || "")) throw new Error("team");
    const marker = "/" + team + "/";
    const ix = location.pathname.lastIndexOf(marker);
    const prefix = location.pathname.slice(0, ix);
    if (ix < 0 || !/^(?:\/[\w.-]+)*$/.test(prefix) ||
            prefix.split("/").some(p => p === "." || p === "..")) throw new Error("site");
    const site = new URL(location.origin);
    if (site.origin !== location.origin || !(site.protocol === "https:" ||
            (site.protocol === "http:" && ["127.0.0.1","[::1]","localhost"].includes(site.hostname)))) {
        throw new Error("origin");
    }
    return site.origin + prefix;
}

function openPlanner(options, initial) {
    const {content, put, make, entities, current, insert, canDraft, inThread, team, work, fail} = options;
    const en = options.lang === "en";
    const tr = (ja, english) => en ? english : ja;
    const agenda = ghostAgenda(), periods = ghostPeriods(agenda), fields = ghostPlanFields(agenda);
    const uid = entities().users.currentUserId;
    const teamId = entities().teams.currentTeamId;
    const channelId = entities().channels?.currentChannelId;
    let department = false, departmentName = "";
    const shell = put(content,"section","","gc-planner");
    const live = () => shell.isConnected && work.open && current() && uid === entities().users.currentUserId &&
        teamId === entities().teams.currentTeamId && entities().channels?.currentChannelId === channelId;
    const roles = {all:tr("みんな","Everyone"), research:team[1], dev:team[2], qa:team[3]};
    const labels = {day:tr("日","Day"),week:tr("週","Week"),month:tr("月","Month"),year:tr("年","Year")};
    const types = {task:tr("タスク","Task"), reminder:tr("メモ","Reminder"),goal:tr("目標","Goal")};
    const repeats = {none:tr("繰り返さない","Once"),daily:tr("毎日","Daily"),weekly:tr("毎週","Weekly")};
    let section = initial, mode = "month", day = agenda.today(), items = [], plans, saving = false;
    let showCancelled = false, term = "", pageIndex = 0;
    const iso = value => value.slice(0,10);
    const dateLabel = (d, opts) => new Intl.DateTimeFormat(en ? "en-US" : "ja-JP",
        {timeZone:"UTC", ...opts}).format(new Date(d + "T00:00:00Z"));
    const long = d => dateLabel(d,{year:"numeric",month:"short",day:"numeric",weekday:"short"});
    const active = (el, state) => el.setAttribute("aria-pressed", String(state));
    function goFocus() {
        work.scrollTop = 0;
        shell.querySelector("h3")?.focus({preventScroll:true});
    }
    function reset(title) {
        shell.replaceChildren();
        fail("");
        const heading=put(shell,"h3",title);
        heading.tabIndex=-1;
        goFocus();
    }
    function group(parent, cls="") { return put(parent,"div","","gc-plan-tools "+cls); }
    function button(parent, name, fn, key, cls="") {
        const node=make(parent,name,() => {
            if (!node.isConnected || !live() || saving) return;
            fn();
        },cls);
        node.dataset.action=key;
        return node;
    }
    function loadError(error, uncertain = false) {
        reset(tr("予定を開けません","Plans are unavailable"));
        put(shell,"p",uncertain ? tr("部署の予定の保存結果を確認できません。再読み込みしてください。",
            "Could not verify the department plan update. Reload to check.") : calendarLoadErrorText(error,en));
        button(shell,tr("再読み込み","Reload"),load,"reload");
        if (department) button(shell,tr("個人共通","Personal"),()=>switchScope(false),"scope-common");
    }
    function privateRoom() {
        const room = entities().channels?.channels?.[channelId];
        return live() && /^[a-z0-9]{26}$/.test(channelId) && room?.id === channelId &&
            room.type === "P" && room.team_id === teamId;
    }
    async function registered() {
        try {
            if (!privateRoom() || typeof ghostDepartments !== "function") return false;
            const result = await ghostDepartments(ghostSiteBase(location, entities().teams),teamId,privateRoom);
            if (!privateRoom() || result.team_id !== teamId) return false;
            const matches = result.channels.filter(c=>c.id === channelId);
            if (matches.length !== 1 || matches[0].registered !== true) return false;
            departmentName = matches[0].display_name || matches[0].name;
            return true;
        } catch { return false; }
    }
    function switchScope(value) {
        if (department === value) return;
        department = value;
        term = "";
        pageIndex = 0;
        showCancelled = false;
        load();
    }
    async function load() {
        items = [];
        plans = null;
        reset(tr("予定を読み込んでいます…","Loading plans…"));
        try {
            const site = ghostSiteBase(location, entities().teams);
            const client = ghostPreferencesClient(site);
            plans = ghostPlans(client,uid,()=>live() ? entities().users.currentUserId : "",agenda.validate,department ? {id:channelId,registered} : null);
            // The dialog is opened after its content is assembled.
            await Promise.resolve();
            if (!live()) return;
            const data = await plans.load();
            if (live()) { items = data; draw(); }
        } catch (error) { if (live()) loadError(error); }
    }
    async function persist(record) {
        if (saving || !live()) return;
        saving=true;
        const controls=[...shell.querySelectorAll("button,input,select,textarea")].filter(n=>!n.disabled);
        for (const node of controls) node.disabled=true;
        shell.setAttribute("aria-busy","true");
        try {
            const saved = await plans.save(record);
            if (!live()) return;
            items = items.filter(it=>it.id!==saved.id).concat(saved);
            if (!saved.deleted) day=iso(saved.start);
            section = saved.deleted ? "schedule" : section;
            showCancelled = saved.deleted;
            term = "";
            pageIndex = 0;
            draw();
            fail(saved.deleted ? tr("取り消しました。一覧から復元できます。","Canceled. You can restore it from Schedule.") :
                tr("本人の設定に保存しました。","Saved to your preferences."));
        } catch {
            if (live()) {
                if (department && !await registered()) {
                    if (live()) loadError(null,true);
                    return;
                }
                if (!live()) return;
                fail(tr("更新を確認できません。入力を控えて再読み込みし、保存済みの版と件数を確認してください。",
                    "We could not verify this update. Copy your changes and reload to check the saved version and plan limit."));
                if (!shell.querySelector('[data-action="reload"]')) button(shell,tr("再読み込み","Reload"),load,"reload");
            }
        } finally {
            saving=false;
            shell.removeAttribute("aria-busy");
            for (const node of controls) node.disabled=false;
        }
    }
    function newItem() {
        if (items.length >= 100) return fail(tr("取り消し分を含め100件までです。","You can store up to 100 plans, including canceled plans."));
        const id = [...crypto.getRandomValues(new Uint8Array(8))].map(b=>b.toString(16).padStart(2,"0")).join("");
        edit(fields.create(id,day));
    }
    function scopeLabel() {
        if (department) put(shell,"p",departmentName+" · "+tr("自分だけ","Only me"),"gc-plan-scope");
    }
    function draw() {
        reset(section==="schedule"?tr("予定一覧","Schedule"):tr("カレンダー","Calendar"));
        scopeLabel();
        if (department || privateRoom()) {
            const choices = group(shell,"gc-plan-scopes");
            choices.hidden = true;
            function showChoices() {
                if (!choices.isConnected || !privateRoom()) return;
                choices.hidden = false;
                active(button(choices,tr("個人共通","Personal"),()=>switchScope(false),"scope-common"),!department);
                active(button(choices,tr("この部署での自分の予定","My plans in this department"),
                    ()=>switchScope(true),"scope-department"),department);
            }
            if (department) showChoices();
            else registered().then(ok=>{ if (ok) showChoices(); });
        }
        const toolbar = group(shell,"gc-plan-nav");
        for (const [key,name] of [["calendar",tr("カレンダー","Calendar")],["schedule",tr("予定一覧","Schedule")]]) {
            active(button(toolbar,name,()=>{section=key; pageIndex=0; draw();},key),section===key);
        }
        button(toolbar,tr("＋ 予定","＋ Add"),newItem,"new","gc-primary");
        put(shell,"p",tr("自分の予定 · 日本時間（JST）　自動送信・自動実行はありません。",
            "Personal plans · Japan time (JST). No automatic messages or runs."),"gc-note");
        if (section === "schedule") schedule();
        else calendar();
    }
    function pick(next, nextMode) {
        if (next < "1900-01-01" || next > "2100-12-31") return;
        day=next;
        if (nextMode) mode=nextMode;
        pageIndex=0;
        draw();
    }
    function calendar() {
        const bar = group(shell,"gc-modes");
        for (const [key,name] of Object.entries(labels)) active(button(bar,name,()=>pick(day,key),key),key===mode);
        const state=put(shell,"span",calendarStateText(mode,en),"gc-view-state");
        state.setAttribute("role","status");
        const nav = group(shell,"gc-dates");
        const {from,to}=periods.range(day,mode);
        const caption = mode==="year"?day.slice(0,4) :
            mode==="month"?dateLabel(day,{year:"numeric",month:"long"}) :
            mode==="day"?long(day):from.slice(5)+" – "+agenda.shift(to,-1).slice(5);
        const move = step => pick(periods.move(day,mode,step));
        button(nav,"‹",()=>move(-1),"previous").setAttribute("aria-label",tr("前へ","Previous"));
        put(nav,"strong",caption);
        button(nav,"›",()=>move(1),"next").setAttribute("aria-label",tr("次へ","Next"));
        button(nav,tr("今日","Today"),()=>pick(agenda.today()),"today");
        if(mode==="year") {
            const months=put(shell,"div","","gc-years");
            const counts=periods.counts(items,from,to);
            for(let i=1;i<=12;i++) {
                const month=day.slice(0,4)+"-"+String(i).padStart(2,"0")+"-01";
                const occupied=[...counts].filter(([d,n])=>d.slice(0,7)===month.slice(0,7)&&n).length;
                const cell=button(months,dateLabel(month,{month:"short"}),()=>pick(month,"month"),"choose-month");
                put(cell,"small",en?calendarCount(occupied, "day"):occupied+"日");
                cell.dataset.month=month.slice(0,7);
            }
            return;
        }
        if(mode!=="day") {
            const grid=put(shell,"div","","gc-date-grid");
            const days = mode==="month"?agenda.grid(day):Array.from({length:7},(_,i)=>agenda.shift(from,i));
            const counts=periods.counts(items,days[0],agenda.shift(days.at(-1),1));
            const weekdays=en?["M","T","W","T","F","S","S"]:["月","火","水","木","金","土","日"];
            for(const d of weekdays) put(grid,"small",d);
            for(const d of days) {
                const date=button(grid,String(+d.slice(8)),()=>{
                    pick(d);
                    // Redrawing replaces the focused button. Keep the chosen date
                    // keyboard-accessible and reveal its first plan on short screens.
                    const selected=shell.querySelector(".gc-date-grid [aria-pressed=true]");
                    selected?.focus({preventScroll:true});
                    const first=shell.querySelector(".gc-plan-row");
                    if (first && first.getBoundingClientRect().bottom > work.getBoundingClientRect().bottom - 8) {
                        first.scrollIntoView({block:"nearest",behavior:"instant"});
                    }
                },"date");
                date.dataset.day=d;
                if(d<"1900-01-01" || d>"2100-12-31") date.disabled=true;
                if (mode==="month"&& d.slice(0,7)!==day.slice(0,7)) date.classList.add("gc-adjacent");
                if (d===agenda.today()) date.setAttribute("aria-current","date");
                const count=counts.get(d);
                date.setAttribute("aria-label",long(d)+(en?" · "+calendarCount(count, "plan"):"　"+count+"件"));
                if (count) date.classList.add("gc-marked");
                active(date,d===day);
            }
            put(shell,"h4", long(day));
        }
        const list=agenda.occurrences(items,day,agenda.shift(day,1));
        if (!list.length) put(shell,"p",tr("この日の予定はありません。","Nothing planned for this day."),"gc-note");
        for (const event of list) itemRow(shell,event);
    }
    function schedule() {
        const top=group(shell);
        const query=put(top,"input");
        query.type="search";
        query.value=term;
        query.placeholder=tr("件名を検索","Search titles");
        query.setAttribute("aria-label",query.placeholder);
        put(top,"span",scheduleStateText(showCancelled,en),"gc-view-state").setAttribute("role","status");
        active(button(top,scheduleToggleText(showCancelled,en),()=>{
            showCancelled=!showCancelled;
            pageIndex=0;
            term="";
            draw();
        },"canceled"),showCancelled);
        const container=put(shell,"div","","gc-plan-list");
        function list() {
            const needle=term.trim().normalize("NFKC").toLowerCase();
            const matched=items.filter(item => item.deleted===showCancelled &&
                item.title.normalize("NFKC").toLowerCase().includes(needle));
            const today=agenda.today();
            function first(it) {
                if (it.deleted || it.repeat==="none" || it.start >= today) return it;
                return agenda.occurrences([it],today,agenda.shift(today,8))[0] || it;
            }
            const rows=matched.map(first);
            rows.sort((a,b) => {
                const diff=Number(a.end<=today+"T00:00")-Number(b.end<=today+"T00:00");
                return diff || a.start.localeCompare(b.start);
            });
            container.replaceChildren();
            const status=put(container,"p",en?calendarCount(rows.length, "plan")+" · one row per series":rows.length+"件　繰り返しは1件にまとめて表示","gc-count");
            status.setAttribute("role","status");
            for(const row of rows.slice(pageIndex*10,pageIndex*10+10)) itemRow(container,row);
            const controls=group(container);
            if(pageIndex) button(controls,tr("前の10件","Previous 10"),()=>{pageIndex--;list();goFocus();},"prev-page");
            if((pageIndex+1)*10<rows.length) button(controls,tr("次の10件","Next 10"),()=>{pageIndex++;list();goFocus();},"next-page");
        }
        query.addEventListener("input",()=>{term=query.value;pageIndex=0;list();});
        list();
    }
    function interval(event) {
        const endDay=event.allDay ? agenda.shift(iso(event.end),-1):iso(event.end);
        return event.allDay ? iso(event.start)+(endDay===iso(event.start)?"":" – "+endDay)+tr(" 終日"," All day")
            : event.start.replace("T"," ")+" – "+(endDay===iso(event.start)?event.end.slice(11):event.end.replace("T"," "));
    }
    function itemRow(parent, event) {
        const base=items.find(it=>it.id===event.id);
        const tile=button(parent,"",()=>detail(event,base),"details","gc-plan-row");
        tile.dataset.role=event.role;
        put(tile,"strong",event.title);
        put(tile,"span",interval(event));
        put(tile,"small",[roles[event.role],types[event.kind],repeats[event.repeat]].join(" · "));
    }
    function detail(event, base) {
        reset(event.title);
        scopeLabel();
        put(shell,"p",interval(event)+" JST");
        put(shell,"p",[roles[event.role],types[event.kind],repeats[event.repeat]].join(" · "),"gc-count");
        if (event.note) put(shell,"p",event.note,"gc-memo");
        if (base.repeat!=="none") put(shell,"p",tr("繰り返しの編集・移動・取消は初回からシリーズ全体に反映します。",
            "Changes, moves and cancellations apply to the entire series from the first date."),"gc-note");
        const commands=group(shell);
        if (base.deleted) {
            button(commands,tr("復元","Restore"),()=>persist({...base,deleted:false}),"restore","gc-primary");
        } else {
            button(commands,tr("編集","Edit"),()=>edit(base),"edit","gc-primary");
            button(commands,tr("翌日に移動","Move one day"),()=>{
                try { persist(fields.move(base,1)); }
                catch { fail(tr("移動できる日付の範囲を超えます。","The target date is outside the supported range.")); }
            },"postpone");
            button(commands,tr("予定を取り消す","Cancel plan"),()=>{
                const confirm=group(shell,"gc-confirm");
                commands.remove();
                put(confirm,"p",tr("この予定を取り消しますか？ 後から復元できます。","Cancel this plan? You can restore it later."));
                button(confirm,tr("取り消す","Confirm cancellation"),()=>persist({...base,deleted:true}),"confirm-cancel").focus();
                button(confirm,tr("戻る","Keep plan"),()=>detail(event,base),"keep");
            },"cancel");
            if (canDraft && !department) {
                try {
                    const message=fields.draft(event, options.lang);
                    put(shell,"p",tr("下書きには件名と開始日時が入ります。メモは入りません。",
                        "The draft includes the title and start time. Your note stays private."),"gc-note");
                    put(shell,"p",requestPrefix(base.role,team)+" "+message,"gc-template");
                    button(shell,tr("依頼の下書きに入れる","Prepare request"),()=>insert(base.role,message),"draft","gc-primary");
                } catch {
                    put(shell,"p",tr("件名のメンション、コマンド、リンクなどを取り除くと下書きにできます。",
                        "Remove mentions, commands and links from the title before preparing a draft."),"gc-note");
                }
            } else if (inThread) {
                put(shell,"p",tr("依頼の下書きはスレッドを閉じ、部屋の上のGhostから作ります。",
                    "Close the thread and open Ghost from the room header to prepare a request."),"gc-note");
            }
        }
        button(shell,tr("一覧に戻る","Back to plans"),draw,"back");
    }
    function edit(original) {
        reset(original.revision ? tr("予定を編集","Edit plan"):tr("予定を追加","New plan"));
        scopeLabel();
        put(shell,"p",tr("日本時間（JST）で入力します。予定とメモは本人のMattermost設定に保存します。",
            "Use Japan time (JST). Plans and notes are saved in your own Mattermost preferences."),"gc-note");
        const form=put(shell,"form","","gc-plan-form");
        const controls=put(form,"div","","gc-plan-fields");
        // Native focus can stop with only the first line of a textarea in view.
        controls.addEventListener("focusin", event=>{
            event.target.scrollIntoView({block:"nearest",inline:"nearest",behavior:"instant"});
        });
        const input={};
        let draftFields=fields.formFields(original);
        function field(name,label,type,value,choices) {
            const tag=put(controls,"label");
            tag.dataset.field=name;
            put(tag,"span",label);
            const el=put(tag,choices?"select":type==="textarea"?"textarea":"input");
            input[name]=el;
            if (choices) for (const [key,text] of Object.entries(choices)) put(el,"option",text).value=key;
            else if (type!=="textarea") el.type=type;
            if (type==="checkbox") el.checked=value;
            else el.value=value;
            if (type==="date") { el.min="1900-01-01";el.max="2100-12-31"; }
            if (type!=="checkbox" && type!=="textarea") el.required=true;
            el.name=name;
            return el;
        }
        field("title",tr("件名","Title"),"text",draftFields.title).maxLength=160;
        field("kind",tr("種類","Type"),null,draftFields.kind,types);
        field("role",tr("依頼先の候補","Proposed teammate"),null,draftFields.role,roles);
        field("allDay",tr("終日","All day"),"checkbox",draftFields.allDay);
        field("startDate",tr("開始日","Start date"),"date",draftFields.startDate);
        field("startTime",tr("開始時刻","Start time"),"time",draftFields.startTime);
        field("endDate",tr("終了日","End date"),"date",draftFields.endDate);
        field("endTime",tr("終了時刻","End time"),"time",draftFields.endTime);
        field("repeat",tr("繰り返し","Repeat"),null,draftFields.repeat,repeats);
        field("note",tr("自分用のメモ","Private note"),"textarea",draftFields.note).maxLength=3000;
        function toggle() {
            for (const el of [input.startTime,input.endTime]) {
                el.disabled=input.allDay.checked; el.parentElement.hidden=el.disabled;
            }
        }
        input.allDay.addEventListener("change",()=>{
            draftFields={...draftFields,allDay:input.allDay.checked};
            toggle();
        });
        toggle();
        function syncStart(name) {
            const next=fields.shiftStart(draftFields,{[name]:input[name].value});
            if (!next) return;
            draftFields=next;
            for (const key of ["endDate","endTime"]) {
                if (input[key].value !== next[key]) input[key].value=next[key];
            }
        }
        function syncEnd(name) {
            const next=fields.endChanged(draftFields,{[name]:input[name].value});
            if (next) draftFields=next;
        }
        for (const name of ["startDate","startTime"]) {
            input[name].addEventListener("input",()=>syncStart(name));
            input[name].addEventListener("change",()=>syncStart(name));
        }
        for (const name of ["endDate","endTime"]) {
            input[name].addEventListener("input",()=>syncEnd(name));
            input[name].addEventListener("change",()=>syncEnd(name));
        }
        const actions=group(form,"gc-plan-actions");
        const save=put(actions,"button",tr("保存","Save"),"gc-primary");
        save.type="submit";
        save.dataset.action="save";
        button(actions,tr("変更を破棄","Discard changes"),draw,"discard");
        form.addEventListener("submit",event=>{
            event.preventDefault();
            if (!form.isConnected || saving || !live()) return;
            const data=Object.fromEntries(Object.entries(input).map(([k,v])=>[k,k==="allDay"?v.checked:v.value]));
            data.title=data.title.trim();
            try { persist(fields.read(original,data)); }
            catch(error) {
                fail(en?"Check the title (1–80 characters), note (up to 1,500), end time and repeat interval.":error.message);
            }
        });
    }
    load();
}
