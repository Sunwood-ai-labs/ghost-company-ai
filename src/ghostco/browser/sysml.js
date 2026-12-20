function sysmlToMermaid(source) {
    if (typeof source !== 'string' || source.length > 16384) {
        throw new Error('SysMLは16384文字以内の文字列で指定してください');
    }
    const tokens = [];
    const lexer = /\s+|[\p{L}_][\p{L}\p{N}_]*|'[\p{L}\p{N}_]+(?: [\p{L}\p{N}_]+)*'|[{}:;.]/uy;
    for (let offset = 0; offset < source.length;) {
        lexer.lastIndex = offset;
        const match = lexer.exec(source);
        if (!match) throw new Error((offset + 1) + '文字目に未対応の記号があります');
        offset = lexer.lastIndex;
        if (!/^\s/u.test(match[0])) tokens.push(match[0]);
    }

    let pos = 0;
    let count = 0;
    const connections = [];
    const typed = [];
    const reserved = new Set(('package part def port attribute connect to import public private protected ' +
        'in out inout abstract ref item interface action state requirement constraint enum flow ' +
        'connection bind alias end use case event perform true false null').split(' '));
    function fail(message) {
        throw new Error('SysML ' + (pos + 1) + '語目: ' + message);
    }
    function take(token) {
        if (tokens[pos] !== token) return false;
        pos++;
        return true;
    }
    function expect(token) {
        if (!take(token)) fail('「' + token + '」が必要です');
    }
    function name() {
        const token = tokens[pos];
        if (!token || !/^[\p{L}_']/u.test(token) || reserved.has(token)) fail('名前が必要です');
        const value = token.startsWith("'") ? token.slice(1, -1) : token;
        if (value.length > 64) fail('名前は64文字以内です');
        pos++;
        return value;
    }
    function path() {
        const parts = [name()];
        for (let i = 1; i < 12 && take('.'); i++) parts.push(name());
        return parts;
    }
    function scope(kind) {
        return {kind, members: new Map()};
    }
    function readMembers(parent, depth) {
        if (depth > 12) fail('入れ子は12段までです');
        for (; pos < tokens.length && tokens[pos] !== '}';) {
            if (take('connect')) {
                if (connections.length >= 128) fail('接続は128本までです');
                const left = path();
                expect('to');
                const right = path();
                expect(';');
                connections.push({parent, left, right});
                continue;
            }
            const kind = tokens[pos];
            if (!['package', 'part', 'port', 'attribute'].includes(kind)) fail('未対応の宣言です');
            pos++;
            const definition = (kind === 'part' || kind === 'port') && take('def');
            if ((definition || kind === 'package') && !['root', 'package'].includes(parent.kind)) {
                fail('定義とパッケージは最上位かパッケージ内に置いてください');
            }
            if (++count > 128) fail('宣言は128件までです');
            const key = name();
            if (parent.members.has(key)) fail('同じ階層で名前が重複しています');
            const node = {...scope(kind), key, definition, id: 'n' + count};
            parent.members.set(key, node);
            if (!definition && kind !== 'package' && take(':')) {
                node.type = name();
                typed.push({parent, node});
            }
            if (kind === 'attribute' || kind === 'port') {
                expect(';');
            } else if (kind === 'package' || tokens[pos] === '{') {
                expect('{');
                readMembers(node, depth + 1);
                expect('}');
                if (kind === 'package' && !node.members.size) fail('パッケージが空です');
            } else {
                expect(';');
            }
        }
    }

    const root = scope('root');
    readMembers(root, 0);
    if (pos !== tokens.length || !count) fail('宣言または括弧が不正です');
    for (const {parent, node} of typed) {
        const target = parent.members.get(node.type);
        if (target && (!target.definition || target.kind !== node.kind)) {
            throw new Error('同じ階層の宣言と型が一致しません');
        }
    }

    function endpoint(parent, segments) {
        let target = parent;
        for (const segment of segments) {
            target = target.members.get(segment);
            if (!target || target.definition || !['part', 'port'].includes(target.kind)) {
                throw new Error('接続先の部品またはポートを特定できません');
            }
        }
        return target.id;
    }
    const lines = ['flowchart TB'];
    function emit(parent, indent) {
        for (const node of parent.members.values()) {
            const label = node.kind + (node.definition ? ' def ' : ' ') + node.key +
                (node.type ? ' : ' + node.type : '');
            if (node.members.size) {
                lines.push(indent + 'subgraph g' + node.id + ' ["' + label + '"]');
                // A concrete endpoint keeps arrows off Mermaid cluster IDs.
                if (!node.definition && node.kind === 'part') {
                    lines.push(indent + '  ' + node.id + '["' + node.key + '"]');
                }
                emit(node, indent + '  ');
                lines.push(indent + 'end');
            } else {
                lines.push(indent + node.id + '["' + label + '"]');
            }
        }
    }
    emit(root, '  ');
    const edges = new Set();
    for (const {parent, left, right} of connections) {
        const a = endpoint(parent, left);
        const b = endpoint(parent, right);
        const pair = [a, b].sort().join(':');
        if (a === b || edges.has(pair)) throw new Error('自己接続または重複接続です');
        edges.add(pair);
        lines.push('  ' + a + ' --- ' + b);
    }
    return lines.join('\n');
}
