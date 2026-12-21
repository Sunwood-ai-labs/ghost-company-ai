// Web App only. No service credentials or remote assets.
(() => {
    "use strict";
    const pluginId = __GHOST_ID__;
    const script = document.currentScript;
    const localFrame = diagramAddress(script?.src, location.origin, pluginId, __GHOST_FRAME__);
    const wallpaper = __GHOST_CSS__;
    const sheet = __GHOST_MENU__;
    const project = "https://github.com/Sunwood-ai-labs/ghost-company-ai/";
    __GHOST_LANGUAGE__
    const guides = () => [
        [tr("依頼と担当", "Requests and roles"), "blob/develop/docs/office.md"],
        [tr("DMでの承認", "Approvals in DMs"), tr("blob/develop/README.ja.md#本人の-dm-から動かす", "blob/develop/docs/getting-started.md#2-connect-the-owners-dm")],
        [tr("差分と検査結果", "Diff and QA results"), "blob/develop/docs/workflow.md"],
        [tr("資料の共有設定", "Page sharing"), "blob/develop/docs/browser.md"],
        [tr("開発予定", "Roadmap"), "blob/develop/docs/roadmap.md"],
        [tr("最新版を入手", "Latest release"), "releases/latest"],
    ];

    const isId = value => typeof value === "string" && /^[a-z0-9]{26}$/.test(value);

    function entry(entities, postId) {
        const post = entities.posts.posts[postId];
        const uid = entities.users.currentUserId;
        if (!post || !isId(uid) || post.props?.ghostco_owner !== uid ||
            !isId(post.channel_id) || !isId(post.root_id) || !isId(post.user_id) ||
            post.edit_at || post.delete_at || post.props.from_webhook ||
            !entities.users.profiles[post.user_id]?.is_bot) return null;
        const parent = entities.posts.posts[post.root_id];
        if (parent && (parent.user_id !== uid || parent.channel_id !== post.channel_id ||
            parent.root_id || parent.delete_at || parent.edit_at)) return null;
        return post;
    }

    function currentRoom(e, channel) {
        const c = e.channels.channels[channel];
        return isId(channel) && e.channels.currentChannelId === channel &&
            c?.id === channel && !c.delete_at && ["G","P"].includes(c.type);
    }

    function roomBase(e) {
        const team = e.teams.teams[e.teams.currentTeamId]?.name;
        if (!team || !/^[a-z0-9_-]+$/.test(team)) throw new Error("team");
        const offset = location.pathname.lastIndexOf("/" + team + "/");
        if (offset < 0) throw new Error("room");
        return location.origin + location.pathname.slice(0, offset);
    }

    async function recentPosts(base, channel) {
        if (!isId(channel)) throw new Error("channel");
        const response = await window.fetch(base + "/api/v4/channels/" + channel + "/posts?per_page=100&collapsedThreads=false", {
            method: "GET", credentials: "same-origin", mode: "same-origin", redirect: "error",
            cache: "no-store", signal: AbortSignal.timeout(6000),
        });
        if (!response.ok) throw new Error("posts");
        return response.json();
    }

    // A newly opened room can have no replies in Redux. Read the signed-in
    // member's recent posts only on demand, without adding data to the store.
    async function recentOwner(e, channel) {
        if (!currentRoom(e, channel) || !isId(e.users.currentUserId)) return null;
        const {order, posts} = await recentPosts(roomBase(e), channel);
        const view = {...e, posts:{posts}};
        let result = null;
        for (const id of order) {
            const post = isId(id) && entry(view,id);
            if (!post || post.id !== id || post.channel_id !== channel ||
                !Number.isSafeInteger(post.create_at) || posts[post.root_id]?.id !== post.root_id) continue;
            const ticket = typeof post.message === "string" && post.message.match(/\bG-[0-9A-F]{4}-[0-9A-F]{4}\b/);
            if (ticket && (!result || result.post.create_at < post.create_at)) {
                result = {post, ticket:ticket[0]};
            }
        }
        return result;
    }

    // Never put a private permalink in a room post, or build one from message text.
    async function openPrivate(store, postId, channel) {
        const e = store.getState().entities;
        const post = channel ? (await recentOwner(e,channel))?.post : entry(e,postId);
        if (!post || post.id !== postId) return false;
        const team = e.teams.teams[e.teams.currentTeamId]?.name;
        const base = roomBase(e);
        const pair = [post.user_id, e.users.currentUserId].sort().join("__");
        const rooms = Object.values(e.channels.channels).filter(c =>
            c.type === "D" && c.name === pair && isId(c.id) && !c.delete_at);
        if (rooms.length !== 1) return false;
        const dm = rooms[0].id;
        const {order, posts} = await recentPosts(base,dm);
        const replies = order.map(id => posts[id]).filter(p =>
            p && isId(p.id) && isId(p.root_id) && p.user_id === post.user_id &&
            p.channel_id === dm && !p.edit_at && !p.delete_at && !p.props?.from_webhook &&
            p.props?.ghostco_room === post.channel_id && p.props?.ghostco_root === post.root_id);
        const current = store.getState().entities;
        if (!replies.length || replies.some(p => p.root_id !== replies[0].root_id) ||
            (channel ? !currentRoom(current,channel) : !entry(current,postId)) ||
            !current.users.profiles[post.user_id]?.is_bot || current.users.currentUserId !== e.users.currentUserId ||
            current.teams.currentTeamId !== e.teams.currentTeamId) return false;
        location.assign(base + "/" + team + "/pl/" + replies[0].id);
        return true;
    }

    function registerPrivate(registry, store) {
        const {createElement: h, useEffect, useState} = window.React;
        // Collapse past approval notices to one action per loaded room thread.
        const byPosts = new WeakMap();
        const key = p => [p.channel_id, p.root_id, p.user_id, p.props.ghostco_owner].join("/");
        function latest(postId) {
            const e = store.getState().entities;
            const notice = entry(e, postId);
            if (!notice) return false;
            const posts = e.posts.posts;
            if (!byPosts.has(posts)) {
                const list = new Map();
                for (const p of Object.values(posts)) {
                    if (!p?.props?.ghostco_owner || p.edit_at || p.delete_at || p.props.from_webhook) continue;
                    const previous = list.get(key(p));
                    if (!previous || p.create_at >= previous.create_at) list.set(key(p), p);
                }
                byPosts.set(posts, list);
            }
            return byPosts.get(posts).get(key(notice))?.id === postId;
        }
        function Attachment({postId}) {
            const e = store.getState().entities;
            const p = e.posts.posts[postId];
            const commands = postCommands(p, store);
            const privateReport = p?.props?.ghostco_root && e.channels.channels[p.channel_id]?.type === "D" &&
                e.users.profiles[p.user_id]?.is_bot;
            const title = receiptTitle(p, store);
            if (commands.length || title) return h(GhostCommandMarker, {
                postId, tokens:commands.map(c=>c.value), privateReport, title,
            });
            if (privateReport) {
                return h("span", {hidden: true, className: "gc-private-marker"});
            }
            if (!p || p.delete_at || p.edit_at || p.props?.from_webhook ||
                !e.users.profiles[p.user_id]?.is_bot) return null;
            const role = p.props?.ghostco_role;
            const state = p.props?.ghostco_state;
            const marker = (["QA", "Dev", "Research"].includes(role) || isId(p.props?.ghostco_owner))
                ? h("span", {hidden: true, className: "gc-role-marker",
                    "data-role": role, "data-state": state}) : null;
            return entry(e, postId)
                ? h(window.React.Fragment, null, marker, h(OpenThread, {postId})) : marker;
        }
        function OpenThread({postId}) {
            useGhostLanguage();
            const [state, setState] = useState("idle");
            const [visible, setVisible] = useState(() => latest(postId));
            useEffect(() => {
                const refresh = () => setVisible(latest(postId));
                const unsubscribe = store.subscribe(refresh);
                refresh();
                return unsubscribe;
            }, [postId]);
            if (!visible) return null;
            async function open(event) {
                event.preventDefault();
                event.stopPropagation();
                setState("loading");
                try {
                    if (await openPrivate(store, postId)) return;
                } catch { /* Account or server may have changed. Do not expose details. */ }
                setState("unavailable");
            }
            return h("div", {className: "gc-private"},
                h("button", {
                    type: "button", className: "gc-private-open", onClick: open,
                    disabled: state === "loading",
                }, state === "loading" ? tr("DMを確認中…", "Checking your DM…") : tr("この案件のDMを開く", "Open this case in DM")),
                state === "unavailable" && h("span", {role: "status"},
                    tr("受付のDMで案件番号を探し、その投稿の「返信」を開いてください。", "Find the case number in your coordinator DM and open the replies on that post.")));
        }
        registry.registerPostMessageAttachmentComponent(Attachment);
    }

    function put(parent, tag, text, cls) {
        const el = document.createElement(tag);
        if (cls) el.className = cls;
        if (text) el.textContent = text;
        parent.append(el);
        return el;
    }

    __GHOST_RICH__
    __GHOST_WORKSPACE__

    window.registerPlugin(pluginId, {
        initialize(registry, store) {
            initializeLanguage(store);
            registry.registerMessageWillFormatHook((post, message) => formatGhostCommand(post, message, store));
            registerPrivate(registry, store);
            const background = put(document.head, "style", wallpaper);
            background.id = "ghostco-wallpaper";
            const css = put(document.head, "style", sheet);
            const dialog = put(document.body, "dialog");
            dialog.id = "ghostco-guide";
            dialog.setAttribute("aria-labelledby", "ghostco-guide-title");
            const head = put(dialog, "div", "", "gc-head");
            put(head, "h2", "Ghost Company").id = "ghostco-guide-title";
            const close = put(head, "button", tr("閉じる", "Close"));
            close.type = "button";
            close.addEventListener("click", () => dialog.close());
            const main = put(dialog, "div", "", "gc-main");
            function localizeGuide() {
                const colors = main.querySelector(".gc-color-guide");
                main.replaceChildren();
                dialog.lang = ghostLanguage();
                close.textContent = tr("閉じる", "Close");
                put(main, "h3", tr("仕事を頼むには", "How to request work"));
                put(main, "p", tr("依頼主が「@all」と依頼を送ります。進み具合は依頼の下の「返信」から確認できます。", "As the requester, start a message with @team and describe the task. Open the replies below it to follow progress."));
                const roles = put(main, "ul");
                for (const name of [tr("リン　受付", "Rin · Coordinator"), tr("シオリ　調査", "Shiori · Research"), tr("タクミ　開発", "Takumi · Development"), tr("ミオ　検査（QA）", "Mio · QA")]) {
                    put(roles, "li", name);
                }
                put(main, "p", tr("依頼主は通知の「この案件のDMを開く」からリンとの返信欄へ。検査後は !review で差分を確認できます。ほかの参加者は部屋で進捗を追えます。", "Choose Open this case in DM to go to the private thread with Rin. After QA, send !review to see the changes. Other members can follow progress in the room."));
                put(main, "h3", tr("受付だけに相談する", "Ask the coordinator directly"));
                put(main, "p", tr("受付のDMで、名前に読点を付けて「リン、」のように新しい質問を始めます。回答はその投稿の返信欄に届きます。", "Start a new DM post with the coordinator’s name and a comma, such as “Rin, ”. Open its replies to see the answer."));
                put(main, "p", tr("接続先は !models で確認できます。受付だけを変えるには !models set single 登録名 を送ります。", "Send !models to see the available connections. To change only the coordinator’s, send !models set single NAME."));
                put(main, "h3", tr("使い方と設定", "Help and settings"));
                const links = put(main, "nav");
                links.setAttribute("aria-label", tr("GitHubの公開資料を別タブで開く", "Open public GitHub guides in a new tab"));
                for (const [label, path] of guides()) {
                    const a = put(links, "a", label);
                    a.href = project + path;
                    a.rel = "noopener noreferrer";
                    a.target = "_blank";
                    const arrow = put(a, "span", "↗");
                    arrow.setAttribute("aria-hidden", "true");
                }
                put(main, "p", tr("リンク先はGitHubです。資料の共有は、ブラウザ担当のPCで ghostco panel を起動し、そのPCで設定します。", "These links open GitHub. For page sharing, run ghostco panel on the computer hosting the browser and open the panel there."));
                if (colors) main.append(colors);
                const toggle = put(main, "label");
                const box = put(toggle, "input");
                box.type = "checkbox";
                box.checked = !background.disabled;
                put(toggle, "span", tr("会話の背景にGhostを表示する", "Show Ghost wallpaper in chat"));
                box.addEventListener("change", () => { background.disabled = !box.checked; });
                put(main, "small", tr("このタブを再読み込みすると初期設定に戻ります。強制色や高コントラストの環境では自動で無地になります。", "Reloading this tab restores the default. Forced colors and high contrast turn the pattern off."));
            }
            localizeGuide();
            const open = () => {
                if (dialog.isConnected && !dialog.open) {
                    dialog.showModal();
                    dialog.scrollTop = 0;
                    close.focus();
                }
            };
            const logo = __GHOST_LOGO__;
            const identity = __GHOST_IDENTITY__;
            const covers = identity.covers ? channelCovers(registry, store, identity) : null;
            const removeWorkspace = mountWorkspace(registry, store, open, logo, covers);
            const removeSidebar = ghostSidebar(store);
            const removeIdentity = mountIdentity(store, logo, identity);
            // Mattermost's global Escape handler can consume the dialog's native cancel.
            const onKey = (event) => {
                if (!dialog.open) return keepCodeArrows(event);
                if (event.key !== "Escape" || event.isComposing) return;
                event.preventDefault();
                event.stopPropagation();
                dialog.close();
            };
            window.addEventListener("keydown", onKey, true);
            const label = localizedLabel("Ghost Company の使い方", "Ghost Company guide");
            // The narrow thread layout omits the channel plugin rail. Keep a text
            // entry point beside the thread controls without touching any posts.
            const guide = document.createElement("button");
            guide.className = "gc-thread-help";
            guide.type = "button";
            const translateGuide = () => {
                guide.textContent = tr("案内", "Guide");
                guide.setAttribute("aria-label", tr("Ghost Company の使い方", "Ghost Company guide"));
                if (dialog.lang !== ghostLanguage()) localizeGuide();
            };
            translateGuide();
            window.addEventListener("ghostco-language", translateGuide);
            guide.setAttribute("aria-haspopup", "dialog");
            guide.addEventListener("click", open);
            const mount = () => {
                const controls = document.getElementById("rhsCloseButton")?.parentElement;
                if (controls?.parentElement && guide.parentElement !== controls.parentElement) {
                    controls.before(guide);
                }
            };
            const observer = new MutationObserver(mount);
            observer.observe(document.body, {subtree: true, childList: true});
            mount();
            const icon = window.React.createElement("img", {
                alt: "Ghost Company", id: "ghostco-guide-icon", src: logo, width: 23, height: 18,
            });
            registry.registerChannelHeaderButtonAction(icon, open, label, label);
            registry.registerMainMenuAction(label, open, icon);
            this.cleanup = () => {
                removeSidebar();
                covers?.close();
                removeIdentity();
                window.removeEventListener("ghostco-language", translateGuide);
                removeWorkspace();
                observer.disconnect();
                window.removeEventListener("keydown", onKey, true);
                guide.remove();
                if (dialog.open) dialog.close();
                for (const node of [dialog, css, background]) node.remove();
            };
        },
        uninitialize() {
            if (this.cleanup) this.cleanup();
        },
    });
})();
