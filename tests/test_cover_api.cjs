const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const local = path.join(__dirname,"cover-api.js");
const file = fs.existsSync(local) ? local : path.join(__dirname,"../src/ghostco/browser/cover-api.js");
const source = fs.existsSync(file) ? fs.readFileSync(file,"utf8") : "";
const origin = "https://office.invalid", site = origin + "/group/mm";
const id = "c".repeat(26);
const cover = {channel_id:id,can_manage:true,revision:1,preset:"dev",image:""};
const change = {expected:0,preset:"dev",image:""};
const live = () => true;
function fixture(replies=[], extra={}) {
    const calls = [];
    const api = vm.runInNewContext(source+"\nghostChannelCover", {
        atob, btoa, URL, TextDecoder, Uint8Array, AbortController, setTimeout, clearTimeout, location:{origin},
        ghostPreferencesClient: base => ({getOptions: opts => ({...opts,base,
            headers:{...opts.headers,"X-CSRF-Token":"sdk"}})}),
        fetch: async (url,opts) => {
            calls.push({url,...opts});
            const reply = replies.shift();
            return typeof reply === "function" ? reply(opts) : reply;
        }, ...extra
    });
    return {api,calls,run: update => api(site,id,live,update)};
}
test("GET preserves site prefix and SDK headers", async () => {
    const f = fixture([Response.json(cover)]);
    assert.deepEqual(structuredClone(await f.run()),cover);
    const [req] = f.calls;
    assert.equal(req.url,site+"/plugins/ai.sunwood.ghost-company/covers/"+id);
    assert.equal(req.base,site);
    assert.equal(req.headers["X-Ghost-Cover"],"1");
    assert.equal(req.headers["X-CSRF-Token"],"sdk");
    assert.deepEqual([req.method,req.body,req.mode,req.credentials,req.cache,req.redirect],
        ["GET",undefined,"same-origin","same-origin","no-store","error"]);
});
test("POST verifies revision and preset by GET",async()=>{
    for (const preset of ["default","welcome","news","lounge","sales","dev","qa","ops","project"]) {
        const saved = {...cover,preset};
        const f = fixture([Response.json(saved),Response.json(saved)]);
        assert.deepEqual(structuredClone(await f.run({...change,preset})),saved);
        assert.deepEqual(f.calls.map(r=>r.method),["POST","GET"]);
        assert.deepEqual(JSON.parse(f.calls[0].body),{...change,preset});
        assert.equal(f.calls[0].headers["Content-Type"],"application/json");
        assert.equal(f.calls[0].headers["X-CSRF-Token"],"sdk");
        assert.equal(f.calls[0].headers["X-Ghost-Cover"],"1");
    }
});
test("unchanged or racing revision, wrong preset and revoked access fail at either step",async()=>{
    for (const bad of [{revision:0},{revision:2},{preset:"qa"},{can_manage:false}]) {
        for (const first of [true,false]) {
            const replies = first ? [] : [Response.json(cover)];
            replies.push(Response.json({...cover,...bad}));
            const f = fixture(replies);
            await assert.rejects(f.run(change),{message:bad.can_manage===false?"denied":"conflict"});
            assert.equal(f.calls.length,first?1:2);
        }
    }
});
test("invalid inputs never send",async()=>{
    const f = fixture();
    for (const update of [null,{},[],{...change,x:1},{...change,expected:-1},
        {...change,expected:1.5},{...change,expected:Number.MAX_SAFE_INTEGER},{...change,image:"x"},{...change,preset:"bad"}])
        await assert.rejects(f.run(update));
    for (const base of [site+"/",site+"/..",site+"?x",site+"#x",site+"/%2f","https://other.invalid"])
        await assert.rejects(f.api(base,id,live));
    await assert.rejects(f.api(site,"bad",live));
    for (const check of [()=>1,()=>false,()=>{throw Error(id)}])
        await assert.rejects(f.api(site,id,check),{message:"changed"});
    assert.equal(f.calls.length,0);
});
test("HTTP restricted to loopback",async()=>{
    for (const host of ["localhost","127.0.0.1","[::1]","office.invalid"]) {
        const base = "http://"+host+":8065";
        const f = fixture([Response.json(cover)],{location:{origin:base}});
        if (host==="office.invalid") {
            await assert.rejects(f.api(base,id,live));
            assert.equal(f.calls.length,0);
        } else await f.api(base,id,live);
    }
});
test("stale response cannot trigger GET",async()=>{
    let active = true;
    const f = fixture([()=>{ active=false; return Response.json(cover); }]);
    await assert.rejects(f.api(site,id,()=>active,change),{message:"changed"});
    assert.equal(f.calls.length,1);
});
test("status and transport failures hide details",async()=>{
    for (const [status,message] of [[401,"denied"],[403,"denied"],[409,"conflict"],[201,"unavailable"],[500,"unavailable"]])
        await assert.rejects(fixture([new Response(id,{status})]).run(change),{message});
    await assert.rejects(fixture([()=>{throw Error(id)}]).run(),{message:"unavailable"});
});
test("read-only covers are valid, malformed responses are rejected",async()=>{
    const view = {...cover,can_manage:false,revision:0,preset:"default"};
    assert.deepEqual(structuredClone(await fixture([Response.json(view)]).run()),view);
    for (const bad of [null,[],{...cover,channel_id:"x".repeat(26)},{...cover,can_manage:1},{...cover,extra:true},
        {...cover,revision:-1},{...cover,revision:2**53},{...cover,revision:"1"},{...cover,preset:"unknown"},
        {...cover,image:null},{...cover,image:"x"},{...cover,image:undefined}])
        await assert.rejects(fixture([Response.json(bad)]).run(),{message:"invalid"});
});
test("checks MIME, length, decoded size, UTF-8 and JSON",async()=>{
    const json = {"Content-Type":"application/json"};
    for (const reply of [new Response(JSON.stringify(cover)),new Response("{",{headers:json}),
        new Response(Uint8Array.of(255),{headers:json}),Response.json(cover,{headers:{"Content-Length":"2"}}),
        new Response(JSON.stringify(cover)+" ".repeat(2<<20),{headers:{...json,"Content-Encoding":"gzip"}})])
        await assert.rejects(fixture([reply]).run(),{message:"invalid"});
});
test("timeout aborts request", {timeout:1000},async()=>{
    const f = fixture([opts=>new Promise((resolve,reject)=>opts.signal.addEventListener("abort",()=>reject(Error(id))))],
        {setTimeout:fn=>setTimeout(fn,1)});
    await assert.rejects(f.run(),{message:"unavailable"});
});
function header(width=300,height=100,size=33) {
    const bytes = Buffer.alloc(size);
    bytes.write("89504e470d0a1a0a0000000d49484452",0,"hex");
    bytes.writeUInt32BE(width,16);
    bytes.writeUInt32BE(height,20);
    bytes.write("0806000000",24,"hex");
    return bytes;
}
test("custom image may be re-encoded by server",async()=>{
    const image = header(1500,500,460800).toString("base64");
    const saved = {...cover,preset:"custom",image:header(1500,500).toString("base64")};
    const f = fixture([Response.json(saved),Response.json(saved)]);
    assert.deepEqual(structuredClone(await f.run({...change,preset:"custom",image})),saved);
    assert.equal(JSON.parse(f.calls[0].body).image,image);
});
test("the same revision must return the exact PNG stored by the server",async()=>{
    const image = header(1500,500).toString("base64");
    const saved = {...cover,preset:"custom",image};
    const different = {...saved,image:header(1200,400).toString("base64")};
    const f = fixture([Response.json(saved),Response.json(different)]);
    await assert.rejects(f.run({...change,preset:"custom",image}),{message:"conflict"});
    assert.equal(f.calls.length,2);
});
test("custom image checks apply to both requests and responses",async()=>{
    const png = header().toString("base64");
    for (const image of ["",null,"https://office.invalid/image","data:image/png;base64,"+png,btoa("<svg/>"),
        "A"+png.slice(1),png+" ",png+"!!!!",...[header(297,99),header(1503,501),header(300,101),
            header(300,100,460801),header().fill(0,12,16),header().fill(0,8,12),header().subarray(0,24)]
            .map(bytes=>bytes.toString("base64"))]) {
        const f = fixture([Response.json({...cover,preset:"custom",image})]);
        await assert.rejects(f.run({...change,preset:"custom",image}),{message:"invalid"});
        assert.equal(f.calls.length,0);
        await assert.rejects(f.run(),{message:"invalid"});
    }
});
test("user change during SDK setup prevents POST",async()=>{
    let user = id;
    const f = fixture([],{ghostPreferencesClient:()=>({getOptions:opts=>{ user="other"; return opts; }})});
    await assert.rejects(f.api(site,id,()=>user===id,change),{message:"changed"});
    assert.equal(f.calls.length,0);
});
