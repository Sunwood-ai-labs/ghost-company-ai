const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const file = path.join(__dirname, '../src/ghostco/browser/sidebar.js');
const kind = vm.runInNewContext(fs.readFileSync(file, 'utf8') + '\nghostChannelKind', {}, {filename:file});

test('purpose follows the slug or local display name, independent of access', () => {
    for (const type of ['O', 'P']) {
        for (const [name, display_name, expected] of [
            ['off-topic', 'Off-Topic', 'chat'], ['cafe', '雑談部屋', 'chat'],
            ['town-square', '全員', 'town'], ['hub', 'Ｔｏｗｎ　Ｓｑｕａｒｅ', 'town'],
            ['lab-office', '開発室', 'dev'], ['alpha-dev', '開発', 'dev'],
            ['labpublic', '全体連絡', 'news'], ['announcements', 'Notes', 'news'],
            ['device', 'Device team', 'room'], ['lab-room', '資料室', 'room'],
        ]) assert.equal(kind({type, name, display_name}), expected);
    }
});

test('departments and joint projects have distinct purposes without substring matches', () => {
    for (const type of ['O', 'P']) {
        for (const [expected, labels] of [
            ['sales', ['営業部', 'Sales Department', 'team-sales']],
            ['dev', ['開発部', 'Development', 'Software Engineering']],
            ['qa', ['品質保証部', 'Quality Assurance', 'QA', 'quality']],
            ['ops', ['運用部', 'Operations', 'team-ops']],
            ['project', ['共同案件 春', 'Joint Project', 'shared-project']],
            ['room', ['wholesale', 'presales', 'workshops', 'qatar', 'developer', 'quality-of-life', '営業部長']],
        ]) {
            for (const label of labels) {
                assert.equal(kind({type, name:'general', display_name:label}), expected, label);
                assert.equal(kind({type, name:label, display_name:'General'}), expected, label);
            }
        }
    }
});

test('no changes to avatars, unknown channel types, shared or archived indicators', () => {
    for (const item of [null, {}, {type:'D'}, {type:'G'}, {type:'X'}, {type:'P', delete_at:20},
        {type:'O', shared:true}, {type:'P', is_shared:true}, {type:'O', remote_id:'remote'}]) {
        assert.equal(kind(item && {...item, name:'off-topic'}), '');
    }
});

test('do not decorate a row with missing or inconsistent team information', () => {
    const channels = [
        {type:'P', name:'office', team_id:'one'}, {type:'O', name:'office', team_id:'two'},
        {type:'P', name:'unknown'}, {type:'O', name:'general', team_id:'one'},
    ];
    const index = vm.runInNewContext(fs.readFileSync(file, 'utf8') + '\nghostChannelIndex', {}, {filename:file});
    assert.equal(index(channels, '').size, 0);
    assert.equal(index(channels, 'other').size, 0);
    assert.equal(index(channels, 'one').size, 2);
    assert.equal(index(channels, 'two').get('office'), channels[1]);
    assert.equal(index([...channels, {...channels[0], type:'O'}], 'one').has('office'), false);
});
