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
        '!profile', '!check', '!ask', '!consult', '!ghost', '!status', '!stop',
        '!pause', '!resume', '!members', '!help', '!team', '!dev', '!research', '!qa',
        '!models', '!desk', '!repo', '!tools', '!identity', '!memory', '!rule', '!skill', '!usage',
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
test('commands include their selectable arguments and leave trailing whitespace outside', () => {
    for (const message of ['!usage', '!review 2', '!approve XXXXXXXX', '!models set single local',
        '!ask\t最初の行は？', '!ask [1] このページで学べることは？', '!ask [12] Who is this for?', '!adopt R-0001-0002', '!skill show Dev lint_ok', '!dev ' + '調査。'.repeat(220)]) {
        assert.equal(format(message), '**' + message + '**');
        assert.equal(format(message+'  '), '**' + message + '**  ');
        assert.equal(format(message, {}, format(message)), format(message));
    }
});
test('never turn Markdown, a mention or a URL into a command decoration', () => {
    for (const message of ['!dev  先頭に `|` を挿入', '!ask\t@takumi help', '!ask https://example.org',
        '!ask [topic](url)', '!ask [1] [link](url)', '!ask [2] @all', '!ask [1] **bold**', '!dev **review**', '!dev <b>']) {
        const token = ghostCommand(message);
        assert.equal(format(message),'**' + token + '**' + message.slice(token.length));
    }
});

const hint = (message, options={}) => {
    const e = {channels:{channels:{dm:{type:'D',name:'bot__me'}}},
        users:{currentUserId:'me',profiles:{bot:{is_bot:true}}}};
    const post = {message, user_id:'bot', channel_id:'dm', root_id:'thread',
        props:{ghostco_hints:'1'}, ...options};
    return vm.runInNewContext(source+'\nformatGhostCommand')(post,message,{getState:()=>({entities:e})});
};
test('show examples in Rin replies without marking explanatory prose or making a vote clickable', () => {
    assert.equal(hint('保存しました。\n!models で全員の設定を確認できます。'),
        '保存しました。\n**!models** で全員の設定を確認できます。');
    assert.equal(hint('Send !models set dev engineering to switch. See !usage.'),
        'Send **!models set dev engineering** to switch. See **!usage**.');
    const props = {ghostco_kind:'approval',ghostco_reader:'me'};
    assert.equal(hint('実行を確認\n!approve aaaaaa12\n!reject aaaaaa12',{props}),
        '実行を確認\n**!approve aaaaaa12**\n**!reject aaaaaa12**');
    assert.equal(hint('採用　!adopt R-00AB-0123\n続きは !review 2',{props:{...props,ghostco_kind:'review'}}),
        '採用　**!adopt R-00AB-0123**\n続きは **!review 2**');
    assert.equal(hint('!profile work|personal|public　選択\n!status　状況　!stop　停止'),
        '**!profile work|personal|public**　選択\n**!status**　状況　**!stop**　停止');
});
test('no hints in unmarked bot prose, untrusted origins, fenced examples or edited posts', () => {
    const text='手順は !models です。';
    for (const props of [{}, {ghostco_hints:'1',from_webhook:'true'}, {ghostco_kind:'answer',ghostco_reader:'me'},
        {ghostco_kind:'review',ghostco_reader:'other'}]) assert.equal(hint(text,{props}), text);
    for (const extra of [{user_id:'other'},{edit_at:1},{type:'custom_other'},{channel_id:'other'}])
        assert.equal(hint(text,extra),text);
    for (const message of ['`!usage`', '```\n!review 1\n```', '> !models', 'text!stop', '！usage', '!usage2', '!usage-more'])
        assert.equal(hint(message),message);
});

