// The post is only a shortcut. The server still authorizes and verifies each file read.
function fileLinks(e,post) {
    const owner=e.users.currentUserId, meta=post?.props;
    if (meta?.ghostco_discussion === "1") return discussionLinks(e,post);
    if (meta?.ghostco_citation) return [];
    const dm=e.channels.channels[post?.channel_id], author=post?.user_id;
    if (!meta || !isId(owner) || !isId(author) || owner===author ||
        !isId(post.id) || !isId(post.root_id) || !isId(post.channel_id) ||
        post.type || post.edit_at || post.delete_at || meta.from_webhook || post.file_ids?.length ||
        meta.attachments?.length || post.metadata?.files?.length || meta.ghostco_reader!==owner ||
        !e.users.profiles[author]?.is_bot || dm?.type!=="D" || dm.delete_at ||
        dm.id!==post.channel_id || dm.id!==e.channels.currentChannelId ||
        dm.name!==[owner,author].sort().join("__") ||
        !["approval","result","progress","status","review","decision","usage","details"].includes(meta.ghostco_kind) ||
        typeof meta.ghostco_drive!=="string" || meta.ghostco_drive.length>4096) return [];
    let refs;
    try { refs=JSON.parse(meta.ghostco_drive); } catch { return []; }
    const voting=meta.ghostco_kind==="approval";
    if (!Array.isArray(refs) || refs.length!==(voting?2:1) || refs.some(r=>
        !r || Object.keys(r).sort().join(",")!=="id,name,version" ||
        typeof r.id!=="string" || !/^[0-9a-f]{32}$/.test(r.id) ||
        !Number.isInteger(r.version) || r.version<1 || r.version>300 ||
        typeof r.name!=="string" || !/^[\p{L}\p{N}_.\- ]{1,255}$/u.test(r.name))) return [];
    if (voting) {
        const role=/^承認待ち　(Dev|QA) /.exec(post.message)?.[1];
        if (!role || refs[0].name!==role+".py" || refs[1].name!==role+"-実行条件.txt" ||
            refs[0].id===refs[1].id) return [];
    }
    return refs.map(r=>Object.freeze({...r, author, channel:dm.id}));
}

function linkedRow(rows,ref) {
    return rows.find(r=>r.id===ref.id && r.author===ref.author && r.channel===ref.channel &&
        r.version===ref.version && r.name===ref.name && (ref.case === undefined || r.case===ref.case));
}

function meetingReference(message) {
    if (typeof message !== "string" || message.length > 2200) return null;
    const request=/^(?:[@＠][^\s,:：、]+[\s,:：、]+)+(?:ご?相談|discuss)(?:です|があります|なのですが|したい(?:です|ことがあります)?|に(?:の|乗)ってください)?[\s:：、,。！？!?]+(.+)$/i.exec(message.trim());
    if (!request) return null;
    const found=/^〔([^〔〕／]{1,255})／([^〔〕／]{1,255})／v([1-9][0-9]{0,2})〕\s+([^〔〕]+)$/.exec(request[1]);
    if (!found) return null;
    const [,,name,version]=found;
    if (!/^[\p{L}\p{N}_.\- ]{1,255}$/u.test(found[1]) ||
        !/^[\p{L}\p{N}_.\- ]{1,255}$/u.test(name) || Number(version)>300 ||
        !/\.(?:md|txt|csv)$/i.test(name)) return null;
    return {case:found[1],name,version:Number(version)};
}

