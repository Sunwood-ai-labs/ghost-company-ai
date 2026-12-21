const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const {createHash, webcrypto} = require("node:crypto");
const local = path.join(__dirname, "drive-api.js");
const source = fs.readFileSync(fs.existsSync(local) ? local :
    path.join(__dirname, "../src/ghostco/browser/drive-api.js"), "utf8");
const origin = "https://office.invalid", site = origin + "/group/mm";
const user = "u".repeat(26), channel = "c".repeat(26);
const base = site + "/plugins/ai.sunwood.ghost-company/drive/" + channel;
const bytes = Uint8Array.from({length:50003}, (_, i) => i % 256);
const row = {id:"a".repeat(32), author:user, channel, case:"案件 A", name:"原稿.bin",
    digest:createHash("sha256").update(bytes).digest("hex"), size:bytes.length,
    created:1700000000000, version:1};
const binary = data => new Response(data, {headers:{"Content-Type":"application/octet-stream"}});
const created = changes => Response.json({...row, ...changes}, {status:201});
function fixture(responses = [], overrides = {}) {
    const calls = [];
    let live = true;
    const context = {
        location:{origin}, URL, TextEncoder, TextDecoder, Uint8Array, crypto:webcrypto,
        AbortController, setTimeout, clearTimeout, btoa,
        ghostPreferencesClient: address => ({
            getOptions: opts => ({...opts, headers:{...opts.headers, "X-CSRF-Token":"sdk"},
                credentials:"include", cache:"default", redirect:"follow", address})
        }),
        fetch: async (url, opts) => {
            calls.push({url, opts});
            const reply = responses.shift();
            return typeof reply === "function" ? reply(opts) : reply;
        },
        ...overrides
    };
    const make = vm.runInNewContext(source + "\nghostDriveClient", context, {timeout:1000});
    const client = make(site, user, channel, () => live);
    return {client, calls, make, leave:() => { live = false; }};
}
const put = client => client.put(row.case, row.name, 0, bytes);
const rejects = (promise, message) => assert.rejects(promise, {message});

test("list keeps newest first, including timestamp ties, and original keys", async () => {
    const rows = [{...row, version:2, id:"b".repeat(32)}, row];
    const {client} = fixture([Response.json(rows), Response.json([])]);
    assert.deepEqual(structuredClone(await client.list()), rows);
    assert.equal((await client.list()).length, 0);
});
test("POST snapshots bytes, sends SDK headers, verifies saved ID with a second GET", async () => {
    const {client, calls} = fixture([created(), binary(bytes), binary(bytes)]);
    const input = bytes.slice();
    const result = client.put(row.case, row.name, 0, input);
    input.fill(0);
    assert.deepEqual(structuredClone(await result), row);
    assert.deepEqual(await client.read(row), bytes);
    assert.deepEqual(calls.map(c => [c.opts.method, c.url]),
        [["POST", base], ["GET", base + "/" + row.id], ["GET", base + "/" + row.id]]);
    for (const {opts} of calls) {
        assert.equal(opts.address, site);
        assert.equal(opts.headers["X-CSRF-Token"], "sdk");
        assert.equal(opts.headers["X-Ghost-Drive"], "1");
        assert.equal(opts.credentials, "same-origin");
        assert.equal(opts.mode, "same-origin");
        assert.equal(opts.cache, "no-store");
        assert.equal(opts.redirect, "error");
    }
    assert.equal(calls[0].opts.headers["Content-Type"], "application/json");
    assert.deepEqual(JSON.parse(calls[0].opts.body), {case:row.case, name:row.name,
        expected:0, content:Buffer.from(bytes).toString("base64")});
});
test("rejects invalid destinations, labels, IDs and payloads before fetch", async () => {
    const {client, calls, make} = fixture();
    for (const address of ["/mm", site + "/", site + "/../mm", site + "?x",
        "https://user@office.invalid", site + "/%2e%2e"]) {
        assert.throws(() => make(address, user, channel, () => true), /invalid/);
    }
    assert.throws(() => make(site, user, "../", () => true), /invalid/);
    for (const name of ["", "a.", " x", "a/b", "a＼b", "x\u200b", "x\ufe0f", "あ".repeat(86)]) {
        await rejects(client.put("a", name, 0, bytes), "invalid");
    }
    for (const data of [[], new Uint8Array(), new Uint8Array((8 << 20) + 1)]) {
        await rejects(client.put("a", "x", 0, data), "invalid");
    }
    await rejects(client.put("a", "x", -1, bytes), "invalid");
    await rejects(client.read({...row, channel:user}), "invalid");
    assert.equal(calls.length, 0);
});

