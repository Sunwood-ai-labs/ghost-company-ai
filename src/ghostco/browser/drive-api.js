function ghostDriveClient(site, user, channel, current) {
    const maxFile = 8 << 20, maxIndex = 500 << 10;
    const identity = v => typeof v === "string" && /^[a-z0-9]{26}$/.test(v);
    const encoder = new TextEncoder();
    class DriveError extends Error {}
    function requireValid(ok) {
        if (!ok) throw new DriveError("invalid");
    }
    function check() {
        try { if (current() === true) return; } catch {}
        throw new DriveError("changed");
    }
    function label(v) {
        return typeof v === "string" && v.length > 0 && v.length <= 255 &&
            v.trim() === v && !v.endsWith(".") && encoder.encode(v).length <= 255 &&
            /^[\p{L}\p{M}\p{N}\p{P}\p{S} 　]+$/u.test(v) &&
            !/[/\\:∕⁄⧸／＼﹨∖⧵\u2800\p{Default_Ignorable_Code_Point}]/u.test(v);
    }
    requireValid(identity(user) && identity(channel) && typeof current === "function");
    let url;
    try { url = new URL(site); } catch { throw new DriveError("invalid"); }
    requireValid(typeof site === "string");
    if (url.origin !== location.origin ||
        !(url.protocol === "https:" || (url.protocol === "http:" &&
            ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname))))
        throw new DriveError("origin");
    requireValid(
        !site.endsWith("/") && !/[\s\\?#\x00-\x1f\x7f]/.test(site) &&
        site === url.origin + (url.pathname === "/" ? "" : url.pathname) &&
        !/%(?:2f|5c)/i.test(url.pathname));
    const base = site + "/plugins/ai.sunwood.ghost-company/drive/" + channel;

    function revision(r) {
        requireValid(r && typeof r === "object" && !Array.isArray(r) &&
            Object.keys(r).sort().join(",") === "author,case,channel,created,digest,id,name,size,version" &&
            r.channel === channel && identity(r.author) && label(r.case) && label(r.name) &&
            typeof r.id === "string" && /^[0-9a-f]{32}$/.test(r.id) &&
            typeof r.digest === "string" && /^[0-9a-f]{64}$/.test(r.digest) &&
            Number.isSafeInteger(r.created) && r.created > 0 &&
            Number.isInteger(r.version) && r.version >= 1 && r.version <= 300 &&
            Number.isInteger(r.size) && r.size >= 1 && r.size <= maxFile);
        return r;
    }
    async function digest(bytes) {
        const hash = await crypto.subtle.digest("SHA-256", bytes);
        return Array.from(new Uint8Array(hash), b => b.toString(16).padStart(2, "0")).join("");
    }
    async function request(row, payload) {
        check();
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(), 15000);
        try {
            const method = payload ? "POST" : "GET";
            const headers = {"X-Ghost-Drive":"1"};
            if (payload) headers["Content-Type"] = "application/json";
            const options = ghostPreferencesClient(site).getOptions({method, headers});
            requireValid(options && options.headers);
            check();
            const response = await fetch(base + (row ? "/" + row.id : ""), {
                ...options, method, body: payload ? JSON.stringify(payload) : undefined,
                mode:"same-origin", credentials:"same-origin", cache:"no-store",
                redirect:"error", signal:controller.signal
            });
            check();
            if (response.status !== (payload ? 201 : 200)) {
                const codes = {400:"invalid", 401:"denied", 403:"denied", 409:"conflict",
                    413:"invalid", 415:"invalid", 507:"full"};
                throw new DriveError(codes[response.status] || "unavailable");
            }
            const type = response.headers.get("content-type")?.split(";")[0].trim().toLowerCase();
            requireValid(type === (row ? "application/octet-stream" : "application/json"));
            const limit = row ? row.size : maxIndex;
            const length = response.headers.get("content-length");
            const compressed = response.headers.get("content-encoding");
            if (length !== null && (!compressed || compressed === "identity")) {
                requireValid(/^\d+$/.test(length) && Number(length) <= limit);
            }
            requireValid(response.body);
            const reader = response.body.getReader();
            const bytes = new Uint8Array(limit);
            let offset = 0;
            for (let i = 0; i <= limit; i++) {
                const {done, value} = await reader.read();
                check();
                if (done) break;
                requireValid(value.length > 0 && value.length <= limit - offset);
                bytes.set(value, offset);
                offset += value.length;
            }
            if (length !== null && (!compressed || compressed === "identity")) {
                requireValid(offset === Number(length));
            }
            if (row) {
                requireValid(offset === row.size && await digest(bytes) === row.digest);
                return bytes;
            }
            try { return JSON.parse(new TextDecoder("utf-8", {fatal:true}).decode(bytes.subarray(0, offset))); }
            catch { throw new DriveError("invalid"); }
        } finally {
            clearTimeout(timer);
            controller.abort();
            check();
        }
    }
    async function guarded(action) {
        check();
        try { return await action(); }
        catch (error) {
            throw new Error(error instanceof DriveError ? error.message : "unavailable");
        } finally { check(); }
    }
    return {
        list: () => guarded(async () => {
            const rows = await request();
            requireValid(Array.isArray(rows) && rows.length <= 300);
            const ids = new Set(), versions = new Map();
            let total = 0;
            // Go returns reverse append order. Timestamps can tie or move backwards.
            for (let i = rows.length - 1; i >= 0; i--) {
                const r = revision(rows[i]);
                const key = r.case + "/" + r.name;
                total += r.size;
                requireValid(!ids.has(r.id) && total <= (64 << 20) &&
                    r.version === (versions.get(key) || 0) + 1);
                ids.add(r.id);
                versions.set(key, r.version);
            }
            return rows;
        }),
        read: row => guarded(() => request(revision({...row}))),
        put: (folder, name, expected, bytes) => guarded(async () => {
            requireValid(label(folder) && label(name) && Number.isInteger(expected) &&
                expected >= 0 && expected < 300 && bytes instanceof Uint8Array &&
                bytes.length >= 1 && bytes.length <= maxFile);
            const data = new Uint8Array(bytes);
            const hash = await digest(data);
            check();
            const parts = [];
            for (let i = 0; i < data.length; i += 24576) {
                parts.push(btoa(String.fromCharCode(...data.subarray(i, i + 24576))));
            }
            const row = revision(await request(null, {case:folder, name, expected, content:parts.join("")}));
            requireValid(row.author === user && row.case === folder && row.name === name &&
                row.version === expected + 1 && row.size === data.length && row.digest === hash);
            const saved = await request(row);
            requireValid(data.every((byte, i) => saved[i] === byte));
            return row;
        })
    };
}
