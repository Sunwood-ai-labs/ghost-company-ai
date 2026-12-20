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
