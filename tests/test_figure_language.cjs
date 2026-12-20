const test = require("node:test");
const assert = require("node:assert/strict");
const vm = require("node:vm");
const fs = require("node:fs");
const path = require("node:path");
const source = name => fs.readFileSync(path.join(__dirname, "../src/ghostco/browser", name + ".js"), "utf8");

function events() {
    const handlers = new Map();
    return {
        addEventListener(type, fn) { handlers.set(type, fn); },
        removeEventListener(type, fn) { assert.equal(handlers.get(type), fn); handlers.delete(type); },
        emit(type, event) { return handlers.get(type)?.(event); },
        handlers
    };
}

// Drive the registered component and its keyed Figure with a small hook harness.
function mount(window, element) {
    const slots = [], cleanups = [];
    let index, dirty;
    const render = () => {
        index = 0;
        dirty = false;
        return element.type(element.props);
    };
    window.React.useState = initial => {
        const i = index++;
        if (!(i in slots)) slots[i] = typeof initial === "function" ? initial() : initial;
        return [slots[i], value => {
            slots[i] = typeof value === "function" ? value(slots[i]) : value;
            dirty = true;
        }];
    };
    window.React.useRef = current => slots[index++] ??= {current};
    window.React.useEffect = fn => {
        const i = index++;
        if (!(i in slots)) cleanups.push(slots[i] = fn());
    };
    return {render, dirty: () => dirty, close: () => cleanups.forEach(fn => fn?.())};
}

test("live language changes remount the diagram and release subscriptions", () => {
    let lang = "ja", Post, stopped = false;
    const window = events();
    const h = (type, props, ...children) => ({type, props:{...props, children}});
    let active;
    window.React = {createElement:h};
    const hooks = {};
    for (const key of ["useEffect", "useState", "useRef"]) hooks[key] = (...args) => active[key](...args);
    const entities = {posts:{posts:{p:{user_id:"u", message:"```sysml\npackage Demo { part x; part y; connect x to y; }\n```"}}},
        users:{profiles:{u:{}}}, channels:{channels:{}}};
    const store = {getState:() => ({entities}), subscribe:() => () => { stopped = true; }};
    const register = vm.runInNewContext(["sysml","rich","replies","diagrams"].map(source).join("\n") + "\nregisterRich",
        {window, ghostLanguage:() => lang, setTimeout:() => 1, clearTimeout() {}});
    Object.assign(window.React, hooks);
    register({registerPostMessageAttachmentComponent:fn => { Post = fn; }}, store, "/frame");
    function component(el) {
        const context = {React:{}};
        const instance = mount(context, el);
        return {...instance, render() { active = context.React; return instance.render(); }};
    }
    const post = component(h(Post, {postId:"p"}));
    post.render();
    const ja = post.render().props.children.at(-1);
    const invalid = component(h(ja.type, {language:"mermaid", code:"notADiagram", lang:"ja"}));
    const fallback = invalid.render();
    const [label, status, raw, iframe] = fallback.props.children;
    assert.equal(fallback.props.tabIndex, 0);
    assert.equal(status.props.role, "status");
    assert.equal(fallback.props["aria-description"], status.props.children[0]);
    assert.equal(raw.props.tabIndex, 0);
    assert.equal(raw.props["aria-label"], "図の原文");
    assert.equal(raw.props.children[0].props.children[0], "notADiagram");
    assert.ok(!label.props.children[1] && !iframe);
    const positions = [];
    const node = {scrollIntoView:options => positions.push(options.block)};
    fallback.props.onFocus({target:node, currentTarget:node});
    fallback.props.onFocus({target:raw, currentTarget:node});
    assert.deepEqual(positions, ["center"]);
    invalid.close();
    const first = component(ja);
    assert.equal(first.render().props.tabIndex, undefined);
    first.render();
    assert.equal(first.render().props.children[0].props.children[0], "SysML v2 · 部品と接続");
    lang = "en";
    window.emit("ghostco-language");
    assert.ok(post.dirty());
    const article = post.render();
    assert.equal(component(article).render().props.lang, "en");
    const en = article.props.children.at(-1);
    assert.notEqual(ja.props.key, en.props.key);
    first.close();
    assert.ok(!window.handlers.has("message"));
    const figure = component(en);
    figure.render();
    const [caption,,,frame] = figure.render().props.children;
    assert.equal(caption.props.children[0], "SysML v2 · Parts and connections");
    const toggle = caption.props.children[1];
    assert.equal(toggle.props.children[0], "Show source");
    toggle.props.onClick({stopPropagation() {}});
    assert.equal(figure.render().props.children[0].props.children[1].props.children[0], "Show diagram");
    assert.equal(frame.props.sandbox, "allow-scripts");
    const sent = [];
    const child = {postMessage:data => sent.push(data)};
    frame.props.ref.current = {contentWindow:child};
    const ready = {source:child, origin:"null", data:{type:"gc-ready"}};
    window.emit("message", {...ready, origin:"https://wrong.invalid"});
    window.emit("message", {...ready, source:{}});
    window.emit("message", ready);
    window.emit("message", ready);
    assert.equal(sent.length, 1);
    assert.deepEqual(Object.keys(sent[0]).sort(), ["input","lang"]);
    assert.equal(sent[0].lang, "en");
    assert.match(sent[0].input, /---/);
    window.emit("message", {...ready, data:{type:"gc-invalid"}});
    assert.match(figure.render().props.children[1].props.children[0], /Unable to display/);
    assert.equal(figure.render().props.tabIndex, 0);
    figure.close();
    lang = "ja";
    window.emit("ghostco-language");
    assert.ok(post.dirty());
    assert.equal(post.render().props.children.at(-1).props.key, ja.props.key);
    post.close();
    assert.ok(stopped);
    assert.equal(window.handlers.size, 0);
});

