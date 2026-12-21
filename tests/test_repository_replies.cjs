const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");

const scripts = ["commands","drive","rich","sysml","replies","diagrams"].map(name =>
    fs.readFileSync(path.join(__dirname,"../src/ghostco/browser",name+".js"),"utf8")).join("\n");
const uid = "a".repeat(26), bot = "b".repeat(26), channel = "c".repeat(26), id = "d".repeat(26);
const repo = {provider:"github",base:"https://github.com",repo:"owner/project",issue:12,pr:23,
    head:"0123456789abcdef".repeat(2)+"01234567",original:"a".repeat(40)};
const tokens = "`owner/project` `#12` `#23` `0123456789ab` `aaaaaaaaaaaa` `!help`";
function render({data=repo,lang="ja",post={},props={},room={},botFlag=true,body=tokens}={}) {
    const p = {id,user_id:bot,root_id:"e".repeat(26),channel_id:channel,message:"**追跡中**\n"+body,...post,
        props:{ghostco_reader:uid,ghostco_brief:"repository",ghostco_lang:"ja",ghostco_alt:"**Tracking**\n"+body,
            ghostco_repository:JSON.stringify(data),...props}};
    const entities = {users:{currentUserId:uid,profiles:{[bot]:{is_bot:botFlag}}},
        posts:{posts:{[id]:p}},channels:{currentChannelId:channel,channels:{[channel]:{
            type:"D",name:uid+"__"+bot,id:channel,...room}}}};
    const h = (type,props,...children) => typeof type === "function" ?
        type({...props,children}) : {type,props:props||{},children};
    const window = {React:{createElement:h,useEffect(){},useRef(){return {};},useState(){return [0,()=>{}];}}};
    let component;
    const register = vm.runInNewContext(scripts+"\nregisterRich",
        {window,ghostLanguage:()=>lang,tr:(ja,en)=>lang==="ja"?ja:en,isId:v=>/^[a-z0-9]{26}$/.test(v)});
    register({registerPostMessageAttachmentComponent:c=>{component=c;}},
        {getState:()=>({entities})},"/frame",()=>assert.fail("no file opens"));
    return component({postId:id});
}
const nodes = r => Array.isArray(r) ? r.flatMap(nodes) : r?.type ? [r,...nodes(r.children)] : [];
const text = r => typeof r==="string" ? r : Array.isArray(r) ? r.map(text).join("") : r ? text(r.children) : "";
const links = r => nodes(r).filter(n=>n.type==="a");

test("localized owner DM exposes only explicit, safe forge links",()=>{
    for (const lang of ["ja","en"]) for (const data of [repo,
        {...repo,provider:"gitea",base:"https://git.example.org:8443"},
        {...repo,provider:"gitea",base:"http://127.0.0.1:18679"}]) {
        const r=render({lang,data});
        assert.ok(r);
        assert.ok(text(r).startsWith(lang==="ja"?"追跡中":"Tracking"));
        assert.ok(text(r).includes(data.base.split("//")[1]));
        assert.equal(text(r).includes(lang==="ja"?"運用PC専用":"Host PC only"),data.base.startsWith("http:"));
        assert.deepEqual(links(r).map(n=>n.props.href),["issues/12",data.provider==="github"?"pull/23":"pulls/23",
            "commit/"+repo.head,"commit/"+repo.original].map(s=>data.base+"/"+data.repo+"/"+s));
        assert.ok(links(r).every(n=>n.props.target==="_blank" && n.props.rel==="noopener noreferrer"));
        assert.match(text(links(r)[3]),lang==="ja"?/当初/:/Original/);
        assert.ok(!nodes(r).some(n=>n.type==="button"||n.props.onClick));
    }
});

test("issue alone and unchanged PR omit irrelevant links",()=>{
    assert.equal(links(render({data:{...repo,pr:null,head:"",original:""},body:"`owner/project` `#12`"})).length,1);
    assert.equal(links(render({data:{...repo,issue:null,original:repo.head},
        body:"`owner/project` `#23` `0123456789ab`"})).length,2);
});

test("hostile origins, paths and forged values leave the native message alone",()=>{
    for (const base of ["https://git.example@bad.org","https://git.example?x","https://git.example#x",
        "https://git.example/","https://git.example\n","http://git.example:443","http://127.0.0.1",
        "http://127.0.0.1:65536","http://127.1:80","https://0177.0.0.1","https://-bad.org",
        "https://git..example","https://git.example:0","javascript:alert(1)","https://git.LOCAL"])
        assert.equal(render({data:{...repo,provider:"gitea",base}}),null,base);
    for (const diff of [{provider:"other"},{base:"https://github.com.evil.org"},{extra:true},{issue:true},
        {issue:0},{issue:23},{issue:2147483648},{pr:"23"},{head:"A".repeat(40)},{original:undefined},
        {head:"b".repeat(40)},{pr:null},{repo:"other/project"},{repo:["owner/project"]},{issue:99}])
        assert.equal(render({data:{...repo,...diff}}),null,JSON.stringify(diff));
    for (const name of ["../project","a/.","a/b/c","a/%2e","a/"+"b".repeat(101)])
        assert.equal(render({data:{...repo,repo:name},body:tokens.replace(repo.repo,name)}),null);
});

test("reject copied metadata, altered text, attachments and other layouts",()=>{
    for (const props of [{ghostco_repository:"{"},{ghostco_repository:repo},{ghostco_repository:"null"},
        {ghostco_brief:"saved"},{ghostco_reader:bot},{ghostco_drive:"[]"},{ghostco_report:"1"},
        {ghostco_hints:"1"},{ghostco_kind:"answer"},{ghostco_alt:"**Tracking**\n"+tokens.replace("#12","#13")}])
        assert.equal(render({props}),null);
    for (const post of [{user_id:uid},{root_id:""},{edit_at:1},{file_ids:["x"]},{metadata:{files:[{}]}},
        {message:"missing heading"},{message:"**Title**\n"+tokens+" @all"}]) assert.equal(render({post}),null);
    for (const room of [{type:"P"},{type:"G"},{name:"other"}]) assert.equal(render({room}),null);
    assert.equal(render({botFlag:false}),null);
    for (const body of [tokens.replace("`#12`","#12"),tokens.replace("aaaaaaaaaaaa","bbbbbbbbbbbb"),
        tokens+" !approve abc",tokens+"x".repeat(600)]) assert.equal(render({body}),null);
});

test("duplicate keys are ambiguous even when JSON.parse would keep a valid value",()=>{
    const duplicate = JSON.stringify(repo).replace("{", '{"issue":99,');
    assert.equal(render({props:{ghostco_repository:duplicate}}),null);
});

test("canonical numeric ports and IPv4 match the forge configuration",()=>{
    for (const base of ["http://127.0.0.1:1","http://127.0.0.1:65535","https://192.168.0.2:443"])
        assert.equal(links(render({data:{...repo,provider:"gitea",base}})).length,4);
    for (const base of ["http://127.0.0.1:00","http://127.0.0.1:01","https://git.localhost",
        "https://git.example:65536","https://192.168.0.256","https://0x7f.0.0.1"])
        assert.equal(render({data:{...repo,provider:"gitea",base}}),null);
});
