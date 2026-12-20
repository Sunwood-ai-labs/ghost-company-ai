const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const filename = path.resolve(__dirname, '../src/ghostco/browser/commands.js');
const source = fs.readFileSync(filename, 'utf8');
const ghostCommand = vm.runInNewContext('(function () {\n' + source + '\nreturn ghostCommand;\n})()', {}, {filename});

test('recognizes the exact router, office and desk keys', () => {
    for (const key of [
        '!approve', '!reject', '!review', '!adopt', '!decline', '!revise',
        '!profile', '!check', '!ask', '!consult', '!status', '!stop',
        '!pause', '!resume', '!members', '!help', '!team', '!dev', '!research', '!qa',
        '!models', '!desk', '!tools', '!identity', '!memory', '!rule', '!skill', '!usage',
    ]) {
        assert.equal(ghostCommand(key), key);
        assert.equal(ghostCommand(key + '\t確認してください'), key);
        assert.equal(ghostCommand(key + '  日本語 !stop'), key);
    }
});

test('leaves argument validation to the caller', () => {
    assert.equal(ghostCommand('!approve invalid'), '!approve');
    assert.equal(ghostCommand('!review 999'), '!review');
    assert.equal(ghostCommand('!usage \t'), '!usage');
});

test('rejects quoted, embedded, indented, unknown or lookalike commands', () => {
    for (const text of [
        '', null, undefined, 1, {}, ['!usage'], '本文 !usage', '> !usage', '"!usage"',
        '\x60!usage\x60', '\x60\x60\x60!usage\x60\x60\x60', ' !usage', '\t!usage', '　!usage',
        '!unknown', '!doctype', '!!usage', '!Usage', '！usage', '!ｕsage', '!uѕage',
        '!usage2', '!usage_more', '!usage-more', '!usage。', '!usage日本語',
        '!usage\u200b', '\ufeff!usage', '!usage\u00a0引数', '!usage　引数',
    ]) assert.equal(ghostCommand(text), '');
});

test('rejects line breaks anywhere, including a final newline', () => {
    for (const br of ['\n', '\r', '\r\n', '\v', '\f', '\u0085', '\u2028', '\u2029']) {
        assert.equal(ghostCommand(br + '!review'), '');
        assert.equal(ghostCommand('!review' + br), '');
        assert.equal(ghostCommand('!review 1' + br + '!approve abcdef12'), '');
    }
});

const format = (text, extra = {}, rendered = text) => {
    const post = {message: text, type: "", props: {}, ...extra};
    const old = JSON.stringify(post);
    const hook = vm.runInNewContext(source + "\nformatGhostCommand");
    const result = hook(post, rendered);
    assert.equal(JSON.stringify(post), old);
    return result;
};
test('only the known leading token gets emphasis on render, preserving every argument', () => {
    for (const message of ['!usage','!review 2','!approve XXXXXXXX','!dev  先頭に `|` を挿入','!ask\t@takumi help']) {
        const token = ghostCommand(message);
        const formatted = format(message);
        assert.equal(formatted, '**' + token + '**' + message.slice(token.length));
        assert.equal(format(message, {}, formatted), formatted);
    }
});
test('ignore webhooks, edits, bot instructions, custom posts, and already formatted text', () => {
    for (const extra of [{type:'system_add_to_channel'}, {type:'custom_ghost'}, {delete_at:12},
        {edit_at:33}, {props:{from_webhook:'true'}}, {props:{ghostco_root:'a'}}]) {
        assert.equal(format('!approve 123',extra),'!approve 123');
    }
    assert.equal(format('!review 2',{},'another plugin'), 'another plugin');
    for (const message of ['!other','利用料は !usage','`!usage`','> !usage','```\n!usage\n```','申請\n!approve abcd']) {
        assert.equal(format(message),message);
    }
});

test('registered room forms keep original casing and Japanese spaces', () => {
    const hook = vm.runInNewContext(source + "\nformatGhostCommand");
    const formatFor = (text, type) => {
        const post = {channel_id:'c', message:text};
        const store = {getState:() => ({entities:{channels:{channels:{c:{type}}}}})};
        return hook(post, text, store);
    };
    for (const type of ['P','G']) {
        for (const token of ['!STATUS','!stop','!HELP','!Resume','!Members','!PAUSE']) {
            assert.equal(formatFor(token,type),'**'+token+'**');
        }
        for (const token of ['!team', '!deV', '!Research','!QA']) {
            assert.equal(formatFor(token+'　修正',type),'**'+token+'**　修正');
        }
        for (const text of ['!APPROVE abcdef12','!DEBUG','!STOP extra','!HELP\n!stop','!USAGE']) {
            assert.equal(formatFor(text,type),text);
        }
    }
    for (const type of ['D','O',undefined]) {
        assert.equal(formatFor('!Dev テスト',type),'!Dev テスト');
        assert.equal(formatFor('!STATUS',type),'!STATUS');
    }
});