test("unsupported origins tell the caller to check the connection settings",()=>{
    const {make}=fixture();
    for (const address of ["http://office.invalid/group/mm", "https://other.invalid/group/mm"])
        assert.throws(() => make(address,user,channel,()=>true), /origin/);
});
test("rejects malformed JSON, wrong MIME, oversized body and invalid history", async () => {
    const bad = [null, {}, [row, row], ...[{version:2}, {author:"x"}, {size:0}, {extra:1},
        {created:-1}, {channel:user}, {digest:"x"}, {id:"../"}].map(p => [{...row, ...p}])];
    const responses = [...bad.map(v => Response.json(v)), new Response("[]"),
        new Response("[", {headers:{"Content-Type":"application/json"}}),
        Response.json("a".repeat(500 << 10))];
    const {client} = fixture(responses.slice());
    for (const unused of responses) await rejects(client.list(), "invalid");
});
test("read and put reject truncated, oversized or same-size corrupted bytes", async () => {
    for (const data of [bytes.slice(1), new Uint8Array(bytes.length + 1), bytes.slice().reverse()]) {
        const {client} = fixture([binary(data), created(), binary(data)]);
        await rejects(client.read(row), "invalid");
        await rejects(put(client), "invalid");
    }
});
test("unexpected POST metadata never triggers readback", async () => {
    for (const patch of [{author:channel}, {channel:user}, {case:"b"}, {name:"x"},
        {version:2}, {size:2}, {digest:"0".repeat(64)}]) {
        const {client, calls} = fixture([created(patch)]);
        await rejects(put(client), "invalid");
        assert.equal(calls.length, 1);
    }
});
test("conflict, quota, access, network and input errors never retry", async () => {
    for (const [status, code] of [[409,"conflict"], [507,"full"], [401,"denied"], [403,"denied"],
        [400,"invalid"], [500,"unavailable"], [404,"unavailable"]]) {
        const {client, calls} = fixture([new Response(null, {status})]);
        await rejects(put(client), code);
        assert.equal(calls.length, 1);
    }
    await rejects(fixture([() => { throw Error("private details"); }]).client.list(), "unavailable");
});
test("screen or user change blocks operations before, during and after upload", async () => {
    const inactive = fixture();
    inactive.leave();
    await rejects(inactive.client.list(), "changed");
    await rejects(inactive.client.read(row), "changed");
    await rejects(put(inactive.client), "changed");
    assert.equal(inactive.calls.length, 0);
    const mid = fixture([() => { mid.leave(); return created(); }]);
    await rejects(put(mid.client), "changed");
    assert.equal(mid.calls.length, 1);
    const end = fixture([created(), () => { end.leave(); return binary(bytes); }]);
    await rejects(put(end.client), "changed");
    assert.equal(end.calls.length, 2);
});
test("timeout cancels fetch and hides transport details", async () => {
    const {client} = fixture([({signal}) => new Promise((resolve, reject) =>
        signal.addEventListener("abort", () => reject(Error("timeout"))))],
        {setTimeout:fn => setTimeout(fn, 5)});
    await rejects(client.list(), "unavailable");
});
