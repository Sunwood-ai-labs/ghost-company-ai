const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const filename = path.resolve(__dirname, '../src/ghostco/browser/agenda.js');
const source = fs.readFileSync(filename, 'utf8');
const load = (DateClass = Date) => vm.runInNewContext(source + '\nghostAgenda()', {Date: DateClass}, {filename});
const {validate, occurrences, grid, shift} = load();
const base = Object.freeze({
    id: '0123456789abcdef', title: '調査', kind: 'task', role: 'all',
    start: '2024-02-28T23:00', end: '2024-02-29T01:00', allDay: false,
    repeat: 'none', note: '', deleted: false, revision: 1,
});

test('月曜始まりの42日と閏年・世紀・年越し', () => {
    const days = grid('2024-02-29');
    assert.equal(days.length, 42);
    assert.equal(days[0], '2024-01-29');
    assert.equal(days[41], '2024-03-10');
    assert.equal(grid('2024-01-15')[0], '2024-01-01');
    assert.equal(grid('2024-09-01')[0], '2024-08-26');
    assert.equal(shift('2000-03-01', -1), '2000-02-29');
    assert.equal(shift('2100-02-28', 1), '2100-03-01');
    assert.equal(shift('2023-12-31', 1), '2024-01-01');
    assert.throws(() => grid('1900-02-29'));
    assert.throws(() => shift('2024-01-01', 1.5));
});

test('日本時間の午前0時に日付が変わる', () => {
    const at = iso => load(class extends Date { static now() { return Date.parse(iso); } }).today();
    assert.equal(at('2024-02-28T14:59:59Z'), '2024-02-28');
    assert.equal(at('2024-02-28T15:00:00Z'), '2024-02-29');
});

test('コピーには指定項目だけを残し、既存の予定と配列を変えない', () => {
    const input = Object.freeze({...base, extra: '無視', repeat: 'daily'});
    const copy = validate(input);
    assert.deepEqual({...copy}, {...base, repeat: 'daily'});
    const rows = occurrences(Object.freeze([input]), '2024-02-29', '2024-03-01');
    assert.deepEqual(Array.from(rows, r => r.start), [base.start, '2024-02-29T23:00']);
    assert.equal(rows[1].end, '2024-03-01T01:00');
    rows[0].title = '変更';
    assert.equal(rows[1].title, input.title);
    assert.equal(input.start, base.start);
    assert.ok(!('extra' in rows[0]));
});

test('終日は終了排他で削除済みを除き、開始順に並ぶ', () => {
    const full = {...base, start: '2024-02-29T00:00', end: '2024-03-01T00:00', allDay: true};
    const plans = [full, {...base, deleted: true}, base];
    assert.deepEqual(Array.from(occurrences(plans, '2024-02-29', '2024-03-01'), r => r.start), [base.start, full.start]);
    assert.equal(occurrences([full], '2024-02-28', '2024-02-29').length, 0);
    assert.equal(occurrences([full], '2024-03-01', '2024-03-02').length, 0);
});

test('毎週の跨ぎと初回より前の期間', () => {
    const weekly = {...base, repeat: 'weekly'};
    assert.equal(occurrences([weekly], '2024-02-01', '2024-02-28').length, 0);
    const rows = occurrences([weekly], '2024-03-07', '2024-03-15');
    assert.deepEqual(Array.from(rows, r => r.start), ['2024-03-06T23:00', '2024-03-13T23:00']);
});

test('1900年開始の毎日予定から最大367日と前日分を抽出', () => {
    const daily = {...base, start: '1900-01-01T01:00', end: '1900-01-02T01:00', repeat: 'daily'};
    const from = '2099-01-01';
    const rows = occurrences([daily], from, shift(from, 367));
    assert.equal(rows.length, 368);
    assert.equal(rows[0].start, '2098-12-31T01:00');
    assert.equal(rows[367].start, '2100-01-02T01:00');
    assert.throws(() => occurrences([], from, shift(from, 368)));
    assert.throws(() => occurrences([], from, from));
    assert.throws(() => occurrences([], from, '2098-01-01'));
    assert.equal(occurrences(Array(100).fill(base), '2024-02-28', '2024-02-29').length, 100);
    assert.throws(() => occurrences(Array(101).fill(base), from, shift(from, 1)));
});

test('入力の型・長さ・日付・重複を検査する', () => {
    validate({...base, title: '猫'.repeat(80), note: '🐈'.repeat(1500)});
    validate({...base, repeat: 'weekly', end: '2024-03-06T23:00'});
    const invalid = [
        {id: '0123456789ABCDEF'}, {id: '0'}, {title: ' '}, {title: 'あ'.repeat(81)},
        {note: '🐈'.repeat(1501)}, {note: null}, {kind: 'event'}, {role: 'admin'},
        {repeat: 'monthly'}, {allDay: 1}, {deleted: 0}, {revision: 0}, {revision: 1.2},
        {start: '1899-12-31T00:00'}, {end: '2101-01-01T00:00'}, {start: '2024-02-28T24:00'},
        {end: '2024-02-30T01:00'}, {end: base.start}, {end: '2024-02-28T22:00'},
        {end: base.end + 'Z'}, {start: '2024-2-28T20:00'}, {allDay: true},
        {repeat: 'daily', end: '2024-02-29T23:01'}, {repeat: 'weekly', end: '2024-03-06T23:01'},
    ];
    for (const patch of invalid) assert.throws(() => validate({...base, ...patch}), /[ぁ-んァ-ン一-龯]/);
});
