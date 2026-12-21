const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const file = path.join(__dirname, '../src/ghostco/browser/rich.js');
const loadRender = globals => vm.runInNewContext('(function(){"use strict";\n' +
  fs.readFileSync(file, 'utf8') + '\nreturn renderRichText;})()', globals,
  {contextCodeGeneration: {strings:false, wasm:false}, timeout:1000});
const render = loadRender({});
const h = (tag, props, ...children) => ({tag, props, children:children.flat()});
const tags = nodes => Array.from(nodes, n => n.tag);
const content = n => typeof n === 'string' ? n : n.children.map(content).join('');

test('Japanese report blocks and inert task markers', () => {
  const nodes = render(h, '# 報告\n## 進捗\n### 本日\n- [x] 済\n- [ ] 未\n1. 次\n> 引用\n本文\n**重要** *補足* ~~旧~~ `**原文**`');
  assert.deepEqual(tags(nodes), ['h3','h4','h5','ul','ol','blockquote','p']);
  assert.equal(content(nodes[3]), '[x] 済[ ] 未');
  assert.deepEqual(tags(nodes[3].children), ['li','li']);
  assert.deepEqual(tags(nodes[6].children.filter(n => n.tag)), ['br','strong','em','del','code']);
  assert.equal(content(nodes[6]), '本文重要 補足 旧 **原文**');
});

test('report table', () => {
  const [table] = render(h, '|担当|状況|\n|:---|---:|\n|開発|**済**|');
  assert.equal(table.tag,'table');
  assert.deepEqual(tags(table.children), ['thead','tbody']);
  const [head,body] = table.children;
  assert.deepEqual(tags(head.children[0].children), ['th','th']);
  assert.deepEqual(tags(body.children[0].children), ['td','td']);
  assert.equal(content(body),'開発済');
});

test('links, mentions, HTML and remote images stay literal', () => {
  const raw = '<img src=x onerror=alert(1)> @bot [**承認**](javascript:x) ![画像](https://x) https://x/*q*';
  const [p] = render(h,raw);
  assert.deepEqual(p.children,[raw]);
  assert.deepEqual(Object.keys(p.props),['key']);
});

test('only closed exact diagram fences are dispatched', () => {
  const calls = [];
  const diagram = (lang,code,key) => { calls.push([lang,code,key]); return h('figure',{key}); };
  const nodes = render(h,['mermaid','sysml','js','mermaid extra','SysML'].map(
    lang => '```'+lang+'\n**x**\n```').join('\r\n'),diagram);
  assert.deepEqual(tags(nodes),['figure','figure','pre','pre','pre']);
  assert.deepEqual(calls.map(c=>c.slice(0,2)),[['mermaid','**x**'],['sysml','**x**']]);
  assert.notEqual(calls[0][2],calls[1][2]);
  assert.equal(nodes[2].children[0].tag,'code');
  assert.equal(content(nodes[2]),'**x**');
});

test('malformed fences and excessive input preserve original source', () => {
  for (const raw of ['```mermaid\nopen','x'.repeat(70000),'# x\n'.repeat(300),
    'a\r\n'.repeat(1500),'*'.repeat(5000),'````\n```sysml\nx\n```\n````']) {
    assert.deepEqual(Array.from(render(h,raw,assert.fail)),[raw]);
  }
});

test('code stays literal and rejected reports dispatch no partial diagrams', () => {
  const [p] = render(h, '`<script>**raw**</script>`');
  assert.equal(p.children[0].tag, 'code');
  assert.equal(content(p), '<script>**raw**</script>');
  const figure = '```mermaid\nA-->B\n```\n';
  for (const raw of [figure.repeat(9), figure + '# x\n'.repeat(256),
    figure + '- x\n'.repeat(129), figure + 'a|b\n---|---\nx|y|z',
    '```mermaid\nA\n```oops\n```sysml\nB\n```']) {
    assert.deepEqual(Array.from(render(h, raw, assert.fail)), [raw]);
  }
});

test('fenced code is a localized keyboard focus target with literal selectable text', () => {
  const raw = '\n  <b> @bot https://example.org\n\n\t\\```\n' + 'x'.repeat(4000) + '\n';
  const source = '```js\n' + raw + '\n```';
  let english = false;
  const localized = loadRender({tr: (ja, en) => english ? en : ja});
  for (const draw of [render, localized, localized]) {
    const [pre] = draw(h, source);
    assert.equal(pre.tag, 'pre');
    assert.equal(pre.props.tabIndex, 0);
    assert.equal(pre.props.role, 'region');
    assert.equal(pre.props['aria-label'], english ? 'Code block' : 'コードブロック');
    assert.deepEqual(tags(pre.children), ['code']);
    assert.deepEqual(pre.children[0].children, [raw]);
    const scroll = [];
    const block = {
      matches: (what) => what === ':focus-visible',
      scrollIntoView: ({block, inline}) => scroll.push([block, inline]),
    };
    pre.props.onFocus({target: block, currentTarget: block});
    pre.props.onFocus({target: {}, currentTarget: block});
    block.matches = () => false;
    pre.props.onFocus({target: block, currentTarget: block});
    assert.deepEqual(scroll, [['center', 'nearest']]);
    if (draw === localized) english = true;
  }
});
