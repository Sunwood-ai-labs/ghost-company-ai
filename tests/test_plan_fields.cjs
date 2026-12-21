const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function source(file) {
    return fs.readFileSync(path.resolve(__dirname, '../src/ghostco/browser', file), 'utf8');
}
const {ghostAgenda, ghostPlans, ghostPlanFields} = vm.runInNewContext(
    ['agenda.js', 'plans.js', 'plan-fields.js'].map(source).join('\n') +
    '\n({ghostAgenda, ghostPlans, ghostPlanFields})');
const agenda = ghostAgenda();
const {create, read, move, draft, formFields, shiftStart, endChanged} = ghostPlanFields(agenda);
const id = '0123456789abcdef';
const form = Object.freeze({
    title: '打ち合わせ', kind: 'goal', role: 'qa', startDate: '2024-02-28', endDate: '2024-02-29',
    startTime: '23:30', endTime: '01:00', allDay: false, repeat: 'weekly', note: '非公開 @here',
});
const previous = Object.freeze({
    id, title: '元の件名', kind: 'task', role: 'all', start: '2024-02-28T09:00',
    end: '2024-02-28T10:00', allDay: false, repeat: 'none', note: '', deleted: false, revision: 4,
});

test('新規フォームは空欄で始まり、初回保存で版番号が1になる', async () => {
    const blank = Object.freeze(create(id, '2024-02-28'));
    assert.deepEqual({...blank}, {...previous, title: '', revision: 0});
    const plan = read(blank, form);
    assert.equal(plan.revision, 0);
    const uid = 'a'.repeat(26);
    let rows = [];
    const client = {
        async getUserPreferences() { return rows; },
        async savePreferences(user, data) { assert.equal(user, uid); rows = data; },
    };
    const saved = await ghostPlans(client, uid, () => uid, agenda.validate).save(plan);
    assert.deepEqual({...saved}, {...plan, revision: 1});
});

test('更新はフォームのID、削除指定、版番号を無視してJSTの時分を保つ', () => {
    const fields = Object.freeze({...form, id: 'bad', deleted: true, revision: 99});
    assert.deepEqual({...read(previous, fields)}, {
        id, title: form.title, kind: 'goal', role: 'qa', start: '2024-02-28T23:30',
        end: '2024-02-29T01:00', allDay: false, repeat: 'weekly', note: form.note,
        deleted: false, revision: 4,
    });
});

test('開始日時の変更は既存の長さを保ち、途中入力では終了を動かさない', () => {
    const multiDay = Object.freeze({...previous, start: '2024-02-28T23:30', end: '2024-03-01T01:00'});
    const fields = formFields(multiDay);
    const shifted = shiftStart(fields, {startDate: '2024-03-30'});
    assert.equal(shifted.endDate, '2024-04-01');
    assert.equal(shifted.endTime, '01:00');
    assert.equal(read(multiDay, shifted).end, '2024-04-01T01:00');
    const explicitEnd = endChanged(fields, {endDate: '2024-03-05'});
    assert.equal(shiftStart(explicitEnd, {startDate: '2024-03-30'}).endDate, '2024-03-05');

    const timeShifted = shiftStart(fields, {startTime: '22:30'});
    assert.equal(timeShifted.endDate, '2024-03-01');
    assert.equal(timeShifted.endTime, '00:00');
    assert.equal(shiftStart(fields, {startDate: '2024-02'}), null);
    assert.equal(fields.endDate, '2024-03-01');

    const allDay = Object.freeze({...multiDay, start: '2024-02-28T00:00', end: '2024-03-02T00:00', allDay: true});
    const allDayShifted = shiftStart(formFields(allDay), {startDate: '2024-03-30'});
    assert.equal(allDayShifted.endDate, '2024-04-01');
    assert.equal(read(allDay, allDayShifted).end, '2024-04-02T00:00');
});

test('終日は最終日を含め、月をまたいで翌日0時に終了', () => {
    const plan = read(previous, {...form, allDay: true, startTime: '', endTime: ''});
    assert.equal(plan.start, '2024-02-28T00:00');
    assert.equal(plan.end, '2024-03-01T00:00');
});

test('不正日付、時刻、重複する繰り返し、空欄、型違いを拒否', () => {
    for (const patch of [{endDate: '2024-02-30', allDay: true}, {startTime: '24:00'},
        {endDate: form.startDate}, {repeat: 'daily', allDay: true}, {title: ' '},
        {role: 'invalid'}, {startTime: ['09:00']}, {allDay: 'false'}]) {
        assert.throws(() => read(previous, {...form, ...patch}));
    }
});

test('日をまたぐ予定を同じ長さで移動し、範囲外と端数は拒否', () => {
    const plan = Object.freeze(read(previous, form));
    assert.deepEqual({...move(plan, 1)}, {...plan, start: '2024-02-29T23:30', end: '2024-03-01T01:00'});
    assert.deepEqual({...move(move(plan, 1), -1)}, {...plan});
    assert.throws(() => move(plan, 0.5));
    assert.throws(() => move(plan, 100000));
});

test('下書きは宛先とメモを含めず、件名と開始日時を明記', () => {
    const text = draft(Object.freeze(read(previous, form)));
    assert.ok(text.includes(form.title));
    assert.equal(draft(read(previous, form), "en"), "打ち合わせ starts on 2024-02-28 23:30 JST.");
    assert.match(text, /2024-02-28 23:30 JST/);
    assert.doesNotMatch(text, /@|非公開|qa/);
    assert.ok(draft({...previous, title: 'リリース！'}).includes('リリース！'));
});

test('制御命令、改行、メンション、URLのある件名は下書きにしない', () => {
    for (const title of ['確認 !approve 01234567', '！stop', '/join team', '次\nの行', '＠all',
        '連絡 @here', 'https://example.org', 'www.example.org', 'example.org/docs', '[案](//host)']) {
        assert.throws(() => draft({...previous, title}), title);
    }
});
