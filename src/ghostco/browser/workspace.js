// The workspace shares the current Mattermost session, including personal preferences.
function mountWorkspace(registry, store, openGuide, logo, covers) {
    const doc = document;
    const entities = () => store.getState().entities;
    const channel = () => {
        const {channels} = entities();
        return channels.channels[channels.currentChannelId];
    };
    const allowed = c => c && isId(c.id) && !c.delete_at && ["G", "P"].includes(c.type);
    const edit = new Map();
    const {useLayoutEffect} = window.React;
    // A plugin item in each editor gives us Mattermost's own draft update function.
    // No synthetic keystrokes or post submission. Do not register in edit or reply boxes.
    function DraftBridge({draft, updateText}) {
        useLayoutEffect(() => {
            if (!draft || draft.rootId || draft.id || !isId(draft.channelId)) return;
            const binding = {draft, updateText};
            edit.set(draft.channelId, binding);
            return () => {
                if (edit.get(draft.channelId) === binding) edit.delete(draft.channelId);
            };
        }, [draft, updateText]);
        return null;
    }
    registry.registerPostEditorActionComponent(DraftBridge);

    function activeCases(c) {
        if (!allowed(c)) return [];
        const e = entities();
        const cases = new Map();
        for (const p of Object.values(e.posts.posts)) {
            if (p?.channel_id !== c.id || !isId(p.root_id) || !isId(p.id) || p.edit_at ||
                p.delete_at || !isId(p.props?.ghostco_owner) || p.props?.from_webhook ||
                !e.users.profiles[p.user_id]?.is_bot || !Number.isSafeInteger(p.create_at)) continue;
            const ticket = p.message.match(/\bG-[0-9A-F]{4}-[0-9A-F]{4}\b/);
            if (!ticket) continue;
            const parent = e.posts.posts[p.root_id];
            if (parent && (parent.delete_at || parent.edit_at || parent.root_id ||
                parent.channel_id !== c.id || parent.user_id !== p.props.ghostco_owner)) continue;
            const previous = cases.get(p.root_id);
            if (!previous || previous.post.create_at <= p.create_at) {
                cases.set(p.root_id, {post: p, ticket: ticket[0], parent});
            }
        }
        return Array.from(cases.values()).sort((a, b) => b.post.create_at - a.post.create_at);
    }

    const mark = (node, cls) => {
        const el = put(node, "img", "", cls);
        el.alt = "";
        el.src = logo;
        el.width = 38;
        el.height = 30;
        return el;
    };
    const roleIcons = __GHOST_BADGES__;
    const portrait = (parent, role) => {
        const icon = put(parent, "img", "", "gc-portrait");
        icon.src = roleIcons[role === "all" ? "coordinator" : role];
        icon.alt = "";
        icon.width = icon.height = 40;
    };
    const make = (parent, label, action, cls) => {
        const btn = put(parent, "button", label, cls);
        btn.type = "button";
        btn.addEventListener("click", action);
        return btn;
    };
    const work = put(doc.body, "dialog", "", "gc-workspace");
    work.id = "gc-workspace";
    work.lang = ghostLanguage();
    work.setAttribute("aria-labelledby", "gc-work-heading");
    const header = put(work, "div", "", "gc-dialog-head");
    mark(header, "gc-brand-icon");
    const heading = put(header, "h2");
    heading.id = "gc-work-heading";
    const language = make(header, "", switchLanguage, "gc-language");
    const close = make(header, tr("閉じる", "Close"), () => work.close(), "gc-dismiss");
    const tabs = put(work, "nav", "", "gc-tabs");
    tabs.setAttribute("aria-label", "Ghost Company");
    const content = put(work, "div", "", "gc-body");
    const feedback = put(work, "p", "", "gc-feedback");
    feedback.setAttribute("role", "status");
    const fail = message => {feedback.textContent = message;};

    const palettes = () => [
        ["pastel", tr("パステル", "Pastel"), tr("壁紙のクリーム色に、淡い紫とピーチを添えて", "Cream, lavender and peach from the wallpaper")],
        ["violet", tr("すみれ", "Violet"), tr("藍色の背景に、桃色のアクセント", "Indigo with peach accents")],
        ["mint", tr("ミント", "Mint"), tr("深緑の背景に、明るいミント", "Deep green with fresh mint")],
        ["apricot", tr("あんず", "Apricot"), tr("赤茶の背景に、淡い黄色", "Terracotta with pale yellow")],
        ["native", tr("Mattermost標準", "Mattermost"), tr("元のテーマに戻す", "Restore your original theme")],
    ];
    const paletteKey = pluginId + ".palette.v1";
    let palette = "pastel";
    function applyPalette(choice) {
        if (!palettes().some(p => p[0] === choice)) return;
        palette = choice;
        doc.documentElement.dataset.gcPalette = choice;
        doc.documentElement.classList.toggle("gc-tinted", choice !== "native");
    }
    try {
        const saved = window.localStorage.getItem(paletteKey);
        if (palettes().some(p => p[0] === saved)) palette = saved;
    } catch { /* A site can block access to the preference. */ }
    applyPalette(palette);

    function appearance() {
        put(content, "p", tr("画面の配色を選びます。背景の柄は「案内」から別に切り替えられます。", "Choose your colors. Use Guide to turn the wallpaper on or off."));
        const group = put(content, "div", "", "gc-color-options");
        group.setAttribute("role", "group");
        group.setAttribute("aria-label", tr("配色", "Colors"));
        function select(choice) {
            applyPalette(choice);
            for (const b of group.children) {
                b.setAttribute("aria-pressed", String(b.dataset.swatch === palette));
            }
            try {
                window.localStorage.setItem(paletteKey, choice);
                fail(tr("このブラウザに配色を保存しました。", "Colors saved in this browser."));
            } catch { fail(tr("このタブの配色を変更しました。保存はできませんでした。", "Colors changed for this tab. The browser could not save your choice.")); }
        }
        for (const [id, title, note] of palettes()) {
            const b = make(group, "", () => select(id), "gc-color-option");
            b.dataset.swatch = id;
            b.setAttribute("aria-pressed", String(palette === id));
            put(b, "span", "", "gc-sample").setAttribute("aria-hidden", "true");
            const caption = put(b, "span");
            put(caption, "strong", title);
            put(caption, "small", note);
            put(b, "span", "✓", "gc-chosen").setAttribute("aria-hidden", "true");
        }
        put(content, "p", tr("配色はこのサイトを開いたブラウザごとに保存します。ほかの利用者の端末には影響しません。", "Colors apply to this site in this browser. Other devices keep their own settings."), "gc-note");
    }

    function prepare(c, prefix, body = "") {
        if (!allowed(c) || c.id !== channel()?.id) return fail(tr("依頼する部屋に戻ってください。", "Return to the room for this request."));
        const editor = edit.get(c.id);
        const box = doc.querySelector("#create_post #post_textbox");
        const bounds = box?.getBoundingClientRect();
        const inRoom = bounds?.width && bounds.left >= 0 && bounds.x < innerWidth &&
            !(matchMedia("(max-width: 768px)").matches && doc.querySelector("#sidebar-right.is-open"));
        if (!editor || !box || box.disabled || box.readOnly || !inRoom) {
            return fail(tr("部屋の投稿欄を開き、先頭に「" + prefix + "」と入力してください。", "Open the main room composer and start with " + prefix + "."));
        }
        const {draft, updateText} = editor;
        if (draft.rootId || draft.channelId !== c.id || draft.message !== box.value ||
            draft.fileInfos?.length || draft.uploadsInProgress?.length || !box.matches("textarea")) {
            return fail(tr("下書きや添付を確認してください。内容は変えていません。", "Check the draft and attachments. Your draft is unchanged."));
        }
        if (/^\s*(?:[@＠!／/]|指示[：:]|(?:みんな|全員)(?:へ)?[、,：:\s])/.test(box.value)) {
            return fail(tr("すでに宛先やコマンドがあります。投稿欄で先頭を確認してください。", "Your draft already starts with a recipient or command. Check it before sending."));
        }
        if (body && draft.message !== "") return fail(tr("下書きに入力済みの文章があります。内容は変えていません。", "The composer already contains a draft. Your text is unchanged."));
        const next = prefix + " " + (body || draft.message);
        if (next.length > 10000) return fail(tr("下書きが長いため、投稿欄で宛先を入力してください。", "This draft is too long. Add the recipient in the composer."));
        updateText(next);
        work.close();
        requestAnimationFrame(() => {
            if (channel()?.id !== c.id || !box.isConnected) return;
            box.focus();
            if (box.value === next) box.setSelectionRange(next.length, next.length);
        });
    }

    function peopleFor(items) {
        const people = items[0]?.post.props.ghostco_people?.split?.("|");
        return people?.length === 4 && people.every(n => /^[ぁ-ゖァ-ヶー]{2,10}$/.test(n))
            ? people : ["リン", "シオリ", "タクミ", "ミオ"];
    }
    function assign(c, items) {
        const coordinator = peopleFor(items)[0];
        if (c?.type === "D" || allowed(c)) {
            put(content, "p", tr(
                "受付だけに相談するには、"+coordinator+"とのDMで「"+coordinator+"、」から新しい質問を始めます。接続先は !models で確認できます。",
                "For an answer from "+displayName(coordinator)+" alone, start a new post in their DM with “"+displayName(coordinator)+", ”. Use !models to see the assigned connection."
            ), "gc-note");
        }
        if (!allowed(c)) {
            put(content, "p", tr("仕事を頼むには、登録した非公開チャンネルかグループDMを開いてください。", "Open a registered private channel or group DM to request work."));
            return;
        }
        const newest = items[0]?.post;
        const owner = newest?.props.ghostco_owner;
        const mine = !owner || owner === entities().users.currentUserId;
        const inReply = matchMedia("(max-width: 768px)").matches && doc.querySelector("#sidebar-right.is-open");
        const names = peopleFor(items);
        put(content, "p", mine ? (inReply
            ? tr("スレッドを閉じ、部屋の上にあるGhostから担当を選ぶと、下書きに宛先が入ります。", "Close this thread and tap Ghost at the top of the room to address your draft.")
            : tr("担当を選ぶと、部屋の下書きの先頭に宛先が入ります。内容を確認してから送信してください。", "Pick a teammate to address a draft in this room. Read it before sending."))
            : tr("依頼を送れるのは登録された依頼主です。進み具合は案件の「返信」で確認できます。", "Only the registered requester can assign work. Open the replies under a request to follow progress."));
        const list = put(content, "div", "", "gc-people");
        const options = [
            ["みんな", tr("チームに依頼", "Team"), tr("調査から修正・検査まで", "Research, development and testing"), "all"],
            [names[1], tr("調査", "Research"), tr("資料から原因と根拠を探す", "Investigate the registered material"), "research"],
            [names[2], tr("開発", "Development"), tr("修正案を作り、検査へ渡す", "Prepare a change for QA"), "dev"],
            [names[3], tr("検査", "QA"), tr("現在の基準版を検査する", "Run checks on the current baseline"), "qa"],
        ];
        for (const [name, role, note, id] of options) {
            const prefix = requestPrefix(id, names);
            const row = mine ? make(list, "", () => prepare(c, prefix), "gc-person")
                : put(list, "div", "", "gc-person");
            row.dataset.role = id;
            portrait(row, id);
            const who = put(row, "span");
            put(who, "strong", displayName(name) + tr("　"," · ") + role);
            put(who, "small", note);
            if (mine) put(row, "span", "＋", "gc-add").setAttribute("aria-hidden", "true");
        }
        put(content, "p", tr("受付は" + names[0] + "です。登録された部屋だけで受け付けます。承認と結果は依頼主のDMに届きます。",
            displayName(names[0]) + " takes requests in registered rooms and sends approvals and results to the requester by DM."), "gc-note");
    }

    function caseList(c, items) {
        const labels = {
            RECEIVED: tr("受付済み", "Received"), PLANNING: tr("作業中", "Planning"), WAITING: tr("承認待ち", "Awaiting approval"), RUNNING: tr("実行中", "Running"),
            DONE: tr("完了", "Done"), FAILED: tr("要確認", "Needs attention"), CANCELLED: tr("中止", "Stopped"), EXPIRED: tr("期限切れ", "Expired"), UNKNOWN: tr("確認中", "Checking"),
        };
        const stamp = new Intl.DateTimeFormat(tr("ja-JP","en-US"), {month: "numeric", day: "numeric",
            hour: "2-digit", minute: "2-digit", hour12: false});
        if (!items.length) {
            put(content, "h3", tr("表示できる案件はありません", "No cases to show"));
            put(content, "p", allowed(c) ? tr("相談への提案は元のスレッドに残ります。作業を依頼したら、その「返信」を開くと案件がここに並びます。", "Discussion proposals stay in the original thread. Open the replies under a work request to see the case here.")
                : tr("依頼した部屋を開いてから「案件」を選んでください。", "Go to the original room, then choose Cases."));
            return;
        }
        put(content, "p", tr("この部屋で読み込んだ案件を新しい順に表示しています。状態は通知時点のものです。", "Cases loaded in this room, newest first. Each status reflects the latest message shown."));
        const list = put(content, "div", "", "gc-cases");
        for (const {post, ticket, parent} of items.slice(0, 30)) {
            const row = put(list, "article", "", "gc-case");
            const line = put(row, "div", "", "gc-case-line");
            const state = post.props.ghostco_state;
            const badge = put(line, "strong", Object.hasOwn(labels,state) ? labels[state] : tr("進捗", "Progress"), "gc-state");
            if (Object.hasOwn(labels,state)) badge.dataset.state = state;
            put(line, "span", ticket);
            put(line, "time", stamp.format(post.create_at));
            if (parent?.message) put(row, "p", parent.message.split("\n")[0].slice(0, 85), "gc-subject");
            const links = put(row, "div", "", "gc-case-links");
            const e = entities();
            const team = e.teams.teams[e.teams.currentTeamId]?.name;
            const offset = location.pathname.lastIndexOf("/" + team + "/");
            if (team && /^[a-z0-9_-]+$/.test(team) && offset >= 0) {
                const link = put(links, "a", tr("部屋の返信へ", "Open room replies"));
                link.href = location.origin + location.pathname.slice(0, offset) + "/" + team + "/pl/" + post.id;
            }
            if (entry(e, post.id)) {
                make(links, tr("本人のDMを開く", "Open private thread"), async event => {
                    const btn = event.currentTarget;
                    btn.disabled = true;
                    try {
                        if (await openPrivate(store, post.id)) return;
                    } catch { /* Fall through to the manual route. */ }
                    btn.disabled = false;
                    fail(tr("受付のDMから「" + ticket + "」を探し、返信を開いてください。", "Find " + ticket + " in your coordinator DM and open the replies."));
                }, "gc-primary");
            }
        }
    }

    let scope;
    function forget() {
        scope = undefined;
        content.replaceChildren();
        feedback.textContent = "";
    }
    const unsubscribe = store.subscribe(() => {
        if (!scope || scope()) return;
        forget();
        if (work.open) work.close();
    });
    work.addEventListener("close", () => { if (!work.open) forget(); });
    let section = "home";
    function show(which, selection) {
        const refreshed = which === "desk" ? selection : undefined;
        section = which;
        content.removeAttribute("aria-busy");
        const c = channel();
        const items = activeCases(c);
        const uid = entities().users.currentUserId;
        const teamId = entities().teams.currentTeamId;
        // Mattermost may keep the channel cached after removing our membership.
        const joined = () => c && entities().channels.myMembers?.[c.id]?.user_id === uid;
        let seenMembership = joined();
        scope = () => {
            if (c?.id !== channel()?.id || uid !== entities().users.currentUserId ||
                teamId !== entities().teams.currentTeamId) return false;
            if (joined()) seenMembership = true;
            else if (seenMembership) return false;
            return true;
        };
        heading.textContent = c?.display_name && allowed(c) ? c.display_name : "Ghost Company";
        content.replaceChildren();
        feedback.textContent = "";
        for (const t of tabs.children) t.setAttribute("aria-pressed", String(t.dataset.tab === which));
        if (which === "palette") appearance();
        else if (which === "assign") assign(c, items);
        else if (which === "cases") caseList(c, items);
        else {
            const team = peopleFor(items);
            const writable = () => {
                if (!allowed(c) || c.id !== channel()?.id || !isId(uid) || entities().users.currentUserId !== uid) return false;
                const owner = activeCases(c)[0]?.post.props.ghostco_owner;
                return (!owner || owner === uid) && !(matchMedia("(max-width: 768px)").matches &&
                    doc.querySelector("#sidebar-right.is-open"));
            };
            const insert = (role,body) => {
                const target = {all:"みんな", research:team[1], dev:team[2], qa:team[3]};
                if (!Object.hasOwn(target,role) || !writable() || !body ||
                        peopleFor(activeCases(c)).some((v,i)=>v!==team[i])) {
                    return fail(tr("宛先か担当が変わりました。部屋からやり直してください。", "The recipient or assignment changed. Start again from the room."));
                }
                prepare(c,requestPrefix(role, team),body);
            };
            const inThread = allowed(c) && (!items[0] || items[0].post.props.ghostco_owner === uid) &&
                matchMedia("(max-width: 768px)").matches && !!doc.querySelector("#sidebar-right.is-open");
            const epoch = scope;
            const owned = () => scope === epoch && epoch() && section === which;
            const lookup = which === "desk" && allowed(c) && isId(uid);
            if (lookup && refreshed === undefined) {
                content.setAttribute("aria-busy","true");
                recentOwner(entities(),c.id).then(item => {
                    if (owned()) show("desk", item);
                }).catch(() => {
                    if (owned()) {
                        show("desk",null);
                        fail(tr("案件を取得できませんでした。受付のDMを確認してください。","Could not load cases. Check your coordinator DM."));
                    }
                });
            }
            const latest = lookup ? refreshed : items.find(item => entry(entities(),item.post.id));
            const ownerCase = latest ? {ticket:latest.ticket} : null;
            const openOwner = async event => {
                if (!latest || !owned() || (!lookup && !entry(entities(),latest.post.id))) return;
                const btn = event.currentTarget;
                btn.disabled = true;
                try {
                    if (await openPrivate(store,latest.post.id,lookup ? c.id : null)) return;
                } catch { /* Keep private post identifiers out of error messages. */ }
                if (!owned()) return;
                btn.disabled = false;
                fail(tr("受付のDMで案件番号を探し、返信を開いてください。", "Find the case number in your coordinator DM and open the replies."));
            };
            const options = {content, put, make, show, items, c, team:team.map(displayName), portrait, canDraft:writable(),
                covers:covers?.available(c) ? covers : null,
                ownerCase, openOwner, company:entities().teams.teams[teamId]?.display_name,
                inThread, insert, project, guide:showGuide, work, fail, entities, current:owned, lang:work.lang};
            if (lookup && refreshed === undefined) {
                const busy = put(content, "p", tr("この部屋の案件を確認しています…","Checking recent cases in this room…"), "gc-note");
                busy.setAttribute("role", "status");
            } else if (which === "covers" && options.covers) {
                openChannelCovers(options);
            } else if (which === "departments") {
                openDepartments({...options,hasDraft:()=>{
                    const draft = edit.get(c?.id)?.draft;
                    return !!(draft?.message || draft?.fileInfos?.length || draft?.uploadsInProgress?.length);
                }});
            } else if (which === "drive") openDrive(options,selection);
            else if (which === "calendar" || which === "schedule") openPlanner(options, which);
            else {
                const pages = companyPages(options);
                if (Object.hasOwn(pages,which)) pages[which]();
            }
        }
        if (!work.open) {
            work.showModal();
            close.focus();
        }
        work.scrollTop = 0;
    }
    registerRich(registry, store, localFrame, (postId, file) => {
        if (work.open || !work.isConnected) return;
        const state=entities();
        const fresh=fileLinks(state,state.posts.posts[postId]);
        if (linkedRow(fresh,file)) show("drive",file);
    });
    function showGuide() {
        if (work.open) work.close();
        openGuide();
    }
    const buttons = () => [
        [tr("会社", "Company"), "home", () => show("home"), "grid"],
        [tr("依頼", "Request"), "assign", () => show("assign"), "plus"],
        [tr("案件", "Cases"), "cases", () => show("cases"), "inbox"],
        [tr("案内", "Guide"), "help", showGuide, "help"],
        [tr("配色", "Colors"), "palette", () => show("palette"), "palette"],
        [tr("資料", "Drive"), "drive", () => show("drive"), "folder"],
    ];
    registry.registerChannelIntroButtonAction(
        window.React.createElement("img", {src: logo, width: 26, height: 20, alt: "", className: "gc-intro-link"}),
        showGuide, localizedLabel("担当と使い方", "Team and guide")
    );
    const globalNav = put(doc.createDocumentFragment(), "nav", "", "gc-bar");
    globalNav.setAttribute("aria-label", "Ghost Company");
    for (const [name, tab, action, icon] of buttons()) {
        const item = make(globalNav, "", action, "gc-command gc-" + tab);
        if (tab === "drive") item.dataset.gcDriveOpen = "";
        item.setAttribute("aria-haspopup", "dialog");
        item.setAttribute("aria-label", name);
        put(item, "i", "", "gc-glyph gc-" + icon + "-icon").setAttribute("aria-hidden", "true");
        put(item, "span", name);
        make(tabs, name, action, "gc-tab").dataset.tab = tab;
    }
    const fromGuide = make(doc.createDocumentFragment(), tr("配色を選ぶ", "Choose colors"), () => {
        const guide = doc.getElementById("ghostco-guide");
        if (guide.open) guide.close();
        show("palette");
    }, "gc-color-guide");
    doc.querySelector("#ghostco-guide label").before(fromGuide);
    const mobile = make(doc.createDocumentFragment(), "", () => show("home"), "gc-pocket");
    mobile.setAttribute("aria-label", tr("会社メニュー。案件・スキル・依頼・案内・配色", "Company menu. Cases, skills, requests, guide and colors"));
    mobile.setAttribute("aria-haspopup", "dialog");
    mark(mobile, "gc-brand-icon");
    put(mobile, "span", "Ghost");
    const mobileHome = mobile.cloneNode(true);
    mobileHome.addEventListener("click", () => show("home"));
    function localizeNavigation() {
        work.lang = globalNav.lang = ghostLanguage();
        close.textContent = tr("閉じる", "Close");
        language.lang = tr("en","ja");
        language.textContent = tr("English","日本語");
        language.setAttribute("aria-label", tr("Switch to English","日本語に切り替える"));
        for (const [title,id] of buttons()) {
            const command = globalNav.querySelector(".gc-" + id);
            command.querySelector("span").textContent = title;
            command.setAttribute("aria-label",title);
            command.title = title;
            tabs.querySelector('[data-tab="'+id+'"]').textContent = title;
        }
        fromGuide.textContent = tr("配色を選ぶ","Choose colors");
        for (const element of [mobile,mobileHome]) {
            element.setAttribute("aria-label",tr("会社メニュー。案件・スキル・依頼・案内・配色","Company menu. Cases, skills, requests, guide and colors"));
        }
    }
    function switchLanguage() {
        if (section === "covers" && work.querySelector(".gc-covers:is([data-draft=true],[aria-busy=true])")) {
            fail(tr("画像を保存するか、画面を閉じてから言語を切り替えてください。","Save the image or close the preview before changing languages."));
            return;
        }
        if (work.querySelector("form,[aria-busy=true]")) {
            fail(tr("入力中の予定を保存または破棄してから言語を切り替えます。","Save or discard the plan you are editing before switching languages."));
            return;
        }
        const stored = changeLanguage(tr("en", "ja"));
        localizeNavigation();
        show(section);
        language.focus({preventScroll:true});
        if (!stored) fail(tr("このタブだけで言語を変更しました。","Language changed for this tab only."));
    }
    localizeNavigation();
    const brand = put(doc.createDocumentFragment(), "span", "", "gc-wordmark");
    mark(brand, "gc-brand-icon");
    put(brand, "strong", "Ghost Company");

    // The global header has no navigation slot. Keep the native search and product menu.
    // The mobile Web App uses independent search bars for the channel and open thread.
    function mount() {
        const top = doc.querySelector("#global-header");
        const product = top?.querySelector('button[aria-controls="product-switcher-menu"]');
        const controls = top?.querySelector("#RightControlsContainer");
        if (product && brand.parentElement !== product) product.append(brand);
        if (controls && top.querySelector("#searchFormContainer") && globalNav.parentElement !== controls) {
            controls.prepend(globalNav);
        }
        const search = doc.getElementById("sbrSearchFormContainer");
        if (search && mobile.parentElement !== search) search.append(mobile);
        const main = doc.querySelector("#navbar .navbar-search");
        if (main && main.parentElement && mobileHome.parentElement !== main.parentElement) {
            main.before(mobileHome);
        }
    }
    doc.documentElement.classList.add("gc-enabled");
    const observer = new MutationObserver(mount);
    observer.observe(doc.body, {subtree: true, childList: true});
    mount();
    const onKey = e => {
        if (!work.open || e.key !== "Escape" || e.isComposing) return;
        e.stopPropagation();
        e.preventDefault();
        work.close();
    };
    window.addEventListener("keydown", onKey, true);
    return () => {
        unsubscribe();
        forget();
        observer.disconnect();
        doc.documentElement.classList.remove("gc-enabled", "gc-tinted");
        delete doc.documentElement.dataset.gcPalette;
        fromGuide.remove();
        window.removeEventListener("keydown", onKey, true);
        if (work.open) work.close();
        for (const el of [work, globalNav, mobile, mobileHome, brand]) el.remove();
        edit.clear();
    };
}
