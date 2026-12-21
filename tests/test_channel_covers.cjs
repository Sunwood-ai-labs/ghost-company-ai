const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const pluginId = "ai.sunwood.ghost-company";
const source = fs.readFileSync(path.join(__dirname,"../src/ghostco/browser/covers.js"),"utf8");
const A = "a".repeat(26), B = "b".repeat(26), user = "u".repeat(26), team = "t".repeat(26);

function openSession() {
    let onStore, onFocus, onChanged, closed = false;
    const pending = [];
    const channels = {currentChannelId:A, channels:{},myMembers:{}};
    for (const id of [A,B]) {
        channels.channels[id] = {id,team_id:team,type:id===A?"O":"P"};
        channels.myMembers[id] = {user_id:user};
    }
    const e = {channels,users:{currentUserId:user}, teams:{currentTeamId:team}};
    const css = new Map();
    const root = {dataset:{},style:{
        setProperty:(k,v)=>css.set(k,v),removeProperty:k=>css.delete(k)
    }};
    const store = {getState:()=>({entities:e}),subscribe(fn){onStore=fn;return ()=>{closed=true;};}};
    const win = {
        addEventListener(k,f){if(k==="focus")onFocus=f;},
        removeEventListener(k,f){if(k==="focus"&&f===onFocus)onFocus=null;}
    };
    const registry = {registerWebSocketEventHandler(k,f){
        assert.equal(k,"custom_"+pluginId+"_cover_changed");onChanged=f;
    }};
    const runtime = {document:{documentElement:root}, window:win, isId:v=>/^[a-z0-9]{26}$/.test(v),
        pluginId, roomBase:()=>"https://office.test",
        ghostChannelCover:(site,id,valid,change)=>new Promise((resolve,reject)=>{
            pending.push({site,id,valid,change,finish(preset,revision=1){
                resolve({channel_id:id,can_manage:true,preset,revision,image:""});
            },reject});
        })};
    const c = vm.runInNewContext(source+"\nchannelCovers",runtime)(registry,store,
        {covers:{sales:"SALES",dev:"DEV"},channel:"DEFAULT"});
    return {e,root,c,css,pending,change(id){channels.currentChannelId=id;onStore();},
        changed(id){onChanged({data:{channel_id:id}});},focus(){onFocus?.();},
        stopped:()=>closed&&!onFocus};
}
const flush = () => new Promise(resolve=>setImmediate(resolve));

test("an old reply cannot paint the next channel, even after a switch back",async()=>{
    const s=openSession();
    s.change(A);s.change(A);
    assert.equal(s.pending.length,1);
    s.change(B);s.change(A);
    assert.equal(s.pending.length,3);
    assert.equal(s.pending[0].valid(),false);
    s.pending[2].finish("sales",3);
    s.pending[0].finish("dev",4);
    s.pending[1].finish("dev");
    await flush();
    assert.equal(s.root.dataset.gcCover,"sales");
    assert.match(s.css.get("--gc-room-cover"),/SALES/);
    s.change(B);
    assert.equal(s.css.size,0);
    assert.equal(s.root.dataset.gcCover,undefined);
});
test("membership, team, user and room restrictions clear the old illustration immediately",async()=>{
    for (const update of [
        e=>{delete e.channels.myMembers[A];},e=>{e.users.currentUserId=B;},
        e=>{e.teams.currentTeamId=B;},e=>{e.channels.channels[A].delete_at=1;},
        e=>{e.channels.channels[A].shared=true;},
        ...["G","D"].map(type=>e=>{e.channels.channels[A].type=type;})
    ]) {
        const s=openSession();
        s.pending[0].finish("dev");
        await flush();
        update(s.e);s.change(A);
        assert.equal(s.css.size,0);
        assert.equal(s.c.available(s.e.channels.channels[A]),false);
        assert.equal(s.pending.length,1);
    }
});
test("a channel change event or focus refreshes just this room; older revisions never replace new",async()=>{
    const s=openSession();
    s.pending[0].finish("dev",1);
    await flush();
    s.changed(B);
    assert.equal(s.pending.length,1);
    s.focus();s.changed(A);
    s.pending.at(-1).finish("sales",4);
    await flush();
    s.pending[1].finish("dev",3);
    await flush();
    assert.equal(s.root.dataset.gcCover,"sales");
    s.c.close();
    s.changed(A);
    assert.equal(s.css.size,0);
    assert.ok(s.stopped());
    assert.equal(s.pending.length,3);
});
test("saving is tied to the original room and does not erase a newer selection",async()=>{
    const s=openSession(), a=s.e.channels.channels[A];
    s.pending[0].finish("default",0);
    await flush();
    const task=s.c.fetch(a,{expected:0,preset:"sales",image:""});
    assert.equal(s.pending[1].id,A);
    s.change(B);
    s.pending[2].finish("dev");
    s.pending[1].finish("sales");
    await assert.rejects(task,/changed/);
    await assert.rejects(s.c.fetch(a),/changed/);
    assert.equal(s.pending.length,3);
    assert.equal(s.root.dataset.gcCover,"dev");
});
test("revoked access clears art; a temporary outage never crosses rooms",async()=>{
    const s=openSession();
    s.pending[0].finish("sales");
    await flush();
    s.focus();s.pending.at(-1).reject(new Error("denied"));
    await flush();
    assert.equal(s.css.size,0);
    s.change(B);
    s.pending.at(-1).reject(new Error("unavailable"));
    await flush();
    assert.equal(s.root.dataset.gcCover,undefined);
});
