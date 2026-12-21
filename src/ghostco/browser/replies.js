// Message text is the native Mattermost fallback. The secondary copy is
// used only in the same two-person DM and only for fixed, non-voting replies.
function replyLanguage(text) {
    if (/[ぁ-ゖァ-ヶ]/.test(text)) return "ja";
    if (/^[\x00-\x7f\s]*$/.test(text) && /[A-Za-z]/.test(text)) return "en";
    return undefined;
}

function replyCopy(e, p, lang) {
    const meta = p.props;
    const uid = e.users.currentUserId, author = p.user_id;
    const channel = e.channels.channels[p.channel_id];
    if (!meta || !uid || uid === author || !p.root_id || p.type || p.edit_at || p.delete_at ||
        !e.users.profiles[author]?.is_bot || !channel || channel.delete_at || channel.id !== p.channel_id ||
        meta.from_webhook || meta.override_username || meta.webhook_id || meta.attachments?.length ||
        p.file_ids?.length || p.metadata?.files?.length || typeof p.message !== "string") return null;
    if (meta.ghostco_discussion === "1") {
        if (!["P", "G"].includes(channel.type) || meta.ghostco_reader || meta.ghostco_drive ||
            meta.ghostco_kind || meta.ghostco_brief || !p.message.trim() || /!(?:approve|reject)\b/i.test(p.message))
            return null;
        const role = meta.ghostco_role;
        if (!["Research","Dev","QA"].includes(role)) return null;
        const title = {Research:["調査","Research"], Dev:["開発","Development"], QA:["検査","QA"]}[role];
        return {label: lang === "en" ? title[1] + " proposal · No action taken" : title[0] + "の提案 · 未実施",
            body:p.message};
    }
    const layout = meta.ghostco_brief;
    if (!["saved","directory","help","warning","menu"].includes(layout) ||
        meta.ghostco_reader !== uid || channel.type !== "D" || channel.name !== [uid,author].sort().join("__") ||
        !["ja","en"].includes(meta.ghostco_lang) || meta.ghostco_report || meta.ghostco_hints ||
        (meta.ghostco_drive ? !((layout === "directory" && meta.ghostco_kind === "details") ||
            (layout === "warning" && meta.ghostco_kind === "result")) : meta.ghostco_kind)) return null;
    // Translated prose may differ. Changing a command or an ID must never be
    // a side effect of switching languages. Fail back to the original message.
    const pair = [p.message,meta.ghostco_alt];
    if (pair.some(s => typeof s !== "string" || s.length > 600 || !/^\*\*[^*\n]+\*\*(?:\n|$)/.test(s) ||
        /[<>@\u0000-\u0009\u000b-\u001f\u202a-\u202e\u2066-\u2069]|https?:|www\.|\]\(|``|!(?:approve|reject)\b/i.test(s) ||
        s.replace(/`[^`\n]+`/g,"").includes("`"))) return null;
    const fields = s => Array.from(s.matchAll(/`([^`]+)`/g), ([,v]) =>
        v.replace(/^(!models set dev) 登録名$/, "$1 NAME").replace(/^!consult 質問$/, "!consult QUESTION"));
    if (JSON.stringify(fields(pair[0])) !== JSON.stringify(fields(pair[1]))) return null;
    return {layout, body:lang === meta.ghostco_lang ? pair[0] : pair[1]};
}

function replyElements(h, copy, lang) {
    if (copy.label) {
        return [
            h("strong", {className:"gc-discussion-label", lang}, copy.label),
            h("p", {lang:replyLanguage(copy.body)}, copy.body),
        ];
    }
    return renderRichText((tag, props, ...children) => {
        if (tag === "code" && ghostCommand(children[0])) {
            return h("strong", {...props, className:"gc-chat-command"}, ...children);
        }
        return h(tag, props, ...children);
    }, copy.body);
}

// Literal answers, help commands and votes use Mattermost's native renderer.
function structuredAnswer(text) {
    return text.length <= 3000 && !/!(?:approve|reject)\b/i.test(text) &&
        /^(?:#{1,6} |[-+*] |\d{1,6}[.)] |>|```|[|])|\*\*[^*\n]+\*\*|`[^`\n]+`/m.test(text);
}