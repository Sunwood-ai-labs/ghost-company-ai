const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");
const source = fs.readFileSync([path.join(__dirname,"../src/ghostco/browser/drive.js"),
    path.join(__dirname,"drive.js")].find(p=>fs.existsSync(p)), "utf8");
const owner = "a".repeat(26), room = "b".repeat(26);
const tick = () => new Promise(resolve=>setImmediate(resolve));

class Element {
    files = [];
    children = [];
    dataset = {};
    events = {};
    get isConnected() { return this.root || !!this.parent?.isConnected; }
    replaceChildren() { for (const e of this.children) e.parent=null; this.children=[]; }
    remove() { if (this.parent) this.parent.children=this.parent.children.filter(x=>x!==this); this.parent=null; }
    addEventListener(name,fn) { this.events[name]=fn; }
    setAttribute() {}
    removeAttribute() {}
    focus() {}
    find(key) {
        if (this.dataset.drive===key) return this;
        for (const child of this.children) {
            const found=child.find(key);
            if (found) return found;
        }
    }
}
async function view({type="P",lang="ja",bytes=Buffer.from("private body"),row={},read,listError,canDraft=true,inThread=false}={}) {
    const root=new Element(), calls=[];
    root.root=true;
    const c={id:room,type}, work={open:true};
    const state={users:{currentUserId:owner,profiles:{}},channels:{currentChannelId:room,channels:{[room]:c}}};
    const rows=[2,1].map(version=>({id:String(version).repeat(32),author:owner,created:1,
        channel:room,case:"企画",name:"議事録.md",version,size:bytes.length,...row}));
    const put=(parent,tag,textContent,cls)=>{
        const e=Object.assign(new Element(),{parent,tag,textContent,cls});
        parent.children.push(e);
        return e;
    };
    const make=(parent,label,click,cls)=>Object.assign(put(parent,"button",label,cls),{click});
    const open=vm.runInNewContext(source+"\nopenDrive",{
        TextDecoder,TextEncoder,queueMicrotask,location:{},ghostSiteBase:()=>"",
        ghostDriveClient:()=>({list:async()=>{if(listError) throw Error(listError); return rows;},read:read|| (async()=>bytes)}),
        tr:(ja,en)=>lang==="en"?en:ja,isId:s=>/^[a-z0-9]{26}$/.test(s)
    });
    const options={content:root,put,make,work,entities:()=>state,current:()=>true,c,lang,
        fail:()=>{},canDraft,inThread,insert:(...args)=>calls.push(args)};
    open(options);
    await tick();
    const get=key=>root.find(key);
    get("document")?.click();
    await tick();
    assert.deepEqual(calls,[]);
    return {get,root,state,work,c,calls};
}
const textOf = root => root?.children?.map(child => child.textContent || textOf(child)).join("") || "";

test("only a click prepares a reference to the selected revision",async()=>{
    for (const [type,lang,label,verb] of [["P","ja","この版を相談","相談"],["G","en","Discuss this version","discuss"]]) {
        const {get,calls}=await view({type,lang});
        const first=get("discuss");
        assert.equal(first.textContent,label);
        assert.ok(first.parent.children.some(e=>e.tag==="p" && /社員のAIモデル|employees’ AI models/.test(e.textContent)));
        first.click();
        const selector=get("version");
        selector.value="1";
        first.click();
        const loading=selector.events.change();
        assert.equal(get("discuss"),undefined);
        await loading;
        first.click();
        get("discuss").click();
        assert.deepEqual(calls,[["all",verb+" 〔企画／議事録.md／v2〕 "],["all",verb+" 〔企画／議事録.md／v1〕 "]]);
    }
});

test("personal files keep preview and download, public rooms and protected composers cannot draft",async()=>{
    const dm=await view({type:"D"});
    assert.equal(dm.get("preview").textContent,"private body");
    assert.equal(dm.get("download").disabled,false);
    assert.equal(dm.get("discuss"),undefined);
    for (const opt of [{type:"O"},{canDraft:false},{inThread:true},{row:{channel:owner}},
        {read:async()=>{throw Error("denied");}}]) assert.equal((await view(opt)).get("discuss"),undefined);
});

