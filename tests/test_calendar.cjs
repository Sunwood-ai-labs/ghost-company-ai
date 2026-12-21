const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const fs = require("node:fs");
const vm = require("node:vm");

const context = vm.createContext({URL});
vm.runInContext(fs.readFileSync(path.join(__dirname,"../src/ghostco/browser/calendar.js"),"utf8"), context);
const root = context.ghostSiteBase;
const teams = {currentTeamId:"t",teams:{t:{name:"ghost-team"}}};
test("preferences use only the active team site and deployment prefix",()=>{
    for(const url of ["https://example.test/ghost-team/channels/my-room",
        "https://example.test/chat/ghost-team/pl/post","http://127.0.0.1:8956/ghost-team/messages/x"]) {
        const loc=new URL(url);
        assert.equal(root(loc, teams),url.split("/ghost-team/")[0]);
    }
});
test("a stale team, untrusted URL prefix, or insecure remote site cannot receive plans",()=>{
    for(const url of ["https://example.test/abcdefgh/","https://example.test/%2f/ghost-team/pl/post",
        "https://example.test//other.site/ghost-team/pl/post","http://example.test/ghost-team/channels/name",
        "file:///ghost-team/channels/name"]) {
        assert.throws(()=>root(new URL(url),teams));
    }
    assert.throws(()=>root(new URL("https://example.test/ghost-team/pl/post"),{}));
});
test("English day and plan counts keep the singular in labels and summaries", () => {
    for (const unit of ["plan", "day"]) {
        assert.equal(context.calendarCount(1, unit), "1 " + unit);
        assert.equal(context.calendarCount(0, unit), "0 " + unit + "s");
        assert.equal(context.calendarCount(2, unit), "2 " + unit + "s");
    }
});

test("schedule labels state the visible list and the other list separately", () => {
    assert.equal(context.scheduleStateText(false, true), "Showing: Active plans");
    assert.equal(context.scheduleStateText(true, true), "Showing: Canceled plans");
    assert.equal(context.scheduleToggleText(false, true), "Show canceled plans");
    assert.equal(context.scheduleToggleText(true, true), "Show active plans");
    assert.equal(context.scheduleStateText(false, false), "表示中：有効な予定");
    assert.equal(context.scheduleStateText(true, false), "表示中：取消済みの予定");
});

test("calendar view and disallowed-origin errors explain the current state", () => {
    assert.equal(context.calendarStateText("month", true), "Showing: Month view");
    assert.equal(context.calendarStateText("month", false), "表示中：月表示");
    assert.match(context.calendarLoadErrorText(new Error("origin"), true), /approved Mattermost site/);
    assert.match(context.calendarLoadErrorText(new Error("origin"), true), /administrator/);
    assert.match(context.calendarLoadErrorText(new Error("origin"), false), /許可されていません/);
});

test("planner defaults to personal, isolates registered private channels and rejects stale actions", async () => {
    const uid = "u".repeat(26), teamId = "a".repeat(26);
    const state = {users:{currentUserId:uid},teams:{currentTeamId:teamId,
        teams:{[teamId]:{name:"alpha",display_name:"Alpha"}}}};
    const id = "c".repeat(26);
    const room = {id,team_id:teamId,type:"P"};
    state.channels = {currentChannelId:id,channels:{[id]:room}};
    let registered = true;
    const directory = async () => ({team_id:teamId,channels:[{id,display_name:"Sales",registered}]});
    const plan = {id:"0123456789abcdef",kind:"task",role:"all",repeat:"none",note:"",
        start:"2026-12-20T09:00",end:"2026-12-20T10:00",allDay:false,deleted:false,revision:1};
    const entry = (category,title)=>({user_id:uid,category,name:plan.id,value:JSON.stringify({...plan,title})});
    const rows = [
        entry("gcdept"+id,"Sales plan"),entry("ghostco_plan","Personal reminder")];
    const drafts = [], writes = [];
    const ctx = vm.createContext({URL,location:new URL("https://example.test/alpha/channels/lab"),
        ghostDepartments:directory,requestPrefix:()=>"Request",ghostPreferencesClient:()=>({
            getUserPreferences:async()=>rows,savePreferences:async(...args)=>writes.push(args)
        })});
    for (const file of ["agenda","periods","plan-fields","plans","calendar"]) {
        vm.runInContext(fs.readFileSync(path.join(__dirname,"../src/ghostco/browser",file+".js"),"utf8"),ctx);
    }
    const nodes = [];
    function put(parent,tag,text="") {
        const node = {parent,tag,text,dataset:{},children:[],focus(){},setAttribute(){},addEventListener(){},
            get isConnected(){return !parent || (parent.isConnected && parent.children.includes(this));},
            replaceChildren(){this.children=[];},querySelector(){return null;},querySelectorAll(){return [];},
            removeAttribute(){}};
        nodes.push(node);
        parent?.children.push(node);
        return node;
    }
    const content = put(null,"div");
    const make = (parent,text,click)=>Object.assign(put(parent,"button",text),{click});
    const action = key=>nodes.find(n=>n.isConnected && n.dataset.action===key);
    const visible = text=>nodes.some(n=>n.isConnected && n.text.includes(text));
    const settle = ()=>new Promise(resolve=>setImmediate(resolve));
    const open = ()=>ctx.openPlanner({work:{open:true},content,put,make,current:()=>true,
        fail:()=>{},lang:"en",entities:()=>state,team:["A","B","C","D"],canDraft:true,
        insert:(...args)=>drafts.push(args)},"schedule");
    open();
    await settle();
    assert.ok(!visible("Sales plan") && visible("Personal reminder"));
    const stale = action("details");
    action("scope-department").click();
    await settle();
    stale.click();
    assert.ok(visible("Sales plan") && !visible("Personal reminder"));
    action("details").click();
    assert.ok(!action("draft"));
    registered = false;
    action("postpone").click();
    await settle();
    assert.equal(writes.length,0);
    assert.ok(!visible("Sales plan"));
    action("scope-common").click();
    await settle();
    assert.ok(visible("Personal reminder"));
    assert.ok(!action("scope-department"));
    for (const lookup of [undefined,async()=>{throw Error()},directory]) {
        content.replaceChildren();
        ctx.ghostDepartments = lookup;
        registered = true;
        room.type = lookup === directory ? "D" : "P";
        open();
        await settle();
        assert.ok(visible("Personal reminder") && !action("scope-department"));
    }
    room.type = "P";
    content.replaceChildren();
    open();
    await settle();
    action("scope-department").click();
    state.channels.currentChannelId = "d".repeat(26);
    await settle();
    assert.ok(!visible("Sales plan"));
});
