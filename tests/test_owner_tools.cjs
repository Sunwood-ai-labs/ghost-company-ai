const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const vm = require("node:vm");

const src = fs.readFileSync(path.join(__dirname, "../src/ghostco/browser/portal.js"), "utf8");

function page(lang, mine) {
    const tr = (ja, en) => lang === "en" ? en : ja;
    const pages = vm.runInNewContext(src + "\ncompanyPages", {tr}, {timeout: 1000});
    const nodes = [];
    const put = (parent, tag, label, cls) => {
        const el = {parent, tag, label, cls, dataset:{}, setAttribute(){}, addEventListener(){}};
        nodes.push(el);
        return el;
    };
    const make = (parent, label, action, cls) => Object.assign(put(parent,"button",label,cls), {action});
    const opened = [];
    const ticket = "G-5EE1-344A";
    const list = pages({
        lang,content:{},put,make,team:["Rin","Shiori","Takumi","Mio"],items:[],
        show:id => opened.push(id), project:"https://github.com/Sunwood-ai-labs/ghost-company-ai/",
        ownerCase: mine ? {ticket} : null, openOwner: () => opened.push(ticket),
        insert:()=>assert.fail("No room draft allowed"),
    });
    list.home();
    const tile=nodes.find(n=>n.dataset.go==="desk");
    assert.ok(tile);
    tile.action();
    assert.deepEqual(opened,["desk"]);
    nodes.length=0;
    list.desk();
    return {nodes,opened,ticket};
}

for (const lang of ["en","ja"]) {
    test(lang+" owner guide opens a case only after an explicit click",()=>{
        const {nodes,opened,ticket}=page(lang,true);
        const body=nodes.map(n=>n.label).join(" ");
        for (const term of ["!desk","!models","!models set dev","!consult","!usage","!identity","!memory","!tools","!rule","!skill"]) {
            assert.ok(body.includes(term),term);
        }
        assert.ok(body.includes(lang==="ja"?"本人用ツール":"Owner tools"));
        const runtimeGuide=nodes.find(n=>n.href?.endsWith("/docs/harnesses.md"));
        assert.equal(runtimeGuide.label,lang==="ja"?"手順を読む ↗":"Read setup instructions ↗");
        const skillGuide=nodes.find(n=>n.href?.endsWith("/docs/skillbook.md"));
        assert.equal(skillGuide.label,lang==="ja"?"手順を読む ↗":"Read instructions in Japanese ↗");
        assert.deepEqual(opened,["desk"]);
        nodes.find(n=>n.tag==="button" && n.label.includes(ticket)).action();
        assert.deepEqual(opened,["desk",ticket]);
        assert.ok(!nodes.some(n=>n.tag==="input"||n.tag==="textarea"));
    });
    test(lang+" observers only get the guide, never a private action or ticket",()=>{
        const {nodes,opened,ticket}=page(lang,false);
        assert.ok(!nodes.some(n=>n.label?.includes(ticket)||n.dataset.private));
        assert.deepEqual(opened,["desk"]);
        assert.ok(nodes.every(n=>!n.href || n.href.startsWith("https://github.com/Sunwood-ai-labs/ghost-company-ai/")));
    });
}
