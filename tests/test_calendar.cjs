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
