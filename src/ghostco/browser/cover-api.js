async function ghostChannelCover(site, channelId, current, change) {
    class CoverError extends Error {}
    const identity = value => typeof value === "string" && /^[a-z0-9]{26}$/.test(value);
    function requireValid(ok) {
        if (!ok) throw new CoverError("invalid");
    }
    function check() {
        try { if (current() === true) return; } catch {}
        throw new CoverError("changed");
    }
    function shape(value, keys) {
        return value && typeof value === "object" && !Array.isArray(value) &&
            Reflect.ownKeys(value).length === keys.length &&
            keys.every(key => Object.prototype.hasOwnProperty.call(value,key));
    }
    const revision = value => Number.isSafeInteger(value) && value >= 0;
    function validateImage({preset,image}) {
        if (preset !== "custom") {
            requireValid(["default","welcome","news","lounge","sales","dev","qa","ops","project"]
                .includes(preset) && image === "");
            return;
        }
        requireValid(typeof image === "string" && image.length <= 614400 && image.length % 4 === 0);
        let png;
        try { png = atob(image); } catch { throw new CoverError("invalid"); }
        requireValid(png.length >= 33 && png.length <= 460800 && btoa(png) === image &&
            png.startsWith("\x89PNG\r\n\x1a\n\x00\x00\x00\x0dIHDR"));
        const header = new DataView(Uint8Array.from(png.slice(16,24),c => c.charCodeAt(0)).buffer);
        const width = header.getUint32(0), height = header.getUint32(4);
        requireValid(width >= 300 && width <= 1500 && width === height * 3);
    }
    function validate(data) {
        requireValid(shape(data,["channel_id","can_manage","revision","preset","image"]) &&
            data.channel_id === channelId && typeof data.can_manage === "boolean" && revision(data.revision));
        validateImage(data);
        return data;
    }
    function verify(data,update) {
        if (!data.can_manage) throw new CoverError("denied");
        if (data.revision !== update.expected + 1 || data.preset !== update.preset)
            throw new CoverError("conflict");
    }
    async function read(response) {
        const limit = 1 << 20;
        const mime = response.headers.get("content-type")?.split(";")[0].trim().toLowerCase();
        requireValid(mime === "application/json" && response.body);
        const length = response.headers.get("content-length");
        const encoding = response.headers.get("content-encoding");
        const plain = !encoding || encoding === "identity";
        if (length !== null) requireValid(/^\d+$/.test(length) && Number(length) <= limit);
        const reader = response.body.getReader();
        const bytes = new Uint8Array(limit);
        let offset = 0;
        for (let i = 0; i <= limit; i++) {
            const {done,value} = await reader.read();
            check();
            if (done) break;
            requireValid(value.length > 0 && value.length <= limit - offset);
            bytes.set(value,offset);
            offset += value.length;
        }
        if (plain && length !== null) requireValid(offset === Number(length));
        try {
            return JSON.parse(new TextDecoder("utf-8",{fatal:true}).decode(bytes.subarray(0,offset)));
        } catch { throw new CoverError("invalid"); }
    }
    async function request(payload) {
        check();
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(),15000);
        try {
            const method = payload ? "POST" : "GET";
            const headers = {"X-Ghost-Cover":"1"};
            if (payload) headers["Content-Type"] = "application/json";
            const options = ghostPreferencesClient(site).getOptions({method, headers});
            requireValid(options?.headers);
            const init = {...options,method,body:payload ? JSON.stringify(payload) : undefined,
                mode:"same-origin",credentials:"same-origin",cache:"no-store",
                redirect:"error",signal:controller.signal};
            check();
            const response = await fetch(site + "/plugins/ai.sunwood.ghost-company/covers/" + channelId,init);
            check();
            if (response.status === 401 || response.status === 403) throw new CoverError("denied");
            if (response.status === 409) throw new CoverError("conflict");
            if (response.status !== 200) throw new CoverError("unavailable");
            requireValid(!response.redirected);
            const data = await read(response);
            check();
            return validate(data);
        } finally {
            clearTimeout(timer);
            controller.abort();
        }
    }
    try {
        check();
        requireValid(identity(channelId) && typeof site === "string");
        let url;
        try { url = new URL(site); } catch { throw new CoverError("origin"); }
        if (url.origin !== location.origin || !(url.protocol === "https:" ||
            (url.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname))))
            throw new CoverError("origin");
        requireValid(site === url.origin + (url.pathname === "/" ? "" : url.pathname) &&
            /^(?:\/[\w.-]+)*$/.test(site.slice(url.origin.length)));
        let update, saved;
        if (change !== undefined) {
            requireValid(shape(change,["expected","preset","image"]));
            update = {expected:change.expected,preset:change.preset,image:change.image};
            requireValid(revision(update.expected) && update.expected < Number.MAX_SAFE_INTEGER);
            validateImage(update);
            saved = await request(update);
            check();
            verify(saved,update);
        }
        const cover = await request();
        check();
        if (update) {
            verify(cover,update);
            // Uploaded PNGs are re-encoded on the server. Compare the two server responses.
            if (cover.image !== saved.image) throw new CoverError("conflict");
        }
        return cover;
    } catch (error) {
        throw new Error(error instanceof CoverError ? error.message : "unavailable");
    }
}