test("stale actions cannot insert",async()=>{
    for (const change of [
        v=>v.state.users.currentUserId=room, v=>v.state.channels.currentChannelId=owner,
        v=>v.state.channels.channels[room]={id:room,type:"O"}, v=>v.c.delete_at=1,
        v=>v.work.open=false, v=>v.root.replaceChildren(), v=>v.get("back").click()
    ]) {
        const v=await view(), old=v.get("discuss");
        change(v);
        old.click();
        assert.deepEqual(v.calls,[]);
    }
});

test("late read cannot replace the newly selected version",async()=>{
    let resolve;
    const v=await view({read:r=>r.version===2?new Promise(done=>resolve=done):Promise.resolve(Buffer.from("private body"))});
    assert.equal(v.get("discuss"),undefined);
    const selector=v.get("version");
    selector.value="1";
    await selector.events.change();
    resolve(Buffer.from("private body"));
    await tick();
    v.get("discuss").click();
    assert.deepEqual(v.calls,[["all","相談 〔企画／議事録.md／v1〕 "]]);
});

test("reject unsafe names and non-text data, enforce byte limits",async()=>{
    for (const bad of ["〔","〕","／","@","＠","!","！","\r","\n","\t","\0","\u2028","\u2029"]) {
        for (const row of [{case:"a"+bad+"b"},{name:"a"+bad+"b.txt"}])
            assert.equal((await view({row})).get("discuss"),undefined);
    }
    for (const row of [{case:" a"},{case:"a　"},{name:" a.md"},{name:"a.md "},{case:"あ".repeat(86)},
        {name:"あ".repeat(84)+".txt"},{name:"a.py"},{version:0},{size:1}])
        assert.equal((await view({row})).get("discuss"),undefined);
    for (const bytes of [Buffer.alloc(0),Buffer.alloc(12289,65),Buffer.from([0xff]),Buffer.from([0]),Buffer.from([1])])
        assert.equal((await view({bytes})).get("discuss"),undefined);
    for (const name of ["あ".repeat(84)+".md","a.csv","a.txt"])
        for (const size of [1,12288])
            assert.ok((await view({bytes:Buffer.alloc(size,65),row:{name,case:"あ".repeat(85)}})).get("discuss"));
});

test("shared history flags an older version and only opens the latest on request",async()=>{
    for (const [type,lang,label] of [["P","en","Open latest (v2)"],["G","ja","最新版を開く（第2版）"]]) {
        const reads=[];
        const v=await view({type,lang,read:async r=>{
            reads.push(r.version);
            return Buffer.from(r.version===1?"Willow Hall":"Cedar Hall");
        }});
        const selector=v.get("version");
        assert.equal(v.get("latest"),undefined);
        selector.value="1";
        await selector.events.change();
        assert.equal(v.get("preview").textContent,"Willow Hall");
        assert.deepEqual(reads,[2,1]);
        const action=v.get("latest");
        assert.equal(action?.textContent,label);
        assert.match(textOf(action.parent),lang==="en"?/Viewing version 1/:/第1版を表示中/);
        await action.click();
        assert.equal(selector.value,"2");
        assert.equal(v.get("preview").textContent,"Cedar Hall");
        assert.equal(v.get("latest"),undefined);
        action.click();
        assert.deepEqual(reads,[2,1,2]);
        assert.deepEqual(v.calls,[]);
    }
});

test("a private approval never gets a shortcut to another version and an old room cannot switch",async()=>{
    for (const type of ["D","P"]) {
        const reads=[];
        const v=await view({type,read:async r=>{reads.push(r.version);return Buffer.from("content");}});
        const selector=v.get("version");
        selector.value="1";
        await selector.events.change();
        if(type==="D") assert.equal(v.get("latest"),undefined);
        else {
            const action=v.get("latest");
            v.state.channels.currentChannelId=owner;
            await action.click();
            assert.equal(selector.value,"1");
        }
        assert.deepEqual(reads,[2,1]);
    }
});

test("unsupported origin explains where to check the connection settings",async()=>{
    const v=await view({listError:"origin"});
    assert.match(textOf(v.root),/設定でMattermostのURLとプラグインの接続先/);
});
