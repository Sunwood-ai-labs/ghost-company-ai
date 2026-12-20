const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');

const filename = path.join(__dirname, '../src/ghostco/browser/language.js');
const script = new vm.Script(fs.readFileSync(filename, 'utf8') +
    '\n({initializeLanguage, ghostLanguage, changeLanguage, tr, displayName, requestPrefix})',
    {filename});
const pluginId = 'test.ghostco';
const key = pluginId + '.language.v1';

function fixture({browser = 'ja', values = new Map(), storage} = {}) {
    const events = [];
    const window = {
        localStorage: storage ?? {
            getItem: name => values.get(name) ?? null,
            setItem: (name, value) => values.set(name, value),
        },
        dispatchEvent(event) { events.push([event.type, api.ghostLanguage()]); },
    };
    const api = script.runInNewContext({pluginId, window, navigator: {language: browser}, Event},
        {timeout: 1000});
    function initialize(locale) {
        const users = {currentUserId: 'me', profiles: locale ? {me: {locale}} : {}};
        api.initializeLanguage({getState: () => ({entities: {users}})});
        return api.ghostLanguage();
    }
    return {...api, initialize, events, values};
}

test('Japanese default, profile locale before browser, and English regional variants', () => {
    const lang = fixture({browser: 'en-US'});
    assert.equal(lang.ghostLanguage(), 'ja');
    assert.equal(lang.tr('日本語', 'English'), '日本語');
    assert.equal(lang.initialize('ja'), 'ja');
    assert.equal(lang.initialize('enough'), 'ja');
    assert.equal(lang.initialize('EN-GB'), 'en');
    assert.equal(lang.initialize(), 'en');
    assert.equal(lang.tr('日本語', 'English'), 'English');
    assert.equal(fixture().initialize('en'), 'en');
    assert.equal(fixture({browser: 'fr'}).initialize(), 'ja');
    assert.deepEqual(lang.events, []);
    assert.equal(lang.values.size, 0);
});

test('switches persist across fresh contexts and notify listeners after updating', () => {
    const lang = fixture();
    assert.equal(lang.changeLanguage('en'), true);
    assert.deepEqual([...lang.values], [[key, 'en']]);
    assert.equal(fixture({values: lang.values}).initialize('ja'), 'en');
    assert.equal(lang.changeLanguage('ja'), true);
    assert.equal(fixture({values: lang.values}).initialize('en'), 'ja');
    assert.deepEqual(lang.events, [['ghostco-language', 'en'], ['ghostco-language', 'ja']]);
});

test('invalid stored and requested languages cannot override the active locale', () => {
    const lang = fixture({values: new Map([[key, 'de']])});
    assert.equal(lang.initialize('en'), 'en');
    for (const invalid of ['de', '', 'JA', 'en-US', null, undefined, '__proto__']) {
        assert.equal(lang.changeLanguage(invalid), false);
        assert.equal(lang.ghostLanguage(), 'en');
    }
    assert.deepEqual([...lang.values], [[key, 'de']]);
    assert.deepEqual(lang.events, []);
});

test('blocked storage still allows temporary switches and dispatches an event', () => {
    function denied() { throw new Error('storage denied'); }
    const lang = fixture({storage: {getItem: denied, setItem: denied}});
    assert.equal(lang.initialize('en'), 'en');
    assert.equal(lang.changeLanguage('ja'), false);
    assert.equal(lang.ghostLanguage(), 'ja');
    assert.deepEqual(lang.events, [['ghostco-language', 'ja']]);
});

test('only built-in display names are translated, preserving unknown text verbatim', () => {
    const lang = fixture();
    const names = ['みんな', 'リン', 'シオリ', 'タクミ', 'ミオ'];
    const custom = ['青木', 'リンさん', '  Team B  ', '本文 @dev', 'constructor', '__proto__', ''];
    assert.deepEqual(names.map(lang.displayName), names);
    assert.deepEqual(custom.map(lang.displayName), custom);
    lang.changeLanguage('en');
    assert.deepEqual(names.map(lang.displayName), ['Everyone', 'Rin', 'Shiori', 'Takumi', 'Mio']);
    assert.deepEqual(custom.map(lang.displayName), custom);
});

test('request prefixes use Japanese team names or English command handles without @all', () => {
    const lang = fixture();
    const team = ['代表', '青木', '佐藤', '山田'];
    const roles = ['all', 'research', 'dev', 'qa'];
    const prefixes = () => roles.map(role => lang.requestPrefix(role, team));
    assert.deepEqual(prefixes(), ['@みんな', '@青木', '@佐藤', '@山田']);
    lang.changeLanguage('en');
    assert.deepEqual(prefixes(), ['@team', '@research', '@dev', '@qa']);
    for (const role of ['unknown', 'constructor', '__proto__', '@all']) {
        assert.throws(() => lang.requestPrefix(role, team), /Unknown role/);
    }
});

test('a custom name of all must not turn an individual request into a broadcast', () => {
    const lang = fixture();
    for (const invalid of ['all', 'ALL', 'here', 'channel', 'all !qa', 'x\n@all', null]) {
        const team = ['代表', '青木', invalid, '山田'];
        assert.equal(lang.displayName(team[2]), invalid);
        assert.equal(lang.requestPrefix('dev', team), '@dev');
    }
});