test('ignore webhooks, edits, bot instructions, custom posts, and already formatted text', () => {
    for (const extra of [{type:'system_add_to_channel'}, {type:'custom_ghost'}, {delete_at:12},
        {edit_at:33}, {props:{from_webhook:'true'}}, {props:{ghostco_root:'a'}}]) {
        assert.equal(format('!approve 123',extra),'!approve 123');
    }
    assert.equal(format('!review 2',{},'another plugin'), 'another plugin');
    for (const message of ['!other','利用料は !usage-extra','`!usage`','> !usage','```\n!usage\n```','申請\n!approve abcd']) {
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
            assert.equal(formatFor(token+'　修正',type),'**'+token+'　修正**');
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

test('private bot hints can have a room origin but still require a matching reader and bot DM', () => {
    const props={ghostco_root:'parent',ghostco_room:'o',ghostco_kind:'approval',ghostco_reader:'me'};
    const text='実行条件を確認してください。\n!approve 1234abde\n!reject 1234abde';
    assert.equal(hint(text,{props}), '実行条件を確認してください。\n**!approve 1234abde**\n**!reject 1234abde**');
    assert.equal(hint(text,{props:{...props,ghostco_reader:'guest'}}),text);
    assert.equal(hint(text,{props,channel_id:'room'}),text);
    assert.equal(hint(text,{props,user_id:'guest'}),text);
});
test('an example shared by a colleague is styled without including the surrounding sentence', () => {
    assert.equal(format('一覧は !members で確認'), '一覧は **!members** で確認');
    assert.equal(format('See !review 2 for the difference.'),'See **!review 2** for the difference.');
    for (const text of ['> !members', '手順は `!usage`', 'explain\n!help', 'https://example.org/!help', 'a!usage', '```\n!models\n```'])
        assert.equal(format(text),text);
});

test('the fixed case header in the private thread shows both controls, even for earlier posts', () => {
    const options={root_id:'',props:{}};
    const header='案件 G-34A7-52FA　修正と検査　リン（受付）\nこの投稿の「返信」を開き、承認・拒否を送ってください。\n';
    const tail='!status で確認　!stop で停止';
    for (const title of [header, header.replace('修正と検査','調査'), header.replace('修正と検査　リン','基準版の検査　れいな')]) {
        assert.equal(hint(title+tail,options),title+'**!status** で確認　**!stop** で停止');
    }
    for (const text of [tail,header+'!approve 12345678',header+tail+'\n!usage',header.replace('リン','!approve')+tail]) {
        assert.equal(hint(text,options),text);
    }
    for (const extra of [{root_id:'thread'},{edit_at:1},{props:{from_webhook:'true'}},
        {channel_id:'other'},{user_id:'other'},{props:{ghostco_kind:'answer',ghostco_reader:'me'}}]) {
        assert.equal(hint(header+tail,{...options,...extra}),header+tail);
    }
});

test('indented code is left alone by the format hook, including hints in bot instructions', () => {
    for (const text of ['    !usage', '\t!review 2', '   \t!usage', '     See !review 2 first']) {
        assert.equal(format(text), text);
        assert.equal(hint(text), text);
        assert.equal(hint('Example\n\n'+text), 'Example\n\n'+text);
    }
    assert.equal(format('See !review 2'), 'See **!review 2**');
    assert.equal(format('!ask\t動作を確認'), '**!ask\t動作を確認**');
});

test("emphasize the verified original summary and preserve exact vote lines", () => {
    const props = {ghostco_kind:"approval",ghostco_reader:"me",ghostco_drive:"refs"};
    const head="承認待ち　Dev · タクミ　修正案を作成（第1版）";
    const rest="\n案件 G-A1B2-C3D4　作業コピーだけを変更します。\n!approve aabbccdd\n!reject aabbccdd";
    assert.equal(hint(head+rest,{props}),"**"+head+"**"+rest.replaceAll(/![a-z]+ [a-f0-9]{8}/g,"**$&**"));
    const outcome="採用を記録しました。元の作業先には未反映です。";
    const details="\n案件 G-A1B2-C3D4　提出版 Pabc12345…";
    assert.equal(hint(outcome+details,{props:{...props,ghostco_kind:"decision"}}),
        "**"+outcome+"**"+details);
    for (const change of [{edit_at:1},{user_id:"me"},{root_id:""},
            {props:{...props,ghostco_reader:"other"}},{props:{...props,from_webhook:"true"}}]) {
        assert.equal(hint(head+rest,{props,...change}),head+rest);
    }
});

test("case controls are highlighted after the optional subject and assignment", () => {
    const options={root_id:"",props:{}};
    const details="案件 G-34A7-52FA　種別 修正と検査　リン（受付）\nこの投稿の「返信」を開き、承認・拒否を送ってください。\n";
    const tail="!status で確認　!stop で停止";
    for (const subject of ["", "件名　登録資料でログインの待機時間\n", "件名　login timeout\n"]) {
        const text=subject+details+tail;
        assert.equal(hint(text,options),subject+details+"**!status** で確認　**!stop** で停止");
        for (const extra of [{edit_at:1},{user_id:"other"},{props:{from_webhook:"true"}}])
            assert.equal(hint(text,{...options,...extra}),text);
    }
    for (const subject of ["!usage","@all", "x".repeat(27), "name\n!stop", "漢".repeat(25), "https://example.org", "**title**"]) {
        const text="件名　"+subject+"\n"+details+tail;
        assert.equal(hint(text,options),text);
    }
});

test("emphasize both the original review heading and the verified case and change count", () => {
    const props={ghostco_kind:"review",ghostco_reader:"me",ghostco_drive:"refs"};
    const head="変更と検査　1/2　QA 合格・未反映";
    const details="\n提出版 Pabc12345…\n次のページは !review 2。判断方法は最終ページにあります。";
    for (const suffix of ["","　変更ファイル 2件","　案件 G-72D3-042B","　案件 G-72D3-042B　変更ファイル 2件"]) {
        assert.equal(hint(head+suffix+details,{props}),"**"+head+suffix+"**"+details.replace("!review 2","**!review 2**"));
        const text=head+suffix+details;
        assert.equal(hint(text,{props:{...props,ghostco_reader:"other"}}),text);
    }
    for (const suffix of ["　案件 G-0000", "　変更ファイル 0件", "　変更ファイル -1件", "　案件 G-72D3-042B　**extra**", "　変更ファイル 2件　採用"]) {
        const label=head+suffix;
        assert.equal(hint(label,{props}),label);
    }
});

test("receipt headings keep the version together and never inherit command styling", () => {
    const title = "承認待ち　Dev · タクミ　修正案を作成（第1版）";
    const span = textContent => {
        const classes = new Set();
        return {textContent, classes, closest:()=>null, querySelector:()=>null,
            classList:{add:name=>classes.add(name),remove:name=>classes.delete(name)}};
    };
    const heading = span(title), vote = span("!approve 12345678"), other = span(title);
    const body = {id:"rhsPostMessageText_reply", querySelectorAll:()=>[heading, vote, other]};
    let cleanup, sync;
    const React = {
        useRef:()=>({current:{parentElement:{querySelector:()=>body}}}),
        useLayoutEffect:fn=>{cleanup=fn();}, createElement:()=>null,
    };
    class MutationObserver {
        constructor(callback){sync=callback;}
        observe(){}
        disconnect(){}
    }
    const mark = vm.runInNewContext(source+"\nGhostCommandMarker", {window:{React}, MutationObserver});
    mark({postId:"reply", tokens:[vote.textContent], privateReport:true, title});
    assert.deepEqual([...heading.classes], ["gc-receipt-title"]);
    assert.deepEqual([...vote.classes], ["gc-chat-command"]);
    assert.equal(other.classes.size,0);
    heading.textContent="Another title";
    sync();
    assert.equal(heading.classes.size,0);
    assert.equal(other.classes.size,0);
    cleanup();
    assert.equal(vote.classes.size,0);
    heading.textContent=title;
    mark({postId:"reply", tokens:[]});
    assert.equal(heading.classes.size,0);
    cleanup();
});
