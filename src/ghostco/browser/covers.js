// Store only the active room. The workspace may close while a save is in flight.
function channelCovers(registry, store, identity) {
    const root = document.documentElement;
    let active, closed = false;
    function scope() {
        if (closed) return null;
        const e = store.getState().entities;
        const id = e.channels.currentChannelId, c = e.channels.channels[id];
        const team = e.teams.currentTeamId, user = e.users.currentUserId;
        if (!c || c.id !== id || !isId(id) || !isId(user) || !isId(team) || c.team_id !== team ||
                c.delete_at || c.shared || c.is_shared || c.remote_id || !["O","P"].includes(c.type) ||
                e.channels.myMembers?.[id]?.user_id !== user) return null;
        try {
            const site = roomBase(e);
            return {id, user, team, site, key:[site,team,user,id].join("|")};
        } catch { return null; }
    }
    function clear() {
        root.style.removeProperty("--gc-room-cover");
        delete root.dataset.gcCover;
    }
    function url({preset,image}) {
        if (preset === "custom") return "data:image/png;base64," + image;
        return preset === "default" ? identity.channel : identity.covers[preset];
    }
    async function fetchCover(c, change) {
        const room = active;
        const current = () => !!room && active === room && scope()?.key === room.key;
        if (!current() || c?.id !== room.id) throw new Error("changed");
        try {
            const result = await ghostChannelCover(room.site, room.id, current, change);
            if (!current()) throw new Error("changed");
            if (result.revision < room.revision) throw new Error("conflict");
            const source = url(result);
            if (!source) throw new Error("invalid");
            if (result.revision !== room.revision) {
                room.revision = result.revision;
                root.style.setProperty("--gc-room-cover", 'url("' + source + '")');
                root.dataset.gcCover = result.preset;
            }
            return result;
        } catch (error) {
            if (current() && error.message === "denied") {
                room.revision = -1;
                clear();
            }
            throw error;
        }
    }
    function refresh() {
        if (active) fetchCover(active).catch(() => {});
    }
    function select() {
        const next = scope();
        if (next?.key === active?.key) return;
        clear();
        active = next && {...next,revision:-1};
        refresh();
    }
    const unsubscribe = store.subscribe(select);
    select();
    window.addEventListener("focus",refresh);
    registry.registerWebSocketEventHandler?.("custom_" + pluginId + "_cover_changed", event => {
        if (active && event?.data?.channel_id === active.id) refresh();
    });
    return {
        available:c=>!!active && active.id === c?.id && scope()?.key === active.key,
        fetch:fetchCover, url,
        close() {
            closed = true;
            active = null;
            unsubscribe();
            window.removeEventListener("focus",refresh);
            clear();
        }
    };
}

