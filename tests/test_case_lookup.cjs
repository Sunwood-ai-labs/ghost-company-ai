const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const source = fs.readFileSync(path.join(__dirname,"../src/ghostco/browser/plugin.js"),"utf8");
const id = c => c.repeat(26);
const channel = id("p"), uid = id("u"), bot = id("b"), dm = id("d");
function exercise() {
    const e = {
        users:{currentUserId:uid, profiles:{[bot]:{is_bot:true}}},
        teams:{currentTeamId:"t",teams:{t:{name:"labteam"}}},
        channels:{currentChannelId:channel,channels:{[channel]:{id:channel,type:"P"},[dm]:{id:dm,type:"D",name:[bot,uid].sort().join("__")}}},
        posts:{posts:{}}
    };
    const rows = {order:[],posts:{}};
    const add = (key, parent, time) => {
        const row = {id:id(key),root_id:parent?id(parent):"",user_id:parent?bot:uid,
            channel_id:channel,props:parent?{ghostco_owner:uid}:{},message:"G-1234-000"+time,create_at:time};
        rows.posts[row.id]=row;
        rows.order.unshift(row.id);
        return row;
    };
    add("a","",1); add("e","a",2); add("c","",3);
    const latest=add("f","c",4);
    const r={id:id("h"),root_id:id("m"),user_id:bot,channel_id:dm,props:{ghostco_room:channel,ghostco_root:id("c")}};
    const destination=[], urls=[];
    const window={fetch:async(url,opts)=>{
        assert.equal(opts.credentials,"same-origin");
        assert.equal(opts.redirect,"error");
        urls.push(url);
        const body=url.includes(dm)?{order:[r.id],posts:{[r.id]:r}}:rows;
        return {ok:true,json:async()=>body};
    }};
    const location={origin:"https://company.test",pathname:"/mm/labteam/channels/one",assign:p=>destination.push(p)};
    const code=source.slice(source.indexOf("const isId"),source.indexOf("function registerPrivate"));
    const api=vm.runInNewContext(code+"\n({recentOwner,openPrivate})",{location,window,AbortSignal},{timeout:750});
    const store={getState:()=>({entities:e})};
    return {api,store,e,latest,rows,destination,urls,r};
}
test("collapsed replies are read on demand without persisting private identifiers",async()=>{
    const {api,store,e,latest,destination,urls}=exercise();
    const item=await api.recentOwner(e,channel);
    assert.equal(item.post.id,latest.id);
    assert.equal(item.ticket,"G-1234-0004");
    assert.deepEqual(e.posts.posts,{});
    assert.equal(urls.length,1);
    assert.match(urls[0],/collapsedThreads=false/);
    assert.equal(await api.openPrivate(store,latest.id,channel),true);
    assert.deepEqual(destination,["https://company.test/mm/labteam/pl/"+id("h")]);
});
test("a changed author, a stale room or an untrusted bot cannot open a case",async()=>{
    for(const change of [(x)=>x.latest.edit_at=1,x=>x.e.users.currentUserId=id("o"),x=>x.e.channels.currentChannelId=id("z"),
        x=>x.rows.posts[id("c")].user_id=id("o"),x=>x.e.users.profiles[bot].is_bot=false,x=>x.latest.props.from_webhook=true,
        x=>x.latest.delete_at=5,x=>x.latest.channel_id=dm,x=>x.e.channels.channels[channel].type="O",x=>x.r.props.ghostco_root=id("a")]){
        const x=exercise();
        change(x);
        assert.equal(await x.api.openPrivate(x.store,x.latest.id,channel),false);
        assert.deepEqual(x.destination,[]);
    }
});
