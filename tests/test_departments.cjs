const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const local = path.join(__dirname,"departments.js");
const file = fs.existsSync(local) ? local : path.join(__dirname,"../src/ghostco/browser/departments.js");
const source = fs.existsSync(file) ? fs.readFileSync(file,"utf8") : "";
const origin = "https://office.invalid", site = origin + "/group/mm";
const team = "t".repeat(26), id = "c".repeat(26);
const row = {id,name:"dev-team",display_name:"開発",registered:true};
const list = {team_id:team,can_manage:true,channels:[row]};
const change = {channel_id:id,registered:true};
const live = () => true;
function fixture(replies=[], extra={}) {
    const calls = [];
    const api = vm.runInNewContext(source+"\nghostDepartments", {
        URL, TextDecoder, Uint8Array, AbortController, setTimeout, clearTimeout, location:{origin},
        ghostPreferencesClient: base => ({getOptions: opts => ({...opts,base,
            headers:{...opts.headers,"X-CSRF-Token":"sdk"}})}),
        fetch: async (url,opts) => {
            calls.push({url,...opts});
            const reply = replies.shift();
            return typeof reply === "function" ? reply(opts) : reply;
        }, ...extra
    });
    return {api,calls,run: update => api(site,team,live,update)};
}
test("GET preserves site prefix and SDK headers", async () => {
    const f = fixture([Response.json(list)]);
    assert.deepEqual(structuredClone(await f.run()),list);
    const [req] = f.calls;
    assert.equal(req.url,site+"/plugins/ai.sunwood.ghost-company/departments/"+team);
    assert.equal(req.base,site);
    assert.equal(req.headers["X-Ghost-Departments"],"1");
    assert.equal(req.headers["X-CSRF-Token"],"sdk");
    assert.deepEqual([req.method,req.body,req.mode,req.credentials,req.cache,req.redirect],
        ["GET",undefined,"same-origin","same-origin","no-store","error"]);
});
for (const registered of [true,false]) test("POST and read back "+registered, async () => {
    const saved = {...list,channels:[{...row,registered}]};
    const fresh = {...list,channels:[{...row,registered,display_name:"New"}]};
    const f = fixture([Response.json(saved),Response.json(fresh)]);
    const update = {...change,registered};
    assert.deepEqual(structuredClone(await f.run(update)),fresh);
    assert.deepEqual(f.calls.map(r=>r.method),["POST","GET"]);
    assert.deepEqual(JSON.parse(f.calls[0].body),update);
    assert.equal(f.calls[0].headers["Content-Type"],"application/json");
});
test("rejects inconsistent readback",async()=>{
    const f = fixture([Response.json(list),Response.json({...list,channels:[{...row,registered:false}]})]);
    await assert.rejects(f.run(change),{message:"conflict"});
});
test("invalid inputs never send",async()=>{
    const f = fixture();
    for (const update of [null,{},[],{...change,x:1},{...change,registered:1},{...change,channel_id:"bad"}])
        await assert.rejects(f.run(update));
    for (const base of [site+"/",site+"/..",site+"?x",site+"#x",site+"/%2f","https://other.invalid"])
        await assert.rejects(f.api(base,team,live));
    await assert.rejects(f.api(site,"bad",live));
    for (const check of [()=>1,()=>false,()=>{throw Error(team)}])
        await assert.rejects(f.api(site,team,check),{message:"changed"});
    assert.equal(f.calls.length,0);
});
test("HTTP restricted to loopback",async()=>{
    for (const host of ["localhost","127.0.0.1","[::1]","office.invalid"]) {
        const base = "http://"+host+":8065";
        const f = fixture([Response.json(list)],{location:{origin:base}});
        if (host==="office.invalid") {
            await assert.rejects(f.api(base,team,live));
            assert.equal(f.calls.length,0);
        } else await f.api(base,team,live);
    }
});
test("stale response cannot trigger GET",async()=>{
    let active = true;
    const f = fixture([()=>{ active=false; return Response.json(list); }]);
    await assert.rejects(f.api(site,team,()=>active,change),{message:"changed"});
    assert.equal(f.calls.length,1);
});
test("status and transport failures hide details",async()=>{
    for (const [status,message] of [[401,"denied"],[403,"denied"],[409,"conflict"],[201,"unavailable"],[500,"unavailable"]])
        await assert.rejects(fixture([new Response(team,{status})]).run(change),{message});
    await assert.rejects(fixture([()=>{throw Error(id)}]).run(),{message:"unavailable"});
});
test("rejects malformed lists and duplicate IDs or slugs",async()=>{
    for (const bad of [null,{...list,team_id:id},{...list,can_manage:1},{...list,extra:true},
        {...list,can_manage:false,channels:[{...row,registered:false}]},
        ...[[row,{...row,name:"other"}],[row,{...row,id:team}],[{...row,id:"bad"}],
            [{...row,name:"../bad"}],[{...row,display_name:null}],[{...row,registered:1}]]
            .map(channels=>({...list,channels}))])
        await assert.rejects(fixture([Response.json(bad)]).run(),{message:"invalid"});
});
test("checks MIME, length, decoded size, UTF-8 and JSON",async()=>{
    const json = {"Content-Type":"application/json"};
    for (const reply of [new Response(JSON.stringify(list)),new Response("{",{headers:json}),
        new Response(Uint8Array.of(255),{headers:json}),Response.json(list,{headers:{"Content-Length":"2"}}),
        new Response(JSON.stringify(list)+" ".repeat(2<<20),{headers:{...json,"Content-Encoding":"gzip"}})])
        await assert.rejects(fixture([reply]).run(),{message:"invalid"});
});
test("timeout aborts request", {timeout:1000},async()=>{
    const f = fixture([opts=>new Promise((resolve,reject)=>opts.signal.addEventListener("abort",()=>reject(Error(id))))],
        {setTimeout:fn=>setTimeout(fn,1)});
    await assert.rejects(f.run(),{message:"unavailable"});
});
