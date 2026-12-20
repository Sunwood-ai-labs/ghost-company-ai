function ghostSkills(language = 'ja') {
    const english = language === 'en' ? {
        'fix-bug': [
            'Reproduce and fix a bug',
            'Describe the feature and the symptom to request an investigation, a fix and a test run.',
            'In [feature], when I [action], I get [actual result]. I expected [expected result]. Check the registered documents for reproduction steps. In a dedicated copy, fix only the code causing the bug and report the results of the registered checks.',
        ],
        'retry-fix': [
            'Revise a proposed fix',
            'Describe the remaining issue and the behavior to preserve without relying on earlier messages.',
            'In [feature], I still see [remaining issue]. Please preserve [behavior to keep]. Review the registered documents for evidence. Start from a dedicated copy of the current baseline, revise the fix and run the registered checks.',
        ],
        reproduction: [
            'Document steps to reproduce an issue',
            'Identify the conditions that trigger a symptom and flag missing information.',
            'I see [symptom] in [feature]. Use the registered documents to list prerequisites, steps in order and observed behavior. Mark undocumented steps as unknown. Do not fill in gaps.',
        ],
        requirements: [
            'Find the relevant requirements',
            'Look up expected behavior and exceptions in the registered documents.',
            'What should happen when I [action] in [feature]? Use the registered documents to describe normal behavior and exceptions separately. Cite the relevant section headings for each where available.',
        ],
        compare: [
            'Compare behavior across conditions',
            'See how settings or usage conditions affect a feature.',
            'Compare how [feature] behaves under [condition A] and [condition B] using only the registered documents. List similarities, differences and questions the documents leave open.',
        ],
        timeout: [
            'Fix a timeout',
            'Check how long the operation should wait, then fix it and send it to QA.',
            'The operation [operation name] times out under [conditions]. Check the registered documents for the intended wait conditions. In a dedicated copy, fix only that operation and send the change to QA for the registered checks.',
        ],
        validation: [
            'Fix input validation',
            'Specify which inputs to accept or reject. Include research and QA.',
            'The field [field name] should accept [allowed input] and reject [invalid input]. Confirm the rules in the registered documents. In a dedicated copy, fix the validation logic and have QA run the registered checks.',
        ],
        message: [
            'Improve an error message',
            'Explain what went wrong and what to do next, then send the wording to QA.',
            'On [screen], improve the message shown when [failure condition]. Confirm the recovery steps in the registered documents. In a dedicated copy, change only the message and preserve the existing behavior. Send the change to QA for the registered checks.',
        ],
        baseline: [
            'Test the current baseline',
            'Run checks against Git HEAD. Uncommitted changes are excluded.',
            'Run all required registered checks on a read-only copy of the current Git baseline. Identify the baseline and report the result of each check.',
        ],
    } : null;
    function skill(id, role, title, brief, instructions, source = 'docs/office.md') {
        if (english) [title, brief, instructions] = english[id];
        return Object.freeze({id, role, title, brief, instructions, source, version: 1});
    }

    const all = Object.freeze([
        skill('fix-bug', 'all', '不具合を再現条件から直す', '機能名と症状を入れて、調査から修正版の検査まで頼みます。',
            '【機能名】で【操作】をすると【実際の結果】になります。期待する動作は【期待結果】です。登録資料で再現条件を確かめ、専用コピーで原因に関わる箇所だけを修正し、登録検査の結果を教えてください。', 'docs/workflow.md'),
        skill('retry-fix', 'all', '修正案を練り直す', '前の会話に頼らず、残った問題と守りたい動作を伝えます。',
            '【対象機能】で【残っている問題】が起きます。【維持したい動作】を保ちたいです。登録資料で根拠を確認し、現在の基準版から専用コピーで修正案を作り直して、登録検査で確認してください。', 'docs/workflow.md'),
        skill('reproduction', 'research', '再現手順を整理する', '症状から、発生条件と不足している情報を調べます。',
            '【対象機能】で【症状】が起きます。登録資料から、前提条件、操作の順番、発生時の挙動を整理してください。資料に記載のない手順は補わず、不明点として残してください。'),
        skill('requirements', 'research', '仕様の根拠を探す', '期待する動作と例外を登録資料で確かめます。',
            '【機能名】で【操作】をしたときの仕様を登録資料から調べてください。通常の動作と例外を分け、それぞれの根拠になる見出しがあれば添えてください。'),
        skill('compare', 'research', '条件による違いを比べる', '設定や利用条件ごとの挙動を比較します。',
            '【対象機能】について、【条件の候補Ａ】と【条件の候補Ｂ】で何が変わるか、登録資料の範囲で比較してください。共通点、違い、資料だけでは判断できない点に分けてください。'),
        skill('timeout', 'dev', 'タイムアウトを修正する', '待機時間の根拠を調べてから修正し、QAに渡します。',
            '【処理名】が【発生条件】でタイムアウトします。登録資料で本来の待機条件を確認し、専用コピーで対象の処理だけを修正してください。修正版はQAの登録検査に回してください。'),
        skill('validation', 'dev', '入力チェックを直す', '受け付ける入力と拒否する入力を区別します。調査とQAも含みます。',
            '【入力欄】では【許可する入力の種類】を受け付け、【拒否する入力の種類】を除く想定です。登録資料で条件を調べ、専用コピーで判定を修正し、QAの登録検査で確認してください。'),
        skill('message', 'dev', 'エラー表示を改善する', '原因と次の操作が伝わる文面に直し、QAに渡します。',
            '【画面名】で【失敗条件】のときに出る案内を改善したいです。登録資料で対処手順を確認し、専用コピーで表示文だけを修正してください。処理の挙動は変えず、QAの登録検査に回してください。'),
        skill('baseline', 'qa', '基準版を検査する', '現在のGit HEADが対象です。未コミットの変更は含みません。',
            '現在のGit基準版の読み取り専用コピーで、登録済みの必須検査を行ってください。基準版と検査ごとの結果を教えてください。'),
    ]);

    const labels = english ? {all: 'everyone whole team', research: 'researcher investigation', dev: 'developer development engineering', qa: 'quality assurance testing'}
        : {all: '全員 みんな チーム team', research: '調査 リサーチ', dev: '開発', qa: '品質保証 テスト'};
    const normalize = value => String(value ?? '').normalize('NFKC').toLowerCase().trim()
        .replace(/[ァ-ヶ]/g, ch => String.fromCharCode(ch.charCodeAt(0) - 96));
    const index = all.map(item => normalize([
        item.title, item.brief, item.instructions, item.role, labels[item.role],
    ].join(' ')));

    function search(query, role) {
        const filter = normalize(role);
        const terms = normalize(query).split(/\s+/);
        return all.filter((item, i) => (!filter || item.role === filter)
            && terms.every(term => index[i].includes(term)));
    }

    return {all, search, find: id => all.find(item => item.id === id) ?? null};
}
