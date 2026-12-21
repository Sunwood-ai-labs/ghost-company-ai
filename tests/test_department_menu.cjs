const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const src = ["calendar.js", "department-menu.js"].map(x =>
    fs.readFileSync(path.join(__dirname,"../src/ghostco/browser",x),"utf8")).join("\n");
const a="a".repeat(26), b="b".repeat(26), team="t".repeat(26), user="u".repeat(26);

function session({manager=true, en=false, draft=false}={}) {
    let active = true;
    const trace = {visits:[],writes:[],notes:[],reads:0};
    const rooms = [
        {id:a,name:"sales",display_name:"営業部",registered:false},
        {id:b,name:"ops",display_name:"運用部",registered:true}
    ];
    const state = {users:{currentUserId:user},teams:{currentTeamId:team,teams:{
        [team]:{id:team,name:"komorebi",display_name:"こもれび工房"}
    }},channels:{currentChannelId:a}};
    const put=(parent,tag,label,cls)=>{
        const el={tag,textContent:label||"",className:cls,dataset:{},children:[],
            setAttribute(k,v){this[k]=v;},removeAttribute(k){delete this[k];},
            replaceChildren(){this.children=[];},focus(){this.focused=true;}};
        parent?.children.push(el);
        return el;
    };
    const context={URL,tr:(ja,eng)=>en?eng:ja,
        location:{origin:"https://site.test",pathname:"/work/komorebi/channels/sales",
            assign:url=>trace.visits.push(url)},
        async ghostDepartments(site,tid,current,change){
            trace.reads++;
            assert.equal(site,"https://site.test/work");
            assert.equal(tid,team);
            assert.ok(current());
            if (change) {
                assert.ok(manager);
                const row=rooms.find(r=>r.id===change.channel_id);
                row.registered=change.registered;
                trace.writes.push({...change});
            }
            trace.beforeReturn?.();
            return {team_id:team,can_manage:manager,channels:rooms.filter(r=>manager||r.registered).map(r=>({...r}))};
        }};
    const fn=vm.runInNewContext(src+"\nopenDepartments",context,{timeout:1000});
    const content=put(null,"div");
    const make=(root,label,click,cls)=>Object.assign(put(root,"button",label,cls),{click});
    const all=e=>[e,...e.children.flatMap(all)];
    const row=id=>all(content).find(n=>n.dataset.department===id);
    const btn=(id,op)=>row(id)&&all(row(id)).find(n=>n.dataset.op===op);
    const open=()=>fn({content,make,put,entities:()=>state,current:()=>active,
        fail:text=>trace.notes.push(text),hasDraft:()=>draft});
    return {trace,rooms,state,row,btn,open,invalidate(){active=false;},text:()=>all(content).map(n=>n.textContent).join(" ")};
}

test("registration changes the shared directory, removal needs confirmation and keeps the channel",async()=>{
    const s=session();
    await s.open();
    assert.match(s.text(),/こもれび工房/);
    assert.equal(s.row(a).dataset.current,"true");
    await s.btn(a,"register").click();
    assert.equal(s.row(a).dataset.registered,"true");
    assert.ok(!s.btn(a,"switch"));
    await s.btn(b,"remove").click();
    assert.equal(s.trace.writes.length,1);
    await s.btn(b,"cancel").click();
    await s.btn(b,"remove").click();
    await s.btn(b,"confirm").click();
    assert.deepEqual(s.trace.writes,[{channel_id:a,registered:true},{channel_id:b,registered:false}]);
    assert.ok(s.btn(b,"register"));
    assert.ok(s.btn(a,"remove"));
    assert.deepEqual(s.trace.visits,[]);
});

test("a colleague sees only registered departments, confirms a draft and stays inside the team",async()=>{
    const s=session({manager:false,en:true,draft:true});
    await s.open();
    assert.equal(s.row(a),undefined);
    assert.equal(s.btn(b,"remove"),undefined);
    await s.btn(b,"switch").click();
    assert.match(s.text(),/draft/i);
    assert.equal(s.trace.reads,1);
    await s.btn(b,"confirm").click();
    assert.deepEqual(s.trace.visits,["https://site.test/work/komorebi/channels/ops"]);
    assert.equal(s.trace.reads,2);
    assert.deepEqual(s.trace.writes,[]);
});

test("no stale destination when a department is removed, renamed or no longer visible",async()=>{
    for (const mutate of [s=>s.rooms.splice(1),s=>s.rooms[1].registered=false,s=>s.rooms[1].name="changed"]) {
        const s=session();
        await s.open();
        mutate(s);
        await s.btn(b,"switch").click();
        assert.deepEqual(s.trace.visits,[]);
        assert.equal(s.trace.reads,2);
    }
});

test("closing the menu, switching accounts or changing rooms cancels pending navigation",async()=>{
    for(const change of [s=>s.invalidate(),s=>s.state.users.currentUserId=b,
        s=>s.state.teams.currentTeamId=b,s=>s.state.channels.currentChannelId=b]) {
        const s=session();
        await s.open();
        s.trace.beforeReturn=()=>change(s);
        await s.btn(b,"switch").click();
        assert.deepEqual(s.trace.visits,[]);
        assert.deepEqual(s.trace.writes,[]);
    }
});

test("a duplicate click and a detached button cannot submit another write",async()=>{
    const s=session();
    await s.open();
    const stale=s.btn(a,"register");
    await Promise.all([stale.click(),stale.click()]);
    await stale.click();
    assert.equal(s.trace.writes.length,1);
});
