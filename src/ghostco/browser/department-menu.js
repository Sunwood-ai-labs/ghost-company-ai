// One directory per team. Joining a private channel stays a Mattermost operation.
async function openDepartments({content, put, make, entities, current, fail, hasDraft}) {
    const {users,teams,channels} = entities();
    const uid = users.currentUserId, teamId = teams.currentTeamId, roomId = channels.currentChannelId;
    const team = teams.teams[teamId];
    const live = () => current() && entities().users.currentUserId === uid &&
        entities().teams.currentTeamId === teamId && entities().channels.currentChannelId === roomId &&
        entities().teams.teams[teamId]?.name === team?.name;
    let busy = false, generation = 0;
    const heading = put(content, "header", "", "gc-section");
    put(heading,"h3",tr("部署","Departments") + (team?.display_name ? " · " + team.display_name : ""));
    const note = put(heading,"p",tr("所属する部署を確認しています…","Checking your departments…"),"gc-note");
    const list = put(content,"div","","gc-departments");

    function action(parent, op, label, callback, primary=false) {
        const epoch = generation;
        const button = make(parent,label,() => {
            if (epoch === generation && live() && !busy) return callback();
        }, primary ? "gc-primary" : "gc-secondary");
        button.dataset.op = op;
        return button;
    }
    function draw(directory, selected, confirm) {
        generation++;
        list.replaceChildren();
        const {can_manage:admin,channels:rooms} = directory;
        note.textContent = admin ? tr(
            "参加中の非公開チャンネルを部署として登録できます。登録した部署はその部屋のメンバーだけに表示されます。",
            "Register a private channel you belong to. Only its members see it in their department list.") :
            tr("所属する部署だけが表示されます。部屋ごとに案件と資料が分かれています。",
                "Only departments you belong to appear here. Each room has its own cases and files.");
        let focus;
        const groups = [
            [true,tr("所属する部署","Your departments")],
            [false,tr("未登録の非公開チャンネル","Other private channels")]
        ];
        for (const [registered,title] of groups) {
            if (!registered && !admin) continue;
            const rows = rooms.filter(c => c.registered === registered).sort((a,b) =>
                Number(b.id === roomId)-Number(a.id === roomId) || a.display_name.localeCompare(b.display_name));
            if (!registered && !rows.length) continue;
            put(list,"h4",title + " (" + rows.length + ")");
            if (!rows.length) put(list,"p",admin ?
                tr("登録済みの部署はありません。","No registered departments yet.") :
                tr("表示できる部署がありません。参加するには管理者に招待を依頼してください。",
                    "No departments are visible. Ask your administrator for an invitation."),"gc-note");
            for (const room of rows) {
                const here = room.id === roomId;
                const row = put(list,"section","","gc-department");
                row.dataset.department = room.id;
                row.dataset.current = String(here);
                row.dataset.registered = String(registered);
                row.setAttribute("aria-label",room.display_name);
                const info = put(row,"div","","gc-department-info");
                put(info,"strong",room.display_name);
                if (here) put(info,"span",tr("現在の部屋","Current room"),"gc-department-now");
                put(info,"small","#" + room.name);
                const actions = put(row,"div","","gc-department-actions");
                const target = selected === room.id;
                let first;
                if (target && confirm) {
                    const remove = confirm === "remove";
                    put(info,"p",remove ? tr(
                        "全員の部署一覧から外します。部屋とメンバー、資料、保存済みの予定は残ります。",
                        "Remove this department from everyone’s list? The channel, members, files and saved plans will stay.") :
                        tr("下書きは元の部屋に残ります。移動しますか？",
                            "Your draft stays in this room. Switch departments?"),"gc-note");
                    first=action(actions,"cancel",tr("戻る","Cancel"),()=>draw(directory,room.id));
                    action(actions,"confirm",remove ? tr("登録を解除する","Confirm removal") :
                        tr("移動する","Switch"),()=>update(room,remove ? false : null),true);
                } else if (registered) {
                    if (!here) first=action(actions,"switch",tr("切り替える","Switch"),()=>
                        hasDraft?.() ? draw(directory,room.id,"switch") : update(room,null),true);
                    if (admin) {
                        const remove = action(actions,"remove",tr("登録を解除","Remove"),()=>draw(directory,room.id,"remove"));
                        first ||= remove;
                    }
                } else if (admin) {
                    first=action(actions,"register",tr("部署に登録","Register"),()=>update(room,true),true);
                }
                if (target) focus = first;
            }
        }
        focus?.focus();
    }
    async function update(room, value) {
        if (!live() || busy) return;
        busy=true;
        list.setAttribute("aria-busy","true");
        fail("");
        try {
            const site=ghostSiteBase(location,teams);
            const change=typeof value === "boolean" ? {channel_id:room.id,registered:value} : undefined;
            const data = await ghostDepartments(site,teamId,live,change);
            if (!live()) return;
            if (value === null) {
                const dest=data.channels.find(c=>c.id === room.id && c.registered);
                if (!dest || dest.name !== room.name || dest.display_name !== room.display_name ||
                        site !== ghostSiteBase(location,entities().teams)) {
                    draw(data);
                    fail(tr("部署一覧が変わりました。移動先を選び直してください。",
                        "The list has changed. Choose a department again."));
                    return;
                }
                location.assign(site+"/"+team.name+"/channels/"+dest.name);
                return;
            }
            draw(data, room?.id);
            if (room) fail(value ? tr("部署に登録しました。","Department registered.") :
                tr("登録を解除しました。再登録すると保存した予定を開けます。","Removed. Register again to see saved plans."));
        } catch (error) {
            if (!live()) return;
            generation++;
            list.replaceChildren();
            note.textContent = error.message === "denied" ? tr("この部署の所属と管理権限を確認してください。",
                "Check your membership and permission to manage this department.") :
                error.message === "conflict" ? tr("ほかの人が登録を変更しました。最新の状態を確認してください。",
                    "Someone else changed the directory. Reload to see the latest list.") :
                tr("部署一覧を確認できません。接続先とサーバー版プラグインを確認してください。",
                    "Could not load the directory. Check the site and server plugin.");
            action(list,"reload",tr("再読み込み","Reload"),()=>update()).focus();
        } finally {
            busy=false;
            if (live()) list.removeAttribute("aria-busy");
        }
    }
    await update();
}
