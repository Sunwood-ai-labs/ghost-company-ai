// Included within the web app plugin's IIFE.
function ghostChannelKind(channel) {
    if (!channel || !["O", "P"].includes(channel.type) || channel.delete_at ||
        channel.shared || channel.is_shared || channel.remote_id) return "";
    for (const raw of [channel.name, channel.display_name]) {
        if (typeof raw !== "string") continue;
        const name = raw.normalize("NFKC").toLowerCase().trim();
        if (/雑談|(?:^|[^a-z0-9])off[ _-]*topic(?:$|[^a-z0-9])/.test(name)) return "chat";
        if (/全員|(?:^|[^a-z0-9])town[ _-]*square(?:$|[^a-z0-9])/.test(name)) return "town";
        if (/全体連絡|お知らせ|(?:^|[^a-z0-9])announcements?(?:$|[^a-z0-9])/.test(name)) return "news";
        if (/共同案件|\b(?:joint|shared|cross[ _-]team)[ _-]+projects?\b/.test(name)) return "project";
        if (/営業部(?![一-龯])|(?:^|[ _-])sales(?:$|[ _-])/.test(name)) return "sales";
        if (/開発室|開発部(?![一-龯])|(?:^|[^a-z0-9])(?:engineering|development|dev)(?:$|[^a-z0-9])/.test(name)) return "dev";
        if (/品質保証部(?![一-龯])|(?:^|[ _-])(?:qa|quality[ _-]+assurance)(?:$|[ _-])|^quality$/.test(name)) return "qa";
        if (/運用部(?![一-龯])|(?:^|[ _-])(?:operations|ops)(?:$|[ _-])/.test(name)) return "ops";
    }
    return "room";
}

// A channel slug only identifies a room within its current team.
function ghostChannelIndex(channels, team) {
    const result = new Map();
    if (!team) return result;
    const seen = new Set();
    for (const channel of channels) {
        if (!channel?.name || team !== channel.team_id || channel.delete_at) continue;
        const name = channel.name;
        if (seen.has(name)) result.delete(name);
        else result.set(name, channel);
        seen.add(name);
    }
    return result;
}

