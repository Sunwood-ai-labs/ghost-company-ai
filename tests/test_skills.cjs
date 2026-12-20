const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const filename = path.join(__dirname, '../src/ghostco/browser/skills.js');
const {all, search, find} = vm.runInNewContext(
    fs.readFileSync(filename, 'utf8') + '\nghostSkills()', {}, {filename, timeout: 1000});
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
