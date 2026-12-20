const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function source(file) {
    const installed = path.resolve(__dirname, '../src/ghostco/browser', file);
    return fs.readFileSync(installed, 'utf8');
}
const {ghostPlans, ghostAgenda} = vm.runInNewContext(
    source('agenda.js') + '\n' + source('plans.js') + '\n({ghostPlans, ghostAgenda})');
const uid = 'a'.repeat(26);
const other = 'b'.repeat(26);
const draft = Object.freeze({
    id: '0123456789abcdef', title: '打合せ', kind: 'task', role: 'all',
    start: '2026-12-20T09:00', end: '2026-12-20T10:00',
    allDay: false, repeat: 'none', note: '', deleted: false, revision: 0,
});
const stored = {...draft, revision: 1};
const row = (plan = stored) => ({
    user_id: uid, category: 'ghostco_plan', name: plan.id, value: JSON.stringify(plan),
});
function setup(rows = []) {
    const state = {rows, user: uid, reads: [], writes: []};
    const client = {
        async getUserPreferences(id) {
            state.reads.push(id);
            state.onRead?.();
            return state.rows;
        },
        async savePreferences(id, values) {
            state.writes.push([id, values]);
            state.rows = state.rows.filter(r => r.name !== values[0].name).concat(values);
            state.onWrite?.();
        },
    };
    state.api = ghostPlans(client, uid, () => state.user, ghostAgenda().validate);
    return state;
}
test('load filters preferences, save reads before and after each single-row write', async () => {
    const s = setup([{user_id: uid, category: 'other', name: 'x', value: 'ignored'}]);
    assert.equal((await s.api.load()).length, 0);
    const plan = await s.api.save(draft);
    assert.deepEqual({...plan}, stored);
    assert.deepEqual(structuredClone(s.writes), [[uid, [row()]]]);
    assert.deepEqual(s.reads, [uid, uid, uid]);
    const removed = await s.api.save({...plan, deleted: true});
    assert.deepEqual({...removed}, {...stored, deleted: true, revision: 2});
    assert.deepEqual(structuredClone(await s.api.load()), [{...removed}]);
    assert.equal((await s.api.save({...removed, deleted: false})).revision, 3);
});
test('invalid drafts, missing edits, duplicate creates and stale edits never write', async () => {
    const s = setup([row()]);
    for (const value of [null, [], draft, {...stored, revision: 2}, {...stored, title: ''},
        {...stored, start: 'x'}, {...stored, user_id: other}, {...stored, extra: 'secret'},
        {...stored, revision: '1'}, {...stored, revision: Number.MAX_SAFE_INTEGER},
        {...stored, revision: -1}, {...stored, id: 'f'.repeat(16)}]) {
        await assert.rejects(s.api.save(value));
    }
    assert.equal(s.writes.length, 0);
});
test('malformed or ambiguous preference sets fail closed', async () => {
    for (const rows of [null, {}, [null], [row(), row()], [{...row(), name: 'wrong'}],
        [{...row(), user_id: other}], [{...row(), value: 'secret'}], [row(draft)],
        [row({...stored, extra: 'secret'})]]) {
        const s = setup(rows);
        await assert.rejects(s.api.load(), e => !e.message.includes('secret'));
        await assert.rejects(s.api.save(stored));
        assert.equal(s.writes.length, 0);
    }
});
test('100 includes tombstones, permits edits at capacity and rejects overflow', async () => {
    const rows = Array.from({length: 99}, (_, i) =>
        row({...stored, id: i.toString(16).padStart(16, '0'), deleted: true}));
    const s = setup(rows);
    await s.api.save(draft);
    await assert.rejects(s.api.save({...draft, id: 'f'.repeat(16)}));
    await s.api.save(stored);
    assert.equal(s.writes.length, 2);
    s.rows.push(row({...stored, id: 'e'.repeat(16)}));
    await assert.rejects(s.api.load());
    await assert.rejects(s.api.save({...stored, revision: 2}));
});
test('reject invalid IDs and identity switches before or during I/O', async () => {
    for (const id of [null, 'A'.repeat(26), 'a'.repeat(25), uid + '0']) {
        assert.throws(() => ghostPlans({}, id, () => id, ghostAgenda().validate));
    }
    const s = setup();
    s.user = other;
    await assert.rejects(s.api.load());
    await assert.rejects(s.api.save(draft));
    assert.equal(s.reads.length, 0);
    s.user = uid;
    s.onRead = () => { s.user = other; };
    await assert.rejects(s.api.save(draft));
    assert.equal(s.writes.length, 0);
    s.user = uid;
    s.onRead = null;
    s.onWrite = () => { s.user = other; };
    await assert.rejects(s.api.save(draft));
    assert.equal(s.reads.length, 2);
});
test('double click rejected, input captured before await, lock released on failure', async () => {
    const s = setup();
    const input = {...draft};
    const first = s.api.save(input);
    input.title = 'changed';
    await assert.rejects(s.api.save(draft));
    assert.equal((await first).title, draft.title);
    assert.equal(s.writes.length, 1);
    await assert.rejects(s.api.save(draft));
    assert.equal((await s.api.save(stored)).revision, 2);
});
test('failed reads and writes are sanitized and never automatically retried', async () => {
    for (const phase of ['before', 'write', 'after']) {
        const s = setup();
        const fail = () => { throw Error('secret'); };
        if (phase === 'before') s.onRead = fail;
        if (phase === 'write') s.onWrite = fail;
        if (phase === 'after') s.onWrite = () => { s.onRead = fail; };
        await assert.rejects(s.api.save(draft), e => !e.message.includes('secret'));
        assert.equal(s.writes.length, phase === 'before' ? 0 : 1);
    }
});
test('readback must match the whole plan including same-revision edits', async () => {
    for (const rows of [[], [row({...stored, note: 'race'})], [row({...stored, revision: 2})]]) {
        const s = setup();
        s.onWrite = () => { s.rows = rows; };
        await assert.rejects(s.api.save(draft));
        assert.equal(s.writes.length, 1);
    }
});
