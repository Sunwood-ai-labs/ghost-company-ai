// Keep application-side decisions separate from the untrusted diagram language.
function prepareDiagram(language, code) {
    if (typeof code !== "string" || !code.trim() || code.length > 8192) throw Error();
    const source = language === "sysml" ? sysmlToMermaid(code) : code;
    if (!["mermaid", "sysml"].includes(language) || source.length > 8192 ||
        !/^\s*(?:flowchart|graph|sequenceDiagram|classDiagram|stateDiagram(?:-v2)?|erDiagram|pie|requirementDiagram)\b/.test(source) ||
        /(?:%%\s*\{|@|`|<\s*[a-z!/]|(?:https?|javascript|data|file|blob)\s*:|\/\/|\b(?:click|href|link|links|style|classDef|linkStyle|callback|url|icon|image|img|cssClass)\b)/i.test(source) ||
        source.split(/[\n;]/).length > 180 || /[\x00-\x08\x0b\x0c\x0e-\x1f]/.test(source)) throw Error();
    return source;
}

function reportForPost(e, post) {
    const uid = e.users.currentUserId;
    const dm = e.channels.channels[post?.channel_id];
    const content = post?.props?.ghostco_report;
    if (!post || !post.root_id || post.type || post.edit_at || post.delete_at || post.props?.from_webhook ||
        typeof content !== "string" || !content.trim() || content.length > 3000 ||
        !e.users.profiles[post.user_id]?.is_bot || post.props.ghostco_reader !== uid ||
        dm?.type !== "D" || dm.delete_at || dm.name !== [uid,post.user_id].sort().join("__")) return null;
    const escaped = content.replaceAll("`", "｀").replaceAll("@", "＠").replaceAll(":", "：").replace(/\bwww\./gi, "www．");
    const header = /^```\nDONE　J-[a-f0-9]{32}\nDev　/.exec(post.message);
    if (!header || post.message !== header[0] + escaped + "\n```" || /!(?:approve|reject)\b/i.test(content)) return null;
    return content;
}

// Mattermost copies the bundle's siblings to its plugin directory and renames main.js.
// Keep the subpath and the exact origin of that script. No host or post comes from chat.
function diagramAddress(src, origin, id, file) {
    if (!src || !/^diagram-[0-9a-f]{24}\.html$/.test(file)) return "";
    try {
        const base = new URL(src);
        const folders = base.pathname.split("/");
        const script = folders.pop();
        if (base.origin !== origin || base.username || base.password ||
            !["http:", "https:"].includes(base.protocol) ||
            folders.slice(-3).join("/") !== "static/plugins/" + id ||
            !script.startsWith(id + "_") || !/^[a-f0-9]{16}_bundle\.js$/.test(script.slice(id.length+1))) return "";
        return new URL(file, base).href;
    } catch { return ""; }
}

function registerRich(registry, store, frameUrl, openFile) {
    const {createElement:h, useRef, useState, useEffect} = window.React;
    function Figure({language, code, lang}) {
        const english = lang === "en";
        const frame = useRef(null);
        const [original, showText] = useState(false);
        const [bad, fail] = useState(false);
        const [height, setHeight] = useState(140);
        const [loaded, ready] = useState(false);
        let input;
        try { input = prepareDiagram(language, code); } catch { input = ""; }
        const raw = bad || !input || !frameUrl;
        // Don't send a post via an attribute, URL or HTML fragment.
        useEffect(() => {
            if (!input || raw) return;
            let sent = false;
            const timer = setTimeout(() => fail(true), 14000);
            function receive(e) {
                if (!frame.current || e.source !== frame.current.contentWindow || e.origin !== "null") return;
                if (!sent && e.data?.type === "gc-ready") {
                    sent = true;
                    e.source.postMessage({input, lang}, "*");
                } else if (sent && e.data?.type === "gc-drawn" && Number.isFinite(e.data.height)) {
                    clearTimeout(timer);
                    setHeight(Math.min(475, Math.max(90, Math.round(e.data.height))));
                } else if (sent && e.data?.type === "gc-invalid") fail(true);
            }
            window.addEventListener("message", receive);
            ready(true);
            return () => { window.removeEventListener("message", receive); clearTimeout(timer); };
        }, [input, raw, lang]);
        const title = language === "sysml"
            ? (english ? "SysML v2 · Parts and connections" : "SysML v2 · 部品と接続") : "Mermaid";
        const toggle = english ? (original ? "Show diagram" : "Show source") : (original ? "図を表示" : "原文を表示");
        const error = english
                ? "Unable to display this diagram. Check that the syntax is supported."
                : "この図を表示できません。対応する構文を確認してください。";
        return h("figure", {className:"gc-figure", "data-language":language,
            tabIndex:raw ? 0 : undefined, "aria-description":raw ? error : undefined,
            onFocus:e => {
                if (e.target === e.currentTarget) {
                    e.currentTarget.scrollIntoView({block:"center", inline:"nearest"});
                } else if (e.target.matches?.("button:focus-visible")) {
                    e.currentTarget.scrollIntoView({block:"start", inline:"nearest"});
                }
            }},
            h("figcaption", null, title, !raw && h("button", {type:"button",
                onClick: e => { e.stopPropagation(); showText(!original); }}, toggle)),
            raw && h("p", {role:"status"}, error),
            (raw || original) && h("pre", {tabIndex:0, role:"region", lang,
                "aria-label":english ? "Diagram source" : "図の原文"}, h("code", null, code)),
            !raw && loaded && h("iframe", {sandbox:"allow-scripts", src:frameUrl, title, ref:frame,
                referrerPolicy:"no-referrer", hidden:original, style:{height:height+"px"}}));
    }
    function MeasuredArticle({onHeightChange, lang, children, className="gc-rich", figures, uiLang}) {
        const node = useRef(null);
        useEffect(() => {
            if (!node.current || typeof onHeightChange !== "function") return;
            // Mattermost checks overflow only for a strictly positive height. Re-measure
            // the complete attachment after figures, source toggles and changes in width.
            const observer = new ResizeObserver(([entry]) => {
                const height = Math.ceil(entry.contentRect.height);
                if (height > 0) onHeightChange(height);
            });
            observer.observe(node.current);
            return () => observer.disconnect();
        },[onHeightChange]);
        if (!figures?.length) return h("article", {className, lang, ref:node}, children);
        // The last item in a long post is adjacent to the composer in the tab order.
        // Keep all targets local to this rendered copy (channel or thread).
        const jump = (event, index) => {
            event.stopPropagation();
            const figure = node.current?.querySelectorAll(".gc-figure")[index];
            if (figure) (figure.querySelector("figcaption button") || figure).focus();
        };
        const back = event => {
            if (event.key !== "Escape" || event.isComposing) return;
            const figure = event.target.closest(".gc-figure");
            if (!figure) return;
            const index = Array.from(node.current.querySelectorAll(".gc-figure")).indexOf(figure);
            const destination = node.current.querySelectorAll(".gc-figure-nav button")[index];
            if (!destination?.getClientRects().length) return;
            event.preventDefault();
            event.stopPropagation();
            destination.focus();
        };
        const label = uiLang === "en" ? "Find a diagram" : "図を選ぶ";
        return h("article", {className, lang, ref:node, onKeyDown:back}, children,
            h("nav", {className:"gc-figure-nav", lang:uiLang, "aria-label":label},
                h("span", null, label),
                ...figures.map((type, i) => h("button", {
                    type:"button", key:i, onClick:event => jump(event, i)
                }, (i+1) + ". " + (type === "sysml" ? "SysML v2" : "Mermaid")))));

    }
    function RichPost({postId, onHeightChange}) {
        const [, refresh] = useState(0);
        useEffect(() => {
            const read = () => {
                const e = store.getState().entities;
                const p = e.posts.posts[postId];
                return [p, p?.props?.ghostco_citation ? e.posts.posts[p.root_id] : null, e.users.profiles[p?.user_id], e.channels.channels[p?.channel_id],e.users.currentUserId,e.channels.currentChannelId];
            };
            let before = read();
            const stop = store.subscribe(() => {
                const next = read();
                if (next.some((v,i) => before[i] !== v)) {
                    before = next;
                    refresh(value => value+1);
                }
            });
            const redraw = () => refresh(value => value+1);
            window.addEventListener("ghostco-language", redraw);
            redraw();
            return () => {
                window.removeEventListener("ghostco-language", redraw);
                stop();
            };
        },[postId]);
        const e = store.getState().entities;
        const p = e.posts.posts[postId];
        if (!p || p.type || p.edit_at || p.delete_at || p.props?.from_webhook || typeof p.message !== "string") return null;
        const lang = ghostLanguage();
        const copy = replyCopy(e, p, lang);
        const card = copy && replyElements(h, copy, lang);
        const className = copy && (copy.label ? "gc-rich gc-discussion" : "gc-rich gc-brief gc-" + copy.layout);
        if (p.props?.ghostco_drive || (copy?.label && p.props?.ghostco_citation)) {
            const links = openFile ? fileLinks(e,p) : [];
            // A missing or edited parent invalidates the shortcut, not the proposal label.
            if (!links.length) return copy?.label ? h(MeasuredArticle,{onHeightChange,lang,className}, ...card) : null;
            const buttons = links.map(file=>h("button", {
                    type:"button", key:file.id, "aria-haspopup":"dialog", "data-gc-file":file.id,
                    onClick:event=>{
                        event.preventDefault();
                        event.stopPropagation();
                        openFile(postId,file);
                    },
                }, h("span",null,lang==="en"?"Open file":"資料を開く"),
                h("bdi",null,file.name), h("small",null,lang==="en"?"v"+file.version:"第"+file.version+"版")));
            if (card) return h(MeasuredArticle,{onHeightChange, lang, className},
                ...card, h("div", {className:"gc-file-links"}, ...buttons));
            return h(MeasuredArticle,{onHeightChange,lang,className:"gc-file-links"}, ...buttons);
        }
        if (card) return h(MeasuredArticle,{onHeightChange, lang, className}, ...card);
        if (p.props?.ghostco_brief || p.props?.ghostco_discussion) return null;
        const answer = reportForPost(e, p);
        const author = e.users.profiles[p.user_id];
        const uid = e.users.currentUserId;
        const dm = e.channels.channels[p.channel_id];
        const ownAnswer = author?.is_bot && uid && p.user_id !== uid &&
            p.props?.ghostco_kind === "answer" && p.props.ghostco_reader === uid &&
            p.root_id && dm?.type === "D" && !dm.delete_at && dm.name === [uid,p.user_id].sort().join("__");
        const structured = ownAnswer && structuredAnswer(p.message);
        if (!answer && !structured && (!author || (author.is_bot && !ownAnswer) ||
            !/^```(?:mermaid|sysml)\r?$/m.test(p.message) || /!(?:approve|reject)\b/i.test(p.message))) return null;
        const text = answer || p.message;
        const figures = [];
        const blocks = renderRichText(h, text, (language, code, key) => {
            figures.push(language);
            return h(Figure, {key:key + "-" + lang, language, code, lang});
        });
        if (!answer && !structured && !figures.length || blocks.length === 1 && typeof blocks[0] === "string") return null;
        return h(MeasuredArticle, {onHeightChange, figures, uiLang:lang, lang:structured || answer ? replyLanguage(text) : lang},
            answer && h("div", {className:"gc-report-label"}, p.message.split("\n")[1] + "　Dev"),
            ...blocks);
    }
    registry.registerPostMessageAttachmentComponent(RichPost);
}