function ghostSidebar(store) {
    const root = document.documentElement;
    const contrast = window.matchMedia("(forced-colors: active)");
    const prefix = "sidebarItem_";
    const selector = '.SidebarChannel a.SidebarLink[id^="sidebarItem_"]';
    const paths = {
        chat: ["M8 4h8q5 0 5 5v4q0 5-5 5h-5l-6 3 1-4q-3-1-3-5V9q0-5 5-5Z", "M8 11h.1m3.9 0h.1m3.9 0h.1"],
        town: ["M3 20V10l5-4 4 3V4l5-2 4 3v15Z", "M8 20v-5m8-7h1m-1 4h1m-1 4h1"],
        sales: ["M3 5h18v14H3Z", "m6 15 4-4 3 2 5-5m-4 0h4v4"],
        qa: ["M12 2 21 6v5q0 7-9 11-9-4-9-11V6Z", "m8 12 3 3 5-6"],
        ops: ["M2 5h20v14H2Z", "M3 12h5l2-4 4 8 2-4h5"],
        project: ["M2 5h8l3 3h9v12H2Z", "M9 14h6m-3-3v6"],
        dev: ["M9 3h6q7 0 7 7v4q0 7-7 7H9q-7 0-7-7v-4q0-7 7-7Z", "m8 9-3 3 3 3m8-6 3 3-3 3m-3-8-2 10"],
        news: ["M4 9h5l10-5v15L9 15H4q-2-3 0-6Z", "M9 9v6m-3 0 2 6h3l-1-5m12-5v2"],
        room: ["M10 3 6 21M18 3l-4 18M4 9h17M3 15h17"],
    };
    function draw(kind) {
        const ns = "http://www.w3.org/2000/svg";
        const svg = document.createElementNS(ns, "svg");
        svg.setAttribute("class", "gc-channel-icon");
        svg.setAttribute("data-kind", kind);
        svg.setAttribute("aria-hidden", "true");
        svg.setAttribute("focusable", "false");
        svg.setAttribute("viewBox", "0 0 24 24");
        svg.setAttribute("width", "18");
        svg.setAttribute("height", "18");
        for (const d of paths[kind]) {
            const path = document.createElementNS(ns, "path");
            path.setAttribute("d", d);
            svg.appendChild(path);
        }
        return svg;
    }

    let sidebar, channels, team, categoryOrder, categories, frame, stopped = false;
    let grouped = false;
    const owned = new Map();
    let byName = new Map();
    const dirty = new Set();
    let scan = true;
    function clear(link) {
        owned.get(link)?.remove();
        owned.delete(link);
    }
    function reconcile(link) {
        const name = link.id.slice(prefix.length);
        const channel = byName.get(name);
        const kind = ghostChannelKind(channel);
        const original = link.firstElementChild;
        if (!kind || !sidebar?.contains(link) || !link.matches(selector) ||
            link.matches(".muted, .unread-title") || link.closest(".SidebarChannel.unread") ||
            !link.getAttribute("href")?.endsWith("/channels/" + name) ||
            !original?.matches(channel.type === "P" ? "i.icon.icon-lock-outline" : "i.icon.icon-globe")) {
            clear(link);
            return;
        }
        const old = owned.get(link);
        if (old && old === original.nextElementSibling && old.dataset.kind === kind) return;
        clear(link);
        const svg = draw(kind);
        original.after(svg);
        owned.set(link, svg);
    }
    function schedule() {
        if (!stopped && frame == null) frame = window.requestAnimationFrame(flush);
    }
    function refresh() {
        scan = true;
        schedule();
    }
    function stateChanged() {
        const entities = store.getState().entities;
        const next = entities?.channels?.channels;
        const current = entities?.teams?.currentTeamId;
        const byId = entities?.channelCategories?.byId;
        const order = entities?.channelCategories?.orderByTeam?.[current];
        if (categoryOrder !== order || categories !== byId || team !== current) {
            categories = byId;
            categoryOrder = order;
            const active = Boolean(current && Array.isArray(order) && order.some(id =>
                byId?.[id]?.team_id === current && byId[id].type === "custom"));
            if (active !== grouped) {
                grouped = active;
                schedule();
            }
        }
        if (channels === next && team === current) return;
        channels = next;
        team = current;
        byName = ghostChannelIndex(Object.values(channels || {}), team);
        refresh();
    }
    const rows = new MutationObserver(records => {
        let detached = false;
        for (const record of records) {
            if (record.addedNodes.length === 1 && !record.removedNodes.length &&
                record.addedNodes[0] === owned.get(record.target)) continue;
            const link = record.target.closest("a");
            if (link) dirty.add(link);
            else if (record.target.matches(".SidebarChannel") ||
                (record.attributeName === "class" && record.oldValue?.split(/\s+/).includes("SidebarChannel"))) {
                record.target.querySelectorAll("a.SidebarLink").forEach(a => dirty.add(a));
            }
            for (const node of record.addedNodes) {
                if (node.nodeType !== 1 || node.matches(".gc-channel-icon")) continue;
                if (node.matches(selector)) dirty.add(node);
                else if (!link) node.querySelectorAll(selector).forEach(a => dirty.add(a));
            }
            if (!link && record.removedNodes.length) detached = true;
        }
        if (detached) {
            for (const a of owned.keys()) if (!sidebar.contains(a)) dirty.add(a);
        }
        if (dirty.size) schedule();
    });
    function flush() {
        frame = null;
        if (stopped) return;
        const next = document.getElementById("SidebarContainer");
        if (next !== sidebar) {
            rows.disconnect();
            sidebar?.removeAttribute("data-gc-groups");
            sidebar = next;
            if (sidebar) rows.observe(sidebar, {subtree: true, childList: true,
                attributeOldValue: true, attributeFilter: ["class", "id", "href"]});
            scan = true;
        }
        sidebar?.toggleAttribute("data-gc-groups", grouped);
        if (!sidebar || root.dataset.gcPalette === "native" || contrast.matches) {
            for (const link of owned.keys()) clear(link);
        } else {
            if (scan) {
                for (const link of owned.keys()) dirty.add(link);
                sidebar.querySelectorAll(selector).forEach(a => dirty.add(a));
            }
            dirty.forEach(reconcile);
        }
        dirty.clear();
        scan = false;
    }
    const mount = new MutationObserver(() => {
        if (sidebar !== document.getElementById("SidebarContainer")) refresh();
    });
    mount.observe(root, {childList: true, subtree: true});
    const palette = new MutationObserver(refresh);
    palette.observe(root, {attributeFilter: ["data-gc-palette"]});
    contrast.addEventListener("change", refresh);
    const unsubscribe = store.subscribe(stateChanged);
    stateChanged();
    refresh();
    return () => {
        if (stopped) return;
        stopped = true;
        unsubscribe();
        contrast.removeEventListener("change", refresh);
        mount.disconnect();
        sidebar?.removeAttribute("data-gc-groups");
        palette.disconnect();
        rows.disconnect();
        if (frame != null) window.cancelAnimationFrame(frame);
        for (const link of owned.keys()) clear(link);
        dirty.clear();
        byName.clear();
    };
}