function discussionLinks(e,post) {
    const owner=e.users.currentUserId, meta=post?.props;
    const room=e.channels.channels[post?.channel_id], author=post?.user_id;
    if (!meta || meta.ghostco_discussion !== "1" || meta.ghostco_reader || meta.ghostco_kind ||
        meta.ghostco_brief || !isId(owner) || !isId(author) || owner===author ||
        !isId(post.id) || !isId(post.root_id) || !isId(post.channel_id) || post.type ||
        post.edit_at || post.delete_at || meta.from_webhook || post.file_ids?.length ||
        post.metadata?.files?.length || !e.users.profiles[author]?.is_bot ||
        !["P","G"].includes(room?.type) || room.delete_at || room.id!==post.channel_id ||
        room.id!==e.channels.currentChannelId || !["Research","Dev","QA"].includes(meta.ghostco_role)) return [];
    const parent=e.posts?.posts?.[post.root_id];
    if (!parent || parent.id!==post.root_id || parent.channel_id!==room.id || parent.root_id ||
        parent.type || parent.edit_at || parent.delete_at || parent.props?.from_webhook ||
        parent.file_ids?.length || parent.metadata?.files?.length || typeof parent.message!=="string") return [];
    const expected=meetingReference(parent.message);
    if (!expected || meta.ghostco_drive || typeof meta.ghostco_citation!=="string" ||
        meta.ghostco_citation.length>2048) return [];
    let ref;
    try { ref=JSON.parse(meta.ghostco_citation); } catch { return []; }
    if (!ref || Object.keys(ref).sort().join(",")!=="author,case,id,name,version" ||
        !isId(ref.author) || ref.case!==expected.case ||
        typeof ref.id!=="string" || !/^[0-9a-f]{32}$/.test(ref.id) ||
        !Number.isInteger(ref.version) || ref.version<1 || ref.version>300 ||
        ref.name!==expected.name || ref.version!==expected.version ||
        typeof ref.name!=="string" || !/^[\p{L}\p{N}_.\- ]{1,255}$/u.test(ref.name)) return [];
    return [Object.freeze({...ref,channel:room.id})];
}

