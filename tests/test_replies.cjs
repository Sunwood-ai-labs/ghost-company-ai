const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const src = name => fs.readFileSync(path.join(__dirname, "../src/ghostco/browser", name + ".js"), "utf8");
const uid = "a".repeat(26), bot = "b".repeat(26), id = "c".repeat(26), channel = "d".repeat(26);
const root = "e".repeat(26);
const dm = {type: "D", name: uid + "__" + bot, id:channel};
const ja = "**リンのモデル設定を保存しました**\n単独依頼\n\n- 接続先　`local`\n- モデル　`opencode-local/qwen2.5:3b`\n\n**接続は未確認です**\n次の質問を送信\n\n全員の設定　`!models`";
const en = "**Saved model settings for Rin**\nNew requests\n\n- Connection　`local`\n- Model　`opencode-local/qwen2.5:3b`\n\n**Connection not tested**\nSend a question\n\nAll roles　`!models`";
const metadata = {ghostco_reader:uid,ghostco_brief:"saved",ghostco_lang:"ja",ghostco_alt:en};
const message = {user_id:bot, id, root_id:root, channel_id:channel, message:ja, props:metadata};
const scripts = ["commands","drive","rich","sysml","replies","diagrams"].map(src).join("\n");

function render(p = message, lang = "ja", room = dm, is_bot = true) {
    const entities = {users:{currentUserId:uid, profiles:{[bot]:{is_bot}}},
        posts:{posts:{[id]:p}},channels:{currentChannelId:channel, channels:{[channel]:room}}};
    const h = (type,props,...children) => typeof type === "function" ?
        type({...props, children}) : ({type, props:props||{}, children});
    const window = {React:{createElement:h, useEffect(){}, useRef(){return {};}, useState(){return [0,()=>{}];}}};
    let component;
    const register = vm.runInNewContext(scripts + "\nregisterRich",
        {window, ghostLanguage:()=>lang, tr:(a,b)=>lang==="ja"?a:b, isId:v=>/^[a-z0-9]{26}$/.test(v)});
    register({registerPostMessageAttachmentComponent:c=>{component=c;}},
        {getState:()=>({entities})}, "/frame", () => assert.fail("no implicit file opens"));
    return component({postId:id});
}
const nodes = root => !root || typeof root !== "object" ? [] : Array.isArray(root) ?
    root.flatMap(nodes) : [root, ...nodes(root.children)];
const text = root => typeof root === "string" ? root : Array.isArray(root) ?
    root.map(text).join("") : root ? text(root.children) : "";
const find = (root, tag) => nodes(root).filter(n=>n.type===tag);

test("one locale, same model and command, no controls or Markdown noise", () => {
    for (const lang of ["ja","en"]) {
        const r=render(message, lang);
        assert.ok(r);
        assert.match(r.props.className, /gc-brief gc-saved/);
        assert.equal(r.props.lang,lang);
        assert.ok(text(r).startsWith(lang==="ja"?"リン":"Saved"));
        assert.doesNotMatch(text(r),lang==="ja"?/Saved|Connection not tested/:/リン|保存/);
        assert.equal(find(r,"li").length,2);
        assert.deepEqual(find(r,"code").map(text),["local","opencode-local/qwen2.5:3b"]);
        assert.equal(text(find(r,"strong").find(el=>el.props.className==="gc-chat-command")), "!models");
        assert.ok(!nodes(r).some(n=>["a","button","iframe"].includes(n.type)||n.props.onClick));
        assert.equal(message.message,ja);
    }
});

test("keep the canonical post if trust, locale, commands or identifiers disagree", () => {
    for (const diff of [{type:"other"},{root_id:""},{delete_at:1},{edit_at:1},{file_ids:["f"]},
        {message:"!approve abcdef12"},{user_id:uid}]) assert.equal(render({...message,...diff}),null);
    for (const diff of [{from_webhook:"true"},{ghostco_reader:bot},{ghostco_lang:"es"},
        {ghostco_brief:"other"},{ghostco_kind:"approval"},{ghostco_alt:en.replace("local","other")},
        {ghostco_alt:en+" @all"},{ghostco_alt:en+" [doc](https://test)"},{ghostco_alt:en+" !reject abcdef12"},
        {ghostco_alt:en+"x".repeat(600)},{ghostco_alt:null},{ghostco_alt:en.replace("!models","!stop")}])
        assert.equal(render({...message,props:{...metadata,...diff}},"en"),null,JSON.stringify(diff));
    for(const room of [{...dm,type:"P"},{...dm,delete_at:1},{...dm,name:"other"}])
        assert.equal(render(message,"en",room),null);
    assert.equal(render(message,"en",dm,false),null);
});

test("a long directory still has the verified document link", () => {
    const file={name:"詳細.txt",id:"d".repeat(32),version:2};
    const props={...metadata,ghostco_drive:JSON.stringify([file]),ghostco_kind:"details",ghostco_brief:"directory"};
    const r=render({...message,props},"en");
    assert.ok(text(r).includes("Saved model settings"));
    assert.deepEqual(find(r,"button").map(n=>n.props["data-gc-file"]),[file.id]);
    assert.equal(render({...message,props:{...props,ghostco_drive:"[]"}}),null);
});

test("role and no action are explicit for room proposals, never short literal answers", () => {
    for (const role of ["Research","Dev","QA"]) {
        const props={ghostco_role:role,ghostco_discussion:"1"};
        const post={...message,props,message:"字幕の確認を提案します。"};
        for (const type of ["G","P"]) {
            const room={...dm,type};
            assert.ok(text(render(post,"ja",room)).endsWith("の提案 · 未実施"+post.message));
            assert.ok(text(render(post,"en",room)).startsWith((role==="Dev"?"Development":role)+" proposal · No action taken"));
            assert.equal(render({...post,props:{ghostco_role:role}},"en",room),null);
            assert.equal(render(post,"ja",room,false),null);
        }
        assert.equal(render(post),null);
    }
});

test("short answers stay native, structured answers get headings, emphasis and copyable code", () => {
    const props={ghostco_reader:uid,ghostco_kind:"answer"};
    const post={...message,props,message:"**今日の要点**\n- `Tokyo`\n- Nagoya\n\n```python\n    x=1\n\n    y=2\n```"};
    const r=render(post,"en");
    assert.equal(text(find(r,"strong")[0]),"今日の要点");
    assert.equal(r.props.lang,"ja");
    assert.equal(find(r,"li").length,2);
    assert.equal(find(r,"pre")[0].props.tabIndex,0);
    assert.equal(text(find(r,"pre")[0]),"    x=1\n\n    y=2");
    for(const value of ["Tokyo","4月17日","**結果**\n!approve 12345678","```python\nopen"])
        assert.equal(render({...post,message:value}),null);
});