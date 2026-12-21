const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../src/ghostco/browser/workspace.js'), 'utf8');
const id = 'c'.repeat(26), uid = 'u'.repeat(26);
const member = {channel_id: id, user_id: uid};

function openSchedule(myMembers) {
    const channels = {currentChannelId: id, channels: {[id]: {id, type: 'P'}}, myMembers};
    const entities = {channels, users: {currentUserId: uid}, posts: {posts: {}},
        teams: {currentTeamId: 'team', teams: {team: {}}}};
    let notify, planner;
    const noop = () => {};
    function element() {
        return {
            children: [], dataset: {}, classList: {add: noop, toggle: noop},
            addEventListener(name, fn) { if (name === "click") this.click = fn; },
            setAttribute: noop, removeAttribute: noop, focus: noop, before: noop,
            querySelector: element, cloneNode: element,
            replaceChildren() { this.children = []; },
            showModal() { this.open = true; },
            close() { this.open = false; },
        };
    }
    const body = element();
    const mount = vm.runInNewContext(source + '\nmountWorkspace', {
        document: {body, documentElement: element(), createDocumentFragment: element,
            querySelector: s => s === '#ghostco-guide label' ? element() : null, getElementById: noop},
        window: {React: {createElement: noop}, addEventListener: noop},
        MutationObserver: class { observe() {} },
        put(parent) { const child = element(); parent.children.push(child); return child; },
        pluginId: 'ghostco', __GHOST_BADGES__: {}, ghostLanguage: () => 'ja',
        tr: ja => ja, localizedLabel: noop, displayName: name => name, isId: x => x?.length === 26,
        project: noop, registerRich: noop, localFrame: noop, matchMedia: () => ({matches: false}),
        companyPages: ({show}) => ({home: () => show('schedule')}),
        openPlanner(options) { planner = options; options.put(options.content, 'section'); },
    });
    mount({registerPostEditorActionComponent: noop, registerChannelIntroButtonAction: noop},
        {getState: () => ({entities}), subscribe(fn) { notify = fn; }}, noop, '');
    const tabs = body.children[0].children.find(node => node.children.some(el => el.dataset.tab));
    tabs.children.find(el => el.dataset.tab === 'home').click();
    return {planner, update(members) { channels.myMembers = members; notify(); }};
}

test('schedule loses its scope when only the current channel membership disappears', () => {
    const {planner, update} = openSchedule({[id]: member, other: {user_id: uid}});
    update({[id]: {...member, msg_count: 3}});
    assert.equal(planner.work.open, true);
    assert.equal(planner.current(), true);
    update({});
    assert.equal(planner.work.open, false);
    assert.equal(planner.content.children.length, 0);
    assert.equal(planner.current(), false);
    update({[id]: member});
    assert.equal(planner.current(), false);
});

test('unloaded membership stays open and later membership loss is observed', () => {
    const {planner, update} = openSchedule(undefined);
    update({});
    assert.equal(planner.current(), true);
    update({[id]: member});
    assert.equal(planner.work.open, true);
    update({});
    assert.equal(planner.work.open, false);
});