// Documents stay in the Mattermost service. Discard the view on room or account change.
function openDrive({content,put,make,work,entities,current,c,lang,fail,canDraft,inThread,insert},target) {
    const ui = put(content,"section","","gc-library");
    const here = () => ui.isConnected && work.open && current() &&
        entities().channels.channels[c.id]?.id === c.id && !entities().channels.channels[c.id].delete_at;
    const own = entities().users.currentUserId;
    const room = c?.id, kind = c?.type;
    const writableRoom = () => canDraft === true && !inThread && typeof insert === "function" &&
        ["P","G"].includes(kind) && c.id === room && c.type === kind && !c.delete_at &&
        entities().users.currentUserId === own && entities().channels.currentChannelId === room &&
        entities().channels.channels[room]?.type === kind;
    const safeLabel = s => typeof s === "string" && s.length > 0 && s.trim() === s &&
        !/[〔〕／@＠!！\p{Cc}\p{Cf}\p{Cs}\p{Zl}\p{Zp}]/u.test(s) &&
        new TextEncoder().encode(s).length <= 255;
    const label = c?.type === "D" ? tr("このDMの資料","Files in this DM") : tr("共有ストレージ","Shared drive");
    const makeField = (parent,tag,key,caption) => {
        const wrap = put(parent,"label","","gc-drive-field");
        put(wrap,"span",caption);
        const field = put(wrap,tag);
        field.dataset.drive = key;
        return field;
    };
    const button = (node,label,fn,key,cls="") => {
        const b = make(node,label,fn,cls);
        b.dataset.drive = key;
        return b;
    };
    const heading = (node,title) => {
        const h = put(node,"h3",title);
        h.tabIndex=-1;
        return h;
    };
    if (!c || !isId(c.id) || c.delete_at || !["P","G","D"].includes(c.type) || !isId(own)) {
        heading(ui,label);
        put(ui,"p",tr("非公開チャンネル、グループDM、またはDMで資料を開いてください。","Open a private channel, group message or DM to use the drive."));
        return;
    }
    const size = n => n < 1024 ? n + " B" : n < (1<<20) ? (n/1024).toFixed(1)+" KB" : (n/(1<<20)).toFixed(1)+" MB";
    const stamp = r => {
        const profile = entities().users.profiles[r.author];
        const name = own === r.author ? tr("自分","You") : profile?.username || tr("メンバー","Member")+" · "+r.author.slice(0,6);
        const when = new Date(r.created).toLocaleString(lang, {dateStyle:"medium",timeStyle:"short"});
        return [name,when,size(r.size)].join("  ·  ");
    };
    const version = n => tr("第"+n+"版","Version "+n);
    const localizedError = key => ({
        conflict:tr("別のメンバーが更新しました。最新版を確認してから、もう一度選んでください。","Another member saved a newer version. Check it before choosing a file again."),
        invalid:tr("名前、容量またはデータを確認できません。別の名前やファイルで試してください。","Could not verify the name, size or data. Check the file and its name."),
        denied:tr("資料を開く権限がありません。部屋への参加状況を確認してください。","Access denied. Check whether you still belong to this room."),
        full:tr("この部屋の保管上限に達しました。管理者に連絡してください。","This room is at its storage limit. Contact your administrator."),
        missing:tr("この部屋で指定された版が見つかりません。","This version could not be found in this room."),
        origin:tr("資料の接続先がこの画面と一致しません。設定でMattermostのURLとプラグインの接続先を確認してください。","The drive origin does not match this site. Check the Mattermost URL and the plugin connection setting."),
        unavailable:tr("資料を開けません。接続とサーバー版プラグインを確認してください。","Could not open the drive. Check the connection and the server plugin."),
    }[key] || tr("資料を確認できませんでした。","Could not verify this document."));
    let api, sequence=0, query="";
    const active = n => here() && n === sequence;
    const begin = () => { ui.replaceChildren(); fail(""); work.scrollTop=0; };
    const showProblem = (n,err) => {
        if (!active(n)) return;
        begin();
        heading(ui,label);
        ui.removeAttribute("aria-busy");
        put(ui,"p",localizedError(err.message),"gc-drive-warning").setAttribute("role","alert");
        button(ui,tr("一覧を読み直す","Reload files"),()=>list(),"reload","gc-primary");
    };
    const detail = (rows,chosen) => {
        begin();
        const related = rows.filter(r => r.case === chosen.case && r.name === chosen.name);
        const trail = put(ui,"div","","gc-drive-trail");
        button(trail,"‹ "+tr("一覧へ","All files"),()=>list(),"back");
        put(trail,"span",chosen.case);
        const title = heading(ui,chosen.name);
        const newer = put(ui,"div","","gc-drive-newer");
        const tools = put(ui,"div","","gc-drive-toolbar");
        const selector = makeField(tools,"select","version",tr("版の履歴","Version history"));
        for (const r of related) {
            const option = put(selector,"option",version(r.version)+(r === related[0] ? tr("（最新）"," · Latest") : ""));
            option.value=String(r.version);
        }
        selector.value = String(chosen.version);
        const download = button(tools,tr("ダウンロード","Download"),()=>read(true),"download","gc-primary");
        let discuss, disclosure;
        const by = put(ui,"p","","gc-drive-by");
        const surface = put(ui,"div","","gc-drive-sheet");
        const note = put(ui,"p","","gc-note");
        note.setAttribute("role","status");
        const read = async save => {
            if (!here() || !selector.isConnected) return;
            discuss?.remove();
            disclosure?.remove();
            const n = ++sequence;
            const r = related.find(x => String(x.version)===selector.value);
            if (!r) return showProblem(n,new Error("missing"));
            // A citation stays pinned. Only a deliberate switch reads a newer shared version.
            newer.replaceChildren();
            newer.hidden=true;
            const latest=related[0];
            if (["P","G"].includes(kind) && r.version<latest.version) {
                newer.hidden=false;
                put(newer,"span",tr(version(r.version)+"を表示中です。新しい版があります。",
                    "Viewing version "+r.version+". A newer version is available.")).setAttribute("role","status");
                const action=button(newer,tr("最新版を開く（"+version(latest.version)+"）",
                    "Open latest (v"+latest.version+")"),()=>{
                    if (!active(n) || !action.isConnected || selector.value!==String(r.version) ||
                        entities().channels.currentChannelId!==room || entities().users.currentUserId!==own ||
                        entities().channels.channels[room]?.type!==kind) return;
                    selector.value=String(latest.version);
                    selector.focus();
                    return read(false);
                },"latest");
            }
            by.textContent=stamp(r);
            surface.replaceChildren();
            ui.setAttribute("aria-busy","true");
            note.textContent=tr("内容を照合中…","Checking the contents…");
            download.disabled=true;
            try {
                const bytes=await api.read(r);
                if (!active(n)) return;
                if (save) {
                    const url=URL.createObjectURL(new Blob([bytes],{type:"application/octet-stream"}));
                    const a=put(surface,"a");
                    a.href=url; a.download=r.name; a.click(); a.remove();
                    setTimeout(()=>URL.revokeObjectURL(url),60000);
                }
                let text;
                if (bytes.length <= 512*1024 && !bytes.includes(0)) {
                    try { text=new TextDecoder("utf-8",{fatal:true}).decode(bytes); } catch { /* Binary. */ }
                }
                if (text !== undefined) {
                    const pre=put(surface,"pre",text);
                    pre.dataset.drive="preview";
                    pre.tabIndex=0;
                    pre.setAttribute("aria-label",tr("保管した原文","Stored text"));
                    if (writableRoom() && r.channel === room && bytes.length === r.size &&
                        bytes.length >= 1 && bytes.length <= 12288 && !/[\x01-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]/.test(text) &&
                        safeLabel(r.case) && safeLabel(r.name) && /\.(md|txt|csv)$/i.test(r.name) &&
                        Number.isInteger(r.version) && r.version >= 1 && r.version <= 300) {
                        const selected = String(r.version);
                        const body = tr("相談","discuss")+" 〔"+r.case+"／"+r.name+"／v"+selected+"〕 ";
                        discuss = button(tools,tr("この版を相談","Discuss this version"),()=>{
                            if (active(n) && writableRoom() && discuss.isConnected && selector.value === selected)
                                insert("all",body);
                        },"discuss");
                        disclosure = put(tools,"p",tr(
                            "下書きに資料名と版を入れます。相談内容を追記して送信すると、この部屋で選んだ版の本文が社員のAIモデルに渡ります。",
                            "This adds a reference to your draft. Add your question and send it to share the contents of the version selected in this room with the employees’ AI models."
                        ),"gc-note");
                    }
                } else {
                    put(surface,"p",tr("この形式またはサイズはダウンロードして確認してください。","Download this file to inspect its format or full contents."));
                }
                note.textContent=tr("保存時の内容と一致しました。","Contents match the saved version.");
                download.disabled=false;
                ui.removeAttribute("aria-busy");
            } catch (error) { showProblem(n,error); }
        };
        selector.addEventListener("change",()=>read(false));
        title.focus({preventScroll:true});
        read(false);
    };
    const draw = (rows,saved) => {
        begin();
        const latest = rows.filter((r,k)=>rows.findIndex(v=>v.case===r.case && v.name===r.name)===k);
        const head=put(ui,"div","","gc-drive-title");
        heading(head,label);
        button(head,tr("更新","Refresh"),()=>list(),"reload");
        put(ui,"p",c.type==="D" ? tr("このDMの参加者だけが開けます。","Only members of this DM can open these files.") :
            tr("この部屋のメンバーが共同で使う資料です。","These files are shared with everyone in this room."),"gc-note");
        if (saved) put(ui,"p",saved.name+tr(" の"," · ")+version(saved.version)+tr("を保存しました。"," saved."),"gc-drive-saved").setAttribute("role","status");
        const inputs=put(ui,"div","","gc-drive-upload");
        const folder=makeField(inputs,"input","folder",tr("案件フォルダ","Project folder"));
        folder.placeholder=tr("既存または新しい案件名","Existing or new project");
        folder.maxLength=255;
        folder.autocomplete="off";
        const suggestions=put(inputs,"datalist");
        suggestions.id="gc-folder-names";
        for (const name of new Set(latest.map(x=>x.case))) put(suggestions,"option",name).value=name;
        folder.setAttribute("list",suggestions.id);
        const picker=makeField(inputs,"input","file",tr("ファイル（8 MBまで）","File (up to 8 MB)"));
        picker.type="file";
        const hint=put(inputs,"small","","gc-drive-hint");
        hint.setAttribute("aria-live","polite");
        const save=button(inputs,"",async()=>{
            const file = picker.files[0];
            if (!file || !here() || save.disabled) return;
            const name=folder.value.trim();
            const previous=latest.find(r => r.case===name && r.name===file.name);
            const n=++sequence;
            save.disabled=folder.disabled=picker.disabled=true;
            ui.setAttribute("aria-busy","true");
            hint.textContent=tr("保存して内容を照合中…","Saving and verifying…");
            try {
                const bytes=new Uint8Array(await file.arrayBuffer());
                if (!active(n)) return;
                const row=await api.put(name,file.name,previous?.version||0,bytes);
                if (active(n)) {query=""; await list(null,row);}
            } catch(error) {showProblem(n,error);}
        },"save","gc-primary");
        const changed = () => {
            const file=picker.files[0];
            const prev=file && latest.find(r=>r.case===folder.value.trim()&&r.name===file.name);
            save.disabled=!file || !folder.value.trim() || file.size<1 || file.size>8388608;
            save.textContent=prev ? tr("第"+(prev.version+1)+"版を保存","Save version "+(prev.version+1)) : tr("新規保存","Save file");
            hint.textContent=file && (file.size<1 || file.size>8388608) ?
                tr("1バイト以上、8 MB以下のファイルを選んでください。","Choose a file between 1 byte and 8 MB.") :
                tr("同じ案件・名前で保存すると旧版も残ります。","Saving under the same name keeps earlier versions.");
        };
        picker.addEventListener("change",changed);
        folder.addEventListener("input",changed);
        changed();
        const search=put(ui,"input","","gc-drive-search");
        search.type="search";
        search.placeholder=tr("案件・ファイル名で検索","Search folders or filenames");
        search.setAttribute("aria-label",search.placeholder);
        search.dataset.drive="search";search.value=query;
        const results=put(ui,"div","","gc-drive-results");
        function filter() {
            query=search.value;
            const term=query.toLocaleLowerCase().trim();
            const folders=new Map();
            results.replaceChildren();
            for(const r of latest) {
                if (!(r.case+" "+r.name).toLocaleLowerCase().includes(term)) continue;
                if(!folders.has(r.case)) {
                    const section=put(results,"section");
                    const group=put(section,"h4",r.case);
                    group.dir="auto";
                    folders.set(r.case,section);
                }
                const row=button(folders.get(r.case),"",()=>detail(rows,r),"document","gc-drive-item");
                put(row,"strong",r.name).dir="auto";
                put(row,"span",version(r.version));
                put(row,"small",stamp(r));
            }
            if(!folders.size) put(results,"p",term?tr("一致する資料はありません。","No files match this search."):tr("最初の資料をこの部屋に保存できます。","Save the first document in this room."),"gc-note");
        }
        search.addEventListener("input",filter);
        filter();
    };
    async function list(ref,saved) {
        const n=++sequence;
        begin();
        ui.setAttribute("aria-busy","true");
        put(ui,"p",tr("資料を読み込んでいます…","Loading files…"),"gc-note");
        try {
            api=ghostDriveClient(ghostSiteBase(location,entities().teams),own,c.id,here);
            const rows=await api.list();
            if (!active(n)) return;
            ui.removeAttribute("aria-busy");
            if(ref) {
                const row=linkedRow(rows,ref);
                if (!row) throw new Error("missing");
                detail(rows,row);
            } else draw(rows,saved);
        } catch(error) {showProblem(n,error);}
    }
    queueMicrotask(()=>{if (here()) list(target);});
}
