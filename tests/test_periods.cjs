const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const browser = path.resolve(__dirname, '../src/ghostco/browser');
const context = vm.createContext({Map});
for (const filename of [path.join(browser, 'agenda.js'),
    path.join(browser, 'periods.js')]) {
    vm.runInContext(fs.readFileSync(filename, 'utf8'), context, {filename});
}
const {range, move, counts} = context.ghostPeriods(context.ghostAgenda());
const plan = Object.freeze({
    id: '0123456789abcdef', title: '作業', kind: 'task', role: 'all',
    start: '2024-03-09T23:00', end: '2024-03-10T01:00', allDay: false,
    repeat: 'none', note: '', deleted: false, revision: 1,
});

test('日・月曜始まりの週・暦月・暦年の終了は排他', () => {
    for (const [day, mode, from, to] of [
        ['2024-02-29', 'day', '2024-02-29', '2024-03-01'],
        ['2023-01-01', 'week', '2022-12-26', '2023-01-02'],
        ['2023-01-02', 'week', '2023-01-02', '2023-01-09'],
        ['2000-02-16', 'month', '2000-02-01', '2000-03-01'],
        ['2100-12-31', 'month', '2100-12-01', '2101-01-01'],
        ['2100-12-31', 'year', '2100-01-01', '2101-01-01'],
    ]) assert.deepEqual({...range(day, mode)}, {from, to});
});

test('月末・閏日・年越し・夏時間の切替をまたぐ移動', () => {
    assert.equal(move('2024-01-31', 'month', 1), '2024-02-29');
    assert.equal(move('2100-03-31', 'month', -1), '2100-02-28');
    assert.equal(move('2024-02-29', 'year', -1), '2023-02-28');
    assert.equal(move('2023-12-08', 'month', 1), '2024-01-08');
    assert.equal(move('2024-03-10', 'day', 1), '2024-03-11');
    assert.equal(move('2024-11-04', 'week', -1), '2024-10-28');
});

test('移動だけを許容範囲内に丸める', () => {
    for (const mode of ['day', 'week', 'month', 'year']) {
        assert.equal(move('1900-01-01', mode, -1), '1900-01-01');
        assert.equal(move('2100-12-31', mode, 1), '2100-12-31');
    }
    assert.equal(move('1900-01-03', 'week', -1), '1900-01-01');
    assert.equal(move('2100-12-10', 'month', 1), '2100-12-31');
    assert.throws(() => range('1900-02-29', 'month'));
    assert.throws(() => range('2024-03-01', 'quarter'));
    assert.throws(() => move('2024-03-01', 'day', 0));
});

test('前日からの継続・複数日の終日・削除済み・境界・空白日', () => {
    const result = counts([
        plan, {...plan, deleted: true},
        {...plan, end: '2024-03-10T00:00'},
        {...plan, allDay: true, start: '2024-03-10T00:00', end: '2024-03-12T00:00'},
        {...plan, start: '2024-03-13T00:00', end: '2024-03-13T08:00'},
    ], '2024-03-10', '2024-03-13');
    assert.ok(result instanceof Map);
    assert.deepEqual([...result], [['2024-03-10', 2], ['2024-03-11', 1], ['2024-03-12', 0]]);
    assert.deepEqual([...counts([], '2024-02-29', '2024-03-01')], [['2024-02-29', 0]]);
});

test('週次の継続と開始、日次の別々の開催を数える', () => {
    const result = counts([{...plan, repeat: 'weekly'}, {...plan, repeat: 'daily'}],
        '2024-03-17', '2024-03-25');
    assert.deepEqual([...result.values()], [3, 2, 2, 2, 2, 2, 3, 3]);
});

test('100件・367日を全日集計し、上限超過はagendaの検証に従う', () => {
    const plans = Array.from({length: 100}, (_, i) => ({
        ...plan, id: i.toString(16).padStart(16, '0'), repeat: 'daily',
    }));
    const result = counts(plans, '2024-03-10', '2025-03-12');
    assert.equal(result.size, 367);
    assert.ok([...result.values()].every(n => n === 200));
    assert.throws(() => counts([...plans, plan], '2024-03-10', '2024-03-11'), /100/);
    assert.throws(() => counts([], '2024-03-10', '2025-03-13'), /367/);
});
