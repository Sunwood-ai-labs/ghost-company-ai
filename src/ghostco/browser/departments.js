async function ghostDepartments(site, teamId, current, change) {
    class DepartmentError extends Error {}
    const identity = value => typeof value === "string" && /^[a-z0-9]{26}$/.test(value);
    function requireValid(ok) {
        if (!ok) throw new DepartmentError("invalid");
    }
    function check() {
        try { if (current() === true) return; } catch {}
        throw new DepartmentError("changed");
    }
    function shape(value, keys) {
        return value && typeof value === "object" && !Array.isArray(value) &&
            Reflect.ownKeys(value).length === keys.length &&
            keys.every(key => Object.prototype.hasOwnProperty.call(value,key));
    }
    function validate(list) {
        requireValid(shape(list,["team_id","can_manage","channels"]) && list.team_id === teamId &&
            typeof list.can_manage === "boolean" && Array.isArray(list.channels));
        const ids = new Set(), names = new Set();
        for (const row of list.channels) {
            requireValid(shape(row,["id","name","display_name","registered"]) &&
                identity(row.id) && !ids.has(row.id) && !names.has(row.name) &&
                typeof row.name === "string" && /^[a-z0-9][a-z0-9_-]{0,63}$/.test(row.name) &&
                typeof row.display_name === "string" && row.display_name.trim() &&
                row.display_name.length <= 255 && !/[\x00-\x1f\x7f]/.test(row.display_name) &&
                typeof row.registered === "boolean" && (list.can_manage || row.registered));
            ids.add(row.id);
            names.add(row.name);
        }
        return list;
    }
    async function read(response) {
        const limit = 2 << 20;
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
        } catch { throw new DepartmentError("invalid"); }
    }
    async function request(payload) {
        check();
        const controller = new AbortController();
        const timer = setTimeout(() => controller.abort(),15000);
        try {
            const method = payload ? "POST" : "GET";
            const headers = {"X-Ghost-Departments":"1"};
            if (payload) headers["Content-Type"] = "application/json";
            const options = ghostPreferencesClient(site).getOptions({method, headers});
            requireValid(options?.headers);
            const init = {...options,method,body:payload ? JSON.stringify(payload) : undefined,
                mode:"same-origin",credentials:"same-origin",cache:"no-store",
                redirect:"error",signal:controller.signal};
            check();
            const response = await fetch(site + "/plugins/ai.sunwood.ghost-company/departments/" + teamId,init);
            check();
            if (response.status === 401 || response.status === 403) throw new DepartmentError("denied");
            if (response.status === 409) throw new DepartmentError("conflict");
            if (response.status !== 200) throw new DepartmentError("unavailable");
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
        requireValid(identity(teamId) && typeof site === "string");
        const url = new URL(site);
        if (url.origin !== location.origin || !(url.protocol === "https:" ||
            (url.protocol === "http:" && ["localhost", "127.0.0.1", "[::1]"].includes(url.hostname))))
            throw new DepartmentError("origin");
        requireValid(site === url.origin + (url.pathname === "/" ? "" : url.pathname) &&
            /^(?:\/[\w.-]+)*$/.test(site.slice(url.origin.length)));
        let update;
        if (change !== undefined) {
            requireValid(shape(change,["channel_id","registered"]));
            update = {channel_id:change.channel_id,registered:change.registered};
            requireValid(identity(update.channel_id) && typeof update.registered === "boolean");
            const saved = await request(update);
            check();
            requireValid(saved.can_manage && saved.channels.some(row =>
                row.id === update.channel_id && row.registered === update.registered));
        }
        const list = await request();
        check();
        if (update) {
            if (!list.can_manage) throw new DepartmentError("denied");
            if (!list.channels.some(row => row.id === update.channel_id && row.registered === update.registered))
                throw new DepartmentError("conflict");
        }
        return list;
    } catch (error) {
        throw new Error(error instanceof DepartmentError ? error.message : "unavailable");
    }
}
