const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const filename = path.basename(__dirname) === 'tests'
    ? path.join(__dirname, '../src/ghostco/browser/skills.js')
    : path.join(__dirname, 'skills.js');
const ghostSkills = vm.runInNewContext(
    fs.readFileSync(filename, 'utf8') + '\nghostSkills', {}, {filename, timeout: 1000});
const {all, search, find} = ghostSkills();
const en = ghostSkills('en');
const ids = results => Array.from(results, item => item.id);

test('掲載項目と識別子、出典、下書きの制約', () => {
    assert.ok(all.length >= 8 && all.length <= 12);
    assert.equal(new Set(ids(all)).size, all.length);
    for (const item of all) {
        assert.equal(find(item.id), item);
        assert.match(item.id, /^[a-z]+(?:-[a-z]+)*$/);
        assert.ok(item.title && item.brief && Number.isInteger(item.version) && item.version > 0);
        assert.match(item.source, /^docs\/(office|workflow)\.md$/);
        assert.ok(item.instructions.length <= 300);
        assert.match(item.instructions, /[ぁ-ん]/);
        assert.doesNotMatch(item.instructions.normalize('NFKC'), /[@!0-9\x60]|https?:|自動実行|外部送信|承認番号/);
    }
    assert.equal(find('missing'), null);
    assert.equal(find(), null);
});

test('役割未指定と全員宛てを区別する', () => {
    assert.deepEqual(ids(search()), ids(all));
    assert.deepEqual(ids(search('　', '')), ids(all));
    for (const role of ['all', 'research', 'dev', 'qa']) {
        const group = search('', role);
        assert.ok(group.length);
        assert.deepEqual(ids(group), ids(all.filter(item => item.role === role)));
    }
    assert.equal(search('', 'unknown').length, 0);
});

test('名前、説明、本文、役割の複合検索と表記ゆれ', () => {
    assert.deepEqual(ids(search('ﾀｲﾑｱｳﾄ　待機時間 処理名', 'ＤＥＶ')), ['timeout']);
    assert.deepEqual(ids(search('たいむあうと 開発')), ['timeout']);
    assert.deepEqual(ids(search('ｇｉｔ ＨＥＡＤ', 'QA')), ['baseline']);
    assert.deepEqual(ids(search('みんな')), ids(search('', 'all')));
    assert.equal(search('タイムアウト', 'research').length, 0);
    assert.equal(search('[').length, 0);
});

test('調査は登録資料、開発は全工程、単独QAは基準版に限定する', () => {
    for (const item of all) {
        if (item.role === 'qa') {
            assert.match(item.instructions, /現在のGit基準版.*読み取り専用.*登録済み/);
            assert.doesNotMatch(item.instructions, /【/);
        } else {
            assert.match(item.instructions, /【.+】.*登録資料/);
            if (item.role === 'research') assert.doesNotMatch(item.instructions, /修正|検査/);
            else assert.match(item.instructions, /専用コピー.*修正.*登録検査/);
        }
    }
});

test('English and Japanese share stable metadata and the default stays Japanese', () => {
    assert.equal(all.length, 9);
    assert.deepEqual(ghostSkills('ja').all, all);
    assert.deepEqual(ids(en.all), ids(all));
    assert.ok(Object.isFrozen(en.all));
    for (const item of en.all) {
        assert.ok(Object.isFrozen(item));
        assert.equal(en.find(item.id), item);
        const original = find(item.id);
        for (const key of ['role', 'source', 'version']) assert.equal(item[key], original[key]);
        for (const key of ['title', 'brief', 'instructions']) assert.match(item[key], /^[ -~]+$/);
        assert.ok(item.instructions.length <= 300);
        assert.doesNotMatch(item.instructions, /[@!0-9\x60]|https?:|auto[- ]?run|external send|approval number/i);
        const slots = item.instructions.match(/\[[a-z ]+\]/gi) ?? [];
        assert.equal(slots.length, (original.instructions.match(/【[^】]+】/g) ?? []).length);
    }
    assert.equal(en.find('missing'), null);
});

test('English search combines roles, keywords, fields and normalized terms', () => {
    assert.deepEqual(ids(en.search()), ids(all));
    assert.deepEqual(ids(en.search('whole team')), ids(search('', 'all')));
    assert.deepEqual(ids(en.search('developer')), ids(search('', 'dev')));
    assert.deepEqual(ids(en.search('researcher')), ids(search('', 'research')));
    assert.deepEqual(ids(en.search('quality assurance')), ['baseline']);
    assert.deepEqual(ids(en.search('ＴＩＭＥＯＵＴ wait operation name', 'ＤＥＶ')), ['timeout']);
    assert.deepEqual(ids(en.search('git HEAD', 'QA')), ['baseline']);
    assert.equal(en.search('timeout', 'research').length, 0);
    assert.equal(en.search('', 'unknown').length, 0);
});

test('English drafts preserve scope, evidence and QA requirements', () => {
    for (const {role, instructions} of en.all) {
        if (role === 'qa') {
            assert.match(instructions, /required registered checks.*read-only copy.*current Git baseline/);
            assert.doesNotMatch(instructions, /\[/);
        } else {
            assert.match(instructions, /registered documents/);
            if (role === 'research') assert.doesNotMatch(instructions, /fix|registered checks|dedicated copy/i);
            else assert.match(instructions, /dedicated copy.*registered checks/);
            if (role === 'dev') assert.match(instructions, /QA/);
        }
    }
    assert.match(en.find('message').instructions, /change only the message.*preserve the existing behavior/);
    assert.match(en.find('reproduction').instructions, /undocumented steps as unknown/);
});