async function openChannelCovers({covers,content,put,make,c,current,fail,show}) {
    const names = {
        default:tr("標準","Default"), welcome:tr("会社案内","Welcome"), news:tr("全体連絡","News"),
        lounge:tr("雑談","Lounge"), sales:tr("営業","Sales"), dev:tr("開発","Development"),
        qa:tr("品質保証","QA"), ops:tr("運用","Operations"), project:tr("共同案件","Projects"),
        custom:tr("自分の画像","Custom")
    };
    const panel = put(content,"section","","gc-covers");
    const heading = put(panel,"h3",tr("ヘッダー画像","Channel header"));
    const state = put(panel,"span",tr("読み込み中…","Loading…"),"gc-cover-state");
    state.setAttribute("role","status");
    function reload(message) {
        panel.replaceChildren(heading);
        put(panel,"p",message);
        make(panel,tr("読み直す","Reload"),()=>show("covers"),"gc-primary");
    }
    let saved;
    try {
        saved = await covers.fetch(c);
    } catch {
        if (current()) reload(tr("このチャンネルの画像を読み込めませんでした。","Could not load the header for this channel."));
        return;
    }
    if (!current()) return;
    const preview = put(panel,"div","","gc-cover-preview");
    const image = put(preview,"img");
    const title = put(preview,"strong",c.display_name);
    title.dir = "auto";
    let draft = saved;
    const img = value => {
        image.alt = names[value.preset];
        image.src = covers.url(value);
    };
    img(saved);
    if (!saved.can_manage) {
        state.textContent = tr("閲覧のみ","View only");
        put(panel,"p",tr("画像を変更するには、このチャンネルの設定を編集する権限が必要です。",
            "You need permission to edit this channel’s settings to change its header."),"gc-note");
        return;
    }
    const grid = put(panel,"div","","gc-cover-grid");
    grid.setAttribute("role","group");
    grid.setAttribute("aria-label",heading.textContent);
    const options = [];
    for (const [preset,label] of Object.entries(names)) {
        if (preset === "custom") continue;
        const button = make(grid,"",()=>select({preset,image:""}),"gc-cover-choice");
        button.dataset.cover = preset;
        button.setAttribute("aria-label",label);
        const thumb = put(button,"img");
        thumb.alt = "";
        thumb.src = covers.url({preset});
        put(button,"span",label);
        options.push(button);
    }
    const file = put(panel,"input");
    file.type = "file";
    file.accept = "image/png,image/jpeg,image/webp";
    file.hidden = true;
    const bar = put(panel,"div","","gc-cover-actions");
    const choose = make(bar,tr("画像を選ぶ","Choose image"),()=>file.click(),"gc-cover-choose");
    choose.dataset.op = "choose-cover";
    const save = make(bar,tr("保存","Save"),persist,"gc-primary");
    save.dataset.op = "save-cover";
    put(panel,"p",tr("このチャンネルの全員に表示されます。","Everyone in this channel will see this header."),"gc-cover-audience");
    const hint = put(panel,"span",tr("PNG・JPEG・WebP、8 MBまで","PNG, JPEG or WebP · Up to 8 MB"),"gc-cover-hint");
    hint.id = "gc-cover-hint";
    choose.setAttribute("aria-describedby",hint.id);
    let busy = false;
    function update(progress) {
        busy = !!progress;
        panel.setAttribute("aria-busy",String(busy));
        const dirty = saved.preset !== draft.preset || saved.image !== draft.image;
        panel.dataset.draft = String(dirty);
        state.textContent = progress || (dirty ? tr("プレビュー","Preview") : tr("現在の画像","Current"));
        for (const button of options) {
            button.disabled = busy;
            button.setAttribute("aria-pressed",String(button.dataset.cover === draft.preset));
        }
        choose.disabled = busy;
        choose.setAttribute("aria-pressed",String(draft.preset === "custom"));
        save.disabled = busy || !dirty;
    }
    function select(value) {
        if (!current() || busy) return;
        fail("");
        draft = value;
        img(value);
        update();
    }
    file.addEventListener("change",async () => {
        const local = file.files?.[0];
        file.value = "";
        if (!local || busy || !current()) return;
        fail("");
        update(tr("画像を確認中…","Checking…"));
        try {
            const image = await ghostCoverFile(local);
            if (!current()) return;
            busy = false;
            select({preset:"custom",image});
        } catch {
            if (!current()) return;
            draft = saved;
            img(saved);
            update();
            fail(tr("この画像を開けませんでした。8 MB以下のPNG・JPEG・WebPを選んでください。",
                "Could not open that image. Choose a PNG, JPEG or WebP up to 8 MB."));
        }
    });
    async function persist() {
        if (!current() || busy || save.disabled) return;
        fail("");
        update(tr("保存中…","Saving…"));
        try {
            saved = await covers.fetch(c,{expected:saved.revision,preset:draft.preset,image:draft.image});
            if (!current()) return;
            draft = saved;
            img(saved);
            update();
            state.textContent = tr("保存しました","Saved");
        } catch (error) {
            if (!current()) return;
            panel.removeAttribute("aria-busy");
            reload(error.message === "conflict" ?
                tr("ほかの人が画像を変更しました。最新の画像を確認してください。","This header changed. Reload to see the new image.") :
                error.message === "denied" ?
                tr("変更する権限を確認できません。","You no longer have permission to change this header.") :
                tr("保存結果を確認できません。現在の画像を読み直してください。","Could not confirm the save. Reload to check the current header."));
        }
    }
    update();
}
