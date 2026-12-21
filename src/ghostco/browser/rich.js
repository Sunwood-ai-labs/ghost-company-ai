// In Mattermost's F6 mode the document capture handler uses Up/Down to move
// between posts. Let the browser scroll a focused source pane instead.
function keepCodeArrows(event) {
  if ((event.key !== 'ArrowUp' && event.key !== 'ArrowDown') || event.isComposing ||
      event.defaultPrevented || event.shiftKey || event.metaKey || event.ctrlKey || event.altKey) return;
  const box = event.target;
  if (box === document.activeElement && box.matches?.('article.gc-rich pre[role="region"][tabindex="0"]') &&
      box.scrollHeight > box.clientHeight) event.stopPropagation();
}

// A small, flat report grammar. All user content stays in text children.
function renderRichText(h, source, diagram) {
  if (typeof source !== 'string') return [];
  if (source.length > 65536) return [source];
  const lines = source.split(/\r\n?|\n/);
  if (lines.length > 1024 || lines.some(line => line.length > 4096)) return [source];

  const blocks = [];
  const figures = [];
  let serial = 0;
  const element = (tag, ...children) => h(tag, {key: 'r' + serial++}, ...children);
  function inline(text) {
    // Preserve potentially active syntax verbatim, including punctuation inside URLs.
    if (/<|\]\(|\]\[|:\/\/|@|www\./i.test(text.replace(/`[^`]+`/g, ''))) return [text];
    const result = [];
    const tokens = /`([^`]+)`|\*\*([^*]+)\*\*|~~([^~]+)~~|\*([^*]+)\*/g;
    let start = 0;
    for (const match of text.matchAll(tokens)) {
      if (match.index > start) result.push(text.slice(start, match.index));
      const [, code, strong, strike, em] = match;
      result.push(element(code ? 'code' : strong ? 'strong' : strike ? 'del' : 'em',
        code || strong || strike || em));
      start = match.index + match[0].length;
    }
    if (start < text.length) result.push(text.slice(start));
    return result;
  }

  function cells(line) {
    return line.trim().replace(/^\||\|$/g, '').split('|').map(s => s.trim());
  }
  const row = (values, tag) => element('tr', ...values.map(v => element(tag, ...inline(v))));
  const heading = /^(#{1,6})[ \t]+(.+)$/;
  const item = /^([-+*]|\d{1,6}[.)])[ \t]+(.+)$/;
  const quote = /^> ?/;
  function tableStart(i) {
    return lines[i].includes('|') && lines[i + 1]?.includes('|') &&
      cells(lines[i + 1]).every(v => /^:?-{3,}:?$/.test(v));
  }

  for (let i = 0; i < lines.length;) {
    const line = lines[i];
    if (!line.trim()) { i++; continue; }
    if (blocks.length >= 256 || serial > 4096) return [source];
    const title = heading.exec(line);
    const first = item.exec(line);
    if (/^\s*(?:```|~~~)/.test(line)) {
      if (!/^```[^`]*$/.test(line)) return [source];
      const language = line.slice(3);
      const end = lines.indexOf('```', i + 1);
      if (end < 0) return [source];
      const body = lines.slice(i + 1, end);
      if (body.some(part => /^\s*```/.test(part))) return [source];
      const code = body.join('\n');
      if ((language === 'mermaid' || language === 'sysml') && code.trim() && typeof diagram === 'function') {
        if (figures.length >= 8 || code.length > 8192) return [source];
        figures.push({index: blocks.length, language, code});
      }
      const label = typeof tr === 'function' ? tr('コードブロック', 'Code block') : 'コードブロック';
      blocks.push(h('pre', {
        key: 'r' + serial++, tabIndex: 0, role: 'region', 'aria-label': label,
        onFocus(event) {
          const box = event.currentTarget;
          if (event.target === box && box.matches(':focus-visible')) {
            box.scrollIntoView({block: 'center', inline: 'nearest'});
          }
        }
      }, element('code', code)));
      i = end + 1;
    } else if (title) {
      blocks.push(element('h' + Math.min(5, title[1].length + 2), ...inline(title[2])));
      i++;
    } else if (first) {
      const ordered = /^\d/.test(first[1]);
      const items = [];
      for (; i < lines.length; i++) {
        const entry = item.exec(lines[i]);
        if (!entry || /^\d/.test(entry[1]) !== ordered) break;
        if (items.length >= 128) return [source];
        items.push(element('li', ...inline(entry[2])));
      }
      blocks.push(element(ordered ? 'ol' : 'ul', ...items));
    } else if (tableStart(i)) {
      const header = cells(line);
      if (header.length < 2 || header.length > 16 || header.length !== cells(lines[i + 1]).length)
        return [source];
      i += 2;
      const rows = [];
      for (; i < lines.length && lines[i].includes('|'); i++) {
        const values = cells(lines[i]);
        if (values.length !== header.length || rows.length >= 100) return [source];
        rows.push(row(values, 'td'));
      }
      blocks.push(element('table', element('thead', row(header, 'th')), element('tbody', ...rows)));
    } else {
      const quoted = quote.test(line);
      const children = [];
      for (; i < lines.length && lines[i].trim(); i++) {
        const current = lines[i];
        if (quoted !== quote.test(current)) break;
        if (!quoted && (heading.test(current) || item.test(current) ||
          /^\s*(?:```|~~~)/.test(current) || tableStart(i))) break;
        if (children.length) children.push(element('br'));
        children.push(...inline(quoted ? current.replace(quote, '') : current));
        if (serial > 4096) return [source];
      }
      blocks.push(element(quoted ? 'blockquote' : 'p', ...children));
    }
  }
  if (serial > 4096 || !blocks.length) return [source];
  // Defer callbacks until all limits and fence boundaries have been checked.
  for (const {index, language, code} of figures) {
    blocks[index] = diagram(language, code, 'figure' + index) ?? blocks[index];
  }
  return blocks;
}