test("opaque frame accepts only parent input, preserves legacy Japanese and toggles zoom", async () => {
    for (const english of [true, false]) {
        const window = {...events(), scrollTo() {}}, button = {...events(), style:{}, setAttribute() {}};
        const picture = {style:{}, viewBox:{baseVal:{width:800}}, querySelector:()=>true,
            before() {}, getBoundingClientRect:()=>({height:180})};
        const document = {documentElement:{clientWidth:320}, body:{replaceChildren() {}},
            importNode() {}, querySelector:()=>picture, createElement:()=>button};
        const messages = [], parent = {postMessage:m => messages.push(m.type)};
        const origin = "https://team.invalid";
        const input = "graph TD\nA-->B";
        vm.runInNewContext(source("diagram-frame"), {window, document, parent, URL, location:{href:origin+"/frame"},
            ResizeObserver:class { observe() {} },
            DOMParser:class { parseFromString() { return {documentElement:{localName:"svg", attributes:[],
                querySelector:()=>null, querySelectorAll:()=>[]}}; } },
            mermaid:{initialize(opts) { assert.equal(opts.securityLevel, "strict"); },
                render(id, code) { assert.equal(code, input); return {svg:"<svg/>"}; }}});
        const event = {source:parent, origin, data:english ? {input, lang:"en"} : input};
        for (const patch of [{source:{}}, {origin:"null"}, {data:{input, lang:"fr"}}])
            await window.emit("message", {...event,...patch});
        assert.deepEqual(messages, ["gc-ready"]);
        await window.emit("message", event);
        assert.deepEqual(messages, ["gc-ready","gc-drawn"]);
        assert.ok(!window.handlers.has("message"));
        assert.equal(document.documentElement.lang, english ? "en" : "ja");
        assert.equal(button.textContent, english ? "Zoom in" : "拡大");
        button.emit("click");
        assert.equal(button.textContent, english ? "Fit to width" : "全体表示");
        button.emit("click");
        assert.equal(picture.style.width, "100%");
    }
});
