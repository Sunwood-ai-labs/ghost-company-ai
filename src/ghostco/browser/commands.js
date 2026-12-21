function ghostCommand(text, inRoom = false) {
    if (typeof text !== 'string' || /[\r\n\v\f\u0085\u2028\u2029]/.test(text)) return '';
    // In private rooms and group DMs, the assignment parser accepts mixed
    // case and the full-width space produced by Japanese input methods.
    if (inRoom) {
        const room = /^!(?:(?:status|stop|pause|resume|members|help)(?=[ \t　]*$)|(?:team|dev|research|qa)(?=[ \t　]|$))/i.exec(text);
        if (room) return room[0];
    }
    const token = /^![a-z]+(?=[ \t]|$)/.exec(text);
    if (!token) return '';
    const known = [
        '!approve', '!reject', '!review', '!adopt', '!decline', '!revise',
        '!profile', '!check', '!ask', '!consult', '!ghost',
        '!status', '!stop', '!pause', '!resume', '!members', '!help',
        '!team', '!dev', '!research', '!qa',
        '!models', '!desk', '!repo', '!tools', '!identity', '!memory', '!rule', '!skill', '!usage',
    ];
    return known.includes(token[0]) ? token[0] : '';
}

// Hints come from the receiver's fixed instructions or the built-in guide.
// Match only the arguments of each example. A sentence can contain several.
function commandHints(text) {
    if (typeof text !== "string" || !text.includes("!") || /`|~~~|^\s*>/m.test(text)) return [];
    // Markdown treats four columns of indentation as code, including a
    // leading tab. Injecting bold markers would change the example itself.
    if (/^(?: {4}| {0,3}\t)/m.test(text)) return [];
    const args = {
        repo: /^ (?:list|unlink|link (?:NAME|[a-z][a-z0-9-]{0,23}) (?:issue [1-9][0-9]*(?: pr [1-9][0-9]*)?|pr [1-9][0-9]*))\b/,
        ghost: /^ (?:single|research|dev|qa|info|notes|use|remember|recall|forget|queue|pause|resume|clear|edit|first|remove|send)\b/,
        models: /^ set (?:single|research|dev|qa) (?:[a-zA-Z0-9_-]+|登録名)/,
        approve: /^ (?:[a-f0-9]{8}|番号)(?![a-zA-Z0-9_-])/,
        reject: /^ (?:[a-f0-9]{8}|番号)(?![a-zA-Z0-9_-])/,
        adopt: /^ R-[0-9A-F]{4}-[0-9A-F]{4}\b/,
        decline: /^ R-[0-9A-F]{4}-[0-9A-F]{4}\b/,
        revise: /^ R-[0-9A-F]{4}-[0-9A-F]{4}\b/,
        review: /^ [1-9]\d?(?!\d)/,
        profile: /^ (?:work\|personal\|public|work|personal|public)\b/,
        ask: /^ 質問/,
        identity: /^ show\b/,
        memory: /^ list (?:dev|qa|research)\b/,
        tools: /^ (?:browser|mattermost|git|docker|model|repo)\b/,
        rule: /^ (?:help|list)\b/,
        skill: /^ (?:list|show|draft|history|approve)(?: (?:Dev|QA|Research) [a-zA-Z0-9_-]+(?: [a-f0-9]{8,64})?)?\b/,
    };
    const result = [];
    for (const m of text.matchAll(/![a-z]+(?![A-Za-z0-9_-])/g)) {
        const start=m.index, verb=m[0];
        if (!ghostCommand(verb) || (start && !/[\s。、「（(，,：:]/.test(text[start-1]))) continue;
        const suffix=args[verb.slice(1)]?.exec(text.slice(start+verb.length))?.[0] || "";
        result.push({start, value:verb+suffix});
    }
    return result;
}

function commandNote(node, text) {
    let start=0;
    for (const part of commandHints(text)) {
        node.append(text.slice(start,part.start));
        const tag=document.createElement("strong");
        tag.className="gc-chat-command";
        tag.textContent=part.value;
        node.append(tag);
        start=part.start+part.value.length;
    }
    node.append(text.slice(start));
}

// The format hook operates on a copy. Keep links, mentions and nested
// Markdown under Mattermost control, including code quoted in a request.
function postCommands(post, store) {
    if (!post || post.type || post.edit_at || post.delete_at || post.props?.from_webhook ||
        typeof post.message !== "string" || !post.message.includes("!")) return [];
    const e=store?.getState().entities;
    const channel=e?.channels?.channels?.[post.channel_id];
    const props=post.props || {};
    const author=e?.users?.profiles?.[post.user_id];
    if (author?.is_bot || props.ghostco_hints || props.ghostco_kind) {
        const uid=e?.users?.currentUserId;
        const instruction=props.ghostco_hints === "1" && !props.ghostco_kind;
        const documentHint=props.ghostco_reader === uid &&
            ["approval","review","decision","result","status","usage","details","progress"].includes(props.ghostco_kind);
        if (!uid || !author?.is_bot || channel?.type !== "D" || channel.delete_at ||
            channel.name !== [uid,post.user_id].sort().join("__")) return [];
        if (!post.root_id) {
            // The private case header predates hint metadata. Recognize only
            // the complete fixed template, never arbitrary top-level bot prose.
            const topic=/^(?:件名　(?:[ぁ-んァ-ヶ一-龯々ー]{2,24}|[A-Za-z]{2,12}(?: [A-Za-z]{2,12}){0,2})\n)?案件 G-[0-9A-F]{4}-[0-9A-F]{4}　(?:種別 )?(?:修正と検査|調査|基準版の検査)　[ぁ-ゖァ-ヶー]{2,10}（受付）\nこの投稿の「返信」を開き、承認・拒否を送ってください。\n!status で確認　!stop で停止$/;
            if (props.ghostco_kind || props.ghostco_reader || !topic.test(post.message)) return [];
        } else if (!(instruction || documentHint)) return [];
        return commandHints(post.message);
    }
    const prefix=ghostCommand(post.message,channel?.type === "P" || channel?.type === "G");
    if (props.ghostco_root) return [];
    if (!prefix) {
        // A colleague may be explaining a command in a normal sentence.
        // Keep quoted, linked, formatted and multiline examples untouched.
        if (/[\r\n\v\f\u0085\u2028\u2029`*~<>\\[\]]|https?:|www\./i.test(post.message)) return [];
        return commandHints(post.message);
    }
    // Only the first numbered page selector belongs to the command syntax.
    const prose=post.message.replace(/^!ask \[(?:[1-9]|1[0-2])\](?=[ \t]+\S)/, "!ask");
    const rich=/[`*~@<>\\[\]]|(?:\w+:\/\/|www\.)|(?:^|\s)_[^\n]*_/i.test(prose);
    return [{start:0,value:rich ? prefix : post.message.trimEnd()}];
}

// On private receipt posts, emphasize only an exact service heading. No file
// content, model response, user-supplied text or approval number goes here.
function receiptTitle(post, store) {
    const meta = post?.props;
    if (!meta?.ghostco_drive || !post.root_id || post.type || post.edit_at || post.delete_at ||
        meta.from_webhook || meta.ghostco_brief || typeof post.message !== "string") return "";
    const e=store?.getState().entities, uid=e?.users?.currentUserId;
    const dm=e?.channels?.channels?.[post.channel_id];
    if (!uid || uid!==meta.ghostco_reader || dm?.type!=="D" || dm.delete_at ||
        !e.users.profiles[post.user_id]?.is_bot || dm.name!==[uid,post.user_id].sort().join("__")) return "";
    const title=post.message.split("\n",1)[0];
    const heads = {
        approval:/^承認待ち　(?:Dev|QA) · [ぁ-ゖァ-ヶー]{1,10}　(?:提出版の検査|修正案を作成|作業先で実行)（第[1-9][0-9]{0,2}版）$/,
        review:/^変更と検査　[1-9]\d?\/[1-9]\d?　QA 合格・未反映(?:　案件 G-[0-9A-F]{4}-[0-9A-F]{4})?(?:　変更ファイル [1-9]\d{0,3}件)?$/,
        decision:/^(?:採用|見送り|再修正)を記録しました。元の作業先には未反映です。$/,
        result:/^(?:作業が完了しました|作業を完了できませんでした|期限が切れました|作業を停止しました)。$/,
    };
    return Object.hasOwn(heads,meta.ghostco_kind) && heads[meta.ghostco_kind].test(title) ? title : "";
}

function formatGhostCommand(post, message, store) {
    if (message !== post?.message) return message;
    const parts=postCommands(post,store);
    const title=receiptTitle(post,store);
    if (!title && !parts.length) return message;
    const output=title ? ["**", title, "**"] : [];
    let start=title.length;
    for (const part of parts) {
        output.push(message.slice(start,part.start),"**",part.value,"**");
        start=part.start+part.value.length;
    }
    return output.join("")+message.slice(start);
}

// The host owns the text nodes. Add only a class, and only to a matching
// strong in this post. Never wrap controls or replace the site's clipboard.
function GhostCommandMarker({postId, tokens, privateReport, title}) {
    const marker=window.React.useRef(null);
    window.React.useLayoutEffect(() => {
        const body=marker.current?.parentElement?.querySelector(".post-message__text");
        if (!body || !["postMessageText_"+postId,"rhsPostMessageText_"+postId].includes(body.id)) return;
        const excluded="a, button, pre, code, blockquote, [role=button], [role=link]";
        const active=new Map();
        function clear() {
            for (const [el,name] of active) el.classList.remove(name);
            active.clear();
        }
        function sync() {
            clear();
            let i=0;
            const marks=body.querySelectorAll("strong");
            const first=marks[0];
            if (title && first?.textContent===title && !first.closest(excluded) && !first.querySelector(excluded)) {
                active.set(first,"gc-receipt-title");
                first.classList.add("gc-receipt-title");
            }
            for (const el of marks) {
                if (i===tokens.length) break;
                if (el.textContent!==tokens[i] || el.closest(excluded) || el.querySelector(excluded)) continue;
                active.set(el,"gc-chat-command");
                el.classList.add("gc-chat-command");
                i++;
            }
        }
        sync();
        const watch=new MutationObserver(sync);
        watch.observe(body,{childList:true,subtree:true});
        return () => { watch.disconnect(); clear(); };
    },[postId,tokens,title]);
    return window.React.createElement("span",{
        hidden:true, ref:marker, className:privateReport ? "gc-private-marker" : undefined,
    });
}
