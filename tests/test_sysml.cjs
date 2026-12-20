const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const file = path.join(__dirname, '../src/ghostco/browser/sysml.js');
const context = vm.createContext({}, {codeGeneration: {strings: false, wasm: false}});
const convert = vm.runInContext('(function(){ "use strict";\n' +
    fs.readFileSync(file, 'utf8') + '\nreturn sysmlToMermaid; })()', context, {timeout: 1000});

test('sample, forward references, types and containment', () => {
    const source = "package '温室 制御' { part def Sensor; part def Controller; " +
        "part greenhouse { part sensor : Sensor; part controller : Controller; " +
        "connect sensor to controller; } }";
    assert.equal(convert(source), [
        'flowchart TB',
        '  subgraph gn1 ["package 温室 制御"]',
        '    n2["part def Sensor"]',
        '    n3["part def Controller"]',
        '    subgraph gn4 ["part greenhouse"]',
        '      n4["greenhouse"]',
        '      n5["part sensor : Sensor"]',
        '      n6["part controller : Controller"]',
        '    end',
        '  end',
        '  n5 --- n6',
    ].join('\n'));
    assert.equal(convert(source), convert(source));
    assert.deepEqual(Object.keys(context), []);
});
test('nested references resolve locally even with repeated leaf names', () => {
    const result = convert('port def Signal; part def 装置 { connect a.p to b.p; ' +
        'part a { port p : Signal; attribute 温度 : Real; } part b { port p; } }');
    assert.match(result, /n4 --- n7$/);
    assert.match(result, /attribute 温度 : Real/);
});
test('quoted paths, generated IDs and prototype names', () => {
    const result = convert("part 'end' { part __proto__; } part constructor; connect 'end'.__proto__ to constructor;");
    assert.match(result, /n2 --- n3$/);
});
test('limits inclusive', () => {
    assert.ok(convert('part a;'.padEnd(16384)).startsWith('flowchart '));
    assert.match(convert(Array.from({length:128}, (_,i) => 'part p'+i+';').join('')), /n128\[/);
});
const bad = [
    null, '', '   ', 'part;', 'part def;', 'part a', 'part a : ;', 'part a {};',
    'package P {}', 'package P { part x;', 'part a; }', 'part x; part x;', "part x; part 'x';",
    'part a { package P { part x; } }', 'part a; part b : a;', 'port def T; part x : T;',
    'part a; connect a to b;', 'part a; connect a to a;', 'part a; part b; connect a to b; connect b to a;',
    'part a {part p;} part b {part p;} connect p to b.p;', 'part a; connect a..p to a;',
    'part def A; part b; connect A to b;', 'attribute x; part b; connect x to b;',
    'part a; %%{init: {}}%%', 'part a; click a "https://bad"', 'style a fill:red',
    "part '<img>';", "part 'a#34;b';", "part 'a\nb';", "part 'a\"]';", 'part a\u202eb;',
    'part a[2];', 'part a; // comment', 'part a; import x::*;', 'part ' + 'x'.repeat(65) + ';',
    'part a;'.padEnd(16385), 'part a {'.repeat(13)+'}'.repeat(13),
    Array.from({length:129}, (_,i) => 'part p'+i+';').join(''),
    'part a; part b;' + 'connect a to b;'.repeat(129),
];
bad.forEach((source, i) => test('reject #' + (i + 1), () => {
    assert.throws(() => convert(source), error => error.name === 'Error' && /[ぁ-んァ-ヶ一-龠]/.test(error.message));
}));
