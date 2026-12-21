// Message text is the native Mattermost fallback. The secondary copy is
// used only in the same two-person DM and only for fixed, non-voting replies.
function replyLanguage(text) {
    if (/[ぁ-ゖァ-ヶ]/.test(text)) return "ja";
    if (/^[\x00-\x7f\s]*$/.test(text) && /[A-Za-z]/.test(text)) return "en";
    return undefined;
}

// Keep origin validation aligned with forge_config._origin. Never resolve
// arbitrary URLs from post text or rely on URL normalization of numeric hosts.
function repositoryOrigin(provider, base) {
    if (provider === "github") return base === "https://github.com";
    if (provider !== "gitea" || typeof base !== "string") return false;
    const match = /^(https?):\/\/([a-z0-9.-]{1,253})(?::([1-9][0-9]{0,4}))?$/.exec(base);
    if (!match) return false;
    const [,scheme,host,port] = match;
    if (Number(port) > 65535) return false;
    if (scheme === "http") return host === "127.0.0.1" && !!port;
    const labels = host.split(".");
    const last = labels[labels.length - 1];
    if (/^(?:[0-9]+|0x[0-9a-f]*)$/.test(last))
        return labels.length === 4 && labels.every(v => /^(?:0|[1-9][0-9]{0,2})$/.test(v) && Number(v) <= 255);
    return labels.length > 1 && last !== "localhost" &&
        labels.every(v => /^[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?$/.test(v));
}

function repositoryReply(raw, tokens) {
    // Seven scalar fields, none containing commas. Reject duplicate keys
    // before JSON.parse silently discards earlier values.
    if (typeof raw !== "string" || raw.split(",", 8).length !== 7) return null;
    let data;
    try { data = JSON.parse(raw); } catch { return null; }
    if (!data || Object.keys(data).sort().join(",") !== "base,head,issue,original,pr,provider,repo") return null;
    const {provider,base,repo,issue,pr,head,original} = data;
    if (!repositoryOrigin(provider,base) || typeof repo !== "string" ||
        !/^[A-Za-z0-9_.-]{1,100}\/[A-Za-z0-9_.-]{1,100}$/.test(repo) ||
        repo.split("/").some(v => v === "." || v === "..") || !tokens.includes(repo) ||
        issue === pr || ![issue,pr].every(n => n === null ||
            (Number.isInteger(n) && n > 0 && n <= 2147483647 && tokens.includes("#" + n)))) return null;
    if (![head,original].every(sha => pr === null ? sha === "" :
        typeof sha === "string" && /^[0-9a-f]{40}$/.test(sha) && tokens.includes(sha.slice(0,12)))) return null;
    return data;
}

function replyCopy(e, p, lang) {
    const meta = p.props;
    const uid = e.users.currentUserId, author = p.user_id;
    const channel = e.channels.channels[p.channel_id];
    if (!meta || !uid || uid === author || !p.root_id || p.type || p.edit_at || p.delete_at ||
        !e.users.profiles[author]?.is_bot || !channel || channel.delete_at || channel.id !== p.channel_id ||
        meta.from_webhook || meta.override_username || meta.webhook_id || meta.attachments?.length ||
        p.file_ids?.length || p.metadata?.files?.length || typeof p.message !== "string") return null;
    const repository = meta.ghostco_brief === "repository";
    if (repository !== ("ghostco_repository" in Object(meta))) return null;
    if (repository && ["ghostco_drive","ghostco_report","ghostco_hints","ghostco_discussion","ghostco_kind"]
        .some(key => key in meta)) return null;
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
    if (!["saved","directory","help","warning","menu","repository"].includes(layout) ||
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
    const body = lang === meta.ghostco_lang ? pair[0] : pair[1];
    if (!repository) return {layout, body};
    const data = repositoryReply(meta.ghostco_repository, fields(pair[0]));
    return data ? {layout, body, repository:data} : null;
}

function replyElements(h, copy, lang) {
    if (copy.label) {
        return [
            h("strong", {className:"gc-discussion-label", lang}, copy.label),
            h("p", {lang:replyLanguage(copy.body)}, copy.body),
        ];
    }
    const elements = renderRichText((tag, props, ...children) => {
        if (tag === "code" && ghostCommand(children[0])) {
            return h("strong", {...props, className:"gc-chat-command"}, ...children);
        }
        return h(tag, props, ...children);
    }, copy.body);
    if (!copy.repository) return elements;
    const {provider,base,repo,issue,pr,head,original} = copy.repository;
    const en = lang === "en";
    const link = (path, label) => h("a", {
        key:path, href:base + "/" + repo + "/" + path, target:"_blank", rel:"noopener noreferrer",
        "aria-label":label + (en ? " (opens in a new tab)" : "（新しいタブで開く）"),
    }, label);
    const links = [];
    if (issue) links.push(link("issues/" + issue, (en ? "Issue #" : "課題 #") + issue));
    if (pr) {
        links.push(link((provider === "github" ? "pull/" : "pulls/") + pr, "PR #" + pr));
        links.push(link("commit/" + head, (en ? "Head " : "最新 ") + head.slice(0,12)));
        if (head !== original)
            links.push(link("commit/" + original, (en ? "Original " : "当初 ") + original.slice(0,12)));
    }
    return [...elements, h("div", {className:"gc-repository-links", key:"repository"},
        h("bdi", {dir:"ltr"}, (base.startsWith("http:") ? (en ? "Host PC only · " : "運用PC専用 · ") : "") + base), ...links)];
}

// Literal answers, help commands and votes use Mattermost's native renderer.
function structuredAnswer(text) {
    return text.length <= 3000 && !/!(?:approve|reject)\b/i.test(text) &&
        /^(?:#{1,6} |[-+*] |\d{1,6}[.)] |>|```|[|])|\*\*[^*\n]+\*\*|`[^`\n]+`/m.test(text);
}