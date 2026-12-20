const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const js = ["sysml", "rich", "diagrams"].map(name =>
    fs.readFileSync(path.join(__dirname, "../src/ghostco/browser", name + ".js"), "utf8")).join("\n");
const {prepareDiagram, reportForPost} = vm.runInNewContext(js + "\n({prepareDiagram, reportForPost})");

test("permit ordinary diagrams, including Japanese labels and SysML connections", () => {
    const flow = "flowchart LR\n A[開始] --> B[確認]";
    assert.equal(prepareDiagram("mermaid", flow), flow);
    assert.match(prepareDiagram("mermaid", "sequenceDiagram\n A->>B: 結果"), /結果/);
    assert.match(prepareDiagram("sysml", "package Demo { part x; part y; connect x to y; }"), /---/);
});
test("unsafe or oversized figures never reach the renderer", () => {
    for (const code of [
        "%%{init: {}}%%\nflowchart LR", "---\nconfig:\n---\nflowchart LR",
        "graph TD\nclick a callback", "flowchart TD\na[<img src=x>]", "flowchart TD\na[https://host.invalid]",
        "graph TD\na@{ img: 'a' }", "flowchart TB\nclassDef x fill:url(//external)",
        "graph TD\na --> b\nstyle x fill:blue", "graph TB\nA[`text`]", "graph TD\n" + "a".repeat(8193),
        "flowchart LR\n" + "a-->b;".repeat(610), "notADiagram"
    ]) assert.throws(() => prepareDiagram("mermaid", code));
    assert.throws(() => prepareDiagram("sysml", "package X { part x; connect x to missing; }"));
    assert.throws(() => prepareDiagram("html", "graph TD\nA"));
});
test("only display a report if bot, user, direct channel and plain fallback agree", () => {
    const uid = "a".repeat(26), bot = "b".repeat(26);
    const e = {users:{currentUserId:uid, profiles:{[bot]:{is_bot:true}}},
        channels:{channels:{c:{type:"D",name:uid+"__"+bot}}}};
    const answer = "# 結果\n**確認**";
    const msg = "```\nDONE　J-99999999999999999999999999999999\nDev　" + answer + "\n```";
    const p = {user_id:bot, root_id:"d".repeat(26),channel_id:"c",message:msg,
        props:{ghostco_report:answer, ghostco_reader:uid}};
    assert.equal(reportForPost(e, p), answer);
    for (const patch of [{edit_at:1},{delete_at:1},{message:"承認待ち"},{props:{}},
        {props:{...p.props,from_webhook:true}},{props:{...p.props,ghostco_report:"different"}},
        {props:{...p.props,ghostco_reader:bot}},{user_id:uid},{type:"custom_event"}]) {
        assert.equal(reportForPost(e, {...p,...patch}),null);
    }
    e.channels.channels.c.type = "G";
    assert.equal(reportForPost(e,p), null);
});

test("figure document is a sibling of the exact local Web App bundle, even under a site prefix", () => {
    const {diagramAddress} = vm.runInNewContext(js + "\n({diagramAddress})", {URL});
    const id = "ai.sunwood.ghost-company", origin = "https://team.invalid";
    const file = "diagram-" + "a".repeat(24) + ".html";
    const base = origin + "/workspace/static/plugins/" + id + "/";
    const script = base + id + "_0234567890abcdea_bundle.js";
    assert.equal(diagramAddress(script + "?v=7", origin, id, file), base + file);
    for (const url of [null, "invalid", script.replace("team.", "evil."), script.replace("https:", "http:"),
        script.replace("/plugins/", "/uploads/"), script.replace(id, "other"), base + "main.js"]) {
        assert.equal(diagramAddress(url, origin, id, file), "");
    }
    assert.equal(diagramAddress(script, origin, id, "../outside"), "");
});
