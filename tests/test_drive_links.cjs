const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const vm = require("node:vm");
const path = require("node:path");
const src = fs.readFileSync(path.join(__dirname, "../src/ghostco/browser/drive.js"), "utf8");
const {fileLinks, linkedRow} = vm.runInNewContext(src+"\n({fileLinks,linkedRow})",
    {isId:v=>typeof v==="string" && /^[a-z0-9]{26}$/.test(v)});
const owner = "a".repeat(26), bot = "b".repeat(26), channel = "c".repeat(26);
const dm = {id:channel, type:"D", name:owner+"__"+bot};
const data = {
    users:{currentUserId:owner, profiles:{[bot]:{is_bot:true}}},
    channels:{currentChannelId:channel,channels:{[channel]:dm}}
};
const source = {id:"1".repeat(32), name:"Dev.py", version:1};
const terms = {id:"2".repeat(32), name:"Dev-実行条件.txt", version:2};
const props = {ghostco_reader:owner, ghostco_kind:"approval", ghostco_drive:JSON.stringify([source,terms])};
const post = {id:"d".repeat(26), channel_id:channel, user_id:bot, root_id:"e".repeat(26), props,
    message:"承認待ち　Dev 実行前に内容をご確認ください。"};
const reference = {...source, author:bot, channel};
test("owner can open the posted pair, even if their versions differ",()=>{
    const links=fileLinks(data,post);
    assert.equal(links.length,2);
    assert.deepEqual({...links[0]},reference);
    assert.deepEqual({...links[1]},{...terms,author:bot,channel});
    assert.ok(Object.isFrozen(links[0]));
});
test("ignore foreign, edited, attached and non-private posts",()=>{
    for (const change of [{type:"custom"},{edit_at:1},{delete_at:1},{root_id:""},{user_id:owner},
            {channel_id:owner},{file_ids:["file"]},{props:{...props,from_webhook:"true"}},
            {props:{...props,ghostco_reader:bot}},{props:{...props,attachments:[{}]}}]) {
        assert.equal(fileLinks(data,{...post,...change}).length,0);
    }
    for(const change of [{type:"P"},{type:"G"},{name:"other"},{delete_at:5}]) {
        const channels={...data.channels,channels:{[channel]:{...dm,...change}}};
        assert.equal(fileLinks({...data,channels},post).length,0);
    }
    assert.equal(fileLinks({...data,users:{...data.users,currentUserId:bot}},post).length,0);
    assert.equal(fileLinks({...data,channels:{...data.channels,currentChannelId:owner}},post).length,0);
});
test("malformed, swapped, unrelated or ambiguous pairs give no shortcuts",()=>{
    for(const refs of [null,[],[source],[terms,source],[source,source],[source,{...terms,id:source.id}],
        [{...source,version:0},terms],[source,{...terms,name:"QA-実行条件.txt"}],
        [{...source,id:"x"},terms],[source,{...terms,href:"no"}],
        [{...source,name:"QA.py"},{...terms,name:"QA-実行条件.txt"}]]) {
        assert.equal(fileLinks(data,{...post,props:{...props,ghostco_drive:JSON.stringify(refs)}}).length,0);
    }
    for(const change of [{ghostco_drive:"["},{ghostco_kind:"answer"},{ghostco_kind:"unknown"}]) {
        assert.equal(fileLinks(data,{...post,props:{...props,...change}}).length,0);
    }
});
test("a report has one revision, which is validated again against the live index",()=>{
    const review={...source,name:"レビュー.txt"};
    const item={...review,author:bot,channel};
    const links=fileLinks(data,{...post,props:{...props,ghostco_kind:"review",ghostco_drive:JSON.stringify([review])}});
    assert.deepEqual({...links[0]},item);
    const newer={...item,id:terms.id,version:2};
    assert.equal(linkedRow([newer,item],links[0]),item);
    for(const change of [{id:terms.id},{version:3},{name:"other"},{author:owner},{channel:owner}]){
        assert.ok(!linkedRow([{...item,...change}],links[0]));
    }
});

test("discussion shortcuts require the exact private-room request and pinned revision",()=>{
    const roomId="f".repeat(26), rootId="e".repeat(26), replyId="g".repeat(26);
    const room={id:roomId,type:"P",name:"private-room"};
    const parent={id:rootId,channel_id:roomId,user_id:owner,root_id:"",message:
        "@みんな 相談 〔Welcome／Brief.md／v1〕 原文の要点を確認してください。"};
    const ref={id:"3".repeat(32),case:"Welcome",author:owner,name:"Brief.md",version:1};
    const reply={id:replyId,channel_id:roomId,user_id:bot,root_id:rootId,
        message:"確認します。",props:{ghostco_discussion:"1",ghostco_role:"Research",
            ghostco_citation:JSON.stringify(ref)}};
    const state={users:data.users,channels:{currentChannelId:roomId,channels:{[roomId]:room}},
        posts:{posts:{[rootId]:parent,[replyId]:reply}}};
    const links=fileLinks(state,reply);
    assert.deepEqual({...links[0]},{...ref,channel:roomId});
    const doc = {...ref,channel:roomId};
    assert.equal(linkedRow([{...doc,author:bot},{...doc,case:"Elsewhere"},doc], links[0]),doc);
    assert.equal(linkedRow([{...doc,version:2}], links[0]),undefined);
    for (const change of [
        {channel_id:channel},
        {user_id:owner},
        {props:{...reply.props,ghostco_discussion:"0"}},
        {props:{...reply.props,ghostco_role:"Other"}},
        {props:{...reply.props,ghostco_citation:JSON.stringify({...ref,version:2})}},
        {props:{...reply.props,ghostco_citation:JSON.stringify({...ref,case:"Elsewhere"})}},
        {props:{...reply.props,ghostco_citation:JSON.stringify({...ref,author:"invalid"})}},
        {props:{...reply.props,ghostco_drive:JSON.stringify([ref])}},
        {root_id:""},
    ]) assert.equal(fileLinks(state,{...reply,...change}).length,0,JSON.stringify(change));
    for (const change of [
        {message:"@みんな 相談 〔Welcome／Brief.md〕 原文を確認してください。"},
        {edit_at:1},
        {delete_at:1},
        {channel_id:owner},
    ]) {
        const posts={...state.posts.posts,[rootId]:{...parent,...change}};
        assert.equal(fileLinks({...state,posts:{posts}},reply).length,0,JSON.stringify(change));
    }
    assert.equal(fileLinks({...state,channels:{currentChannelId:owner,channels:{[roomId]:room}}},reply).length,0);
    assert.equal(fileLinks({...state,channels:{currentChannelId:roomId,channels:{[roomId]:{...room,type:"O"}}}},reply).length,0);
});
