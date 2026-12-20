const test = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');

const script = new vm.Script(fs.readFileSync(path.join(__dirname, '../src/ghostco/browser/brand.js'), 'utf8') +
    '\nmountIdentity', {filename: 'brand.js'});
const nativeIcon = type => '/static/favicon-' + type + '-16x16.png';

function fixture(initial = nativeIcon('default')) {
    const classes = new Set();
    const styles = new Map();
    const root = {
        classList: {
            toggle(name, on) { if (on) classes.add(name); else classes.delete(name); },
            remove(...names) { names.forEach(name => classes.delete(name)); },
        },
        style: {
            setProperty: (name, value) => styles.set(name, value),
            removeProperty: name => styles.delete(name),
        },
    };
    const link = {
        href: initial, dataset: {},
        getAttribute(name) { return this[name]; },
        setAttribute(name, value) { this[name] = value; },
    };
    const head = {querySelectorAll: () => [link]};
    let notify;
    class MutationObserver {
        constructor(callback) { this.callback = callback; }
        observe(target, options) {
            assert.equal(target, head);
            assert.ok(options.attributes && options.attributeFilter.includes('href'));
            notify = this.callback;
        }
        disconnect() { notify = null; }
    }
    class Image {
        naturalWidth = 64;
        naturalHeight = 64;
        set src(value) { this.url = value; this.onload(); }
    }
    // Encode drawing operations so identical drawings produce identical URLs.
    let drawing;
    const ctx = {
        clearRect() { drawing = []; },
        drawImage(image) { drawing.push(image.url); },
        beginPath() {}, arc() {}, stroke() {},
        fill() { drawing.push(this.fillStyle); },
        fillText(text) { drawing.push(text); },
    };
    const document = {
        documentElement: root, head,
        createElement(tag) {
            assert.equal(tag, 'canvas');
            return {
                getContext: () => ctx,
                toDataURL: () => 'data:image/png;base64,' + Buffer.from(JSON.stringify(drawing)).toString('base64'),
            };
        },
    };
    const channels = {currentChannelId: 'O', channels: {}};
    for (const type of ['O', 'P', 'G', 'D']) channels.channels[type] = {type};
    let listener;
    const store = {
        getState: () => ({entities: {channels}}),
        subscribe(fn) { listener = fn; return () => { listener = null; }; },
    };
    const mount = script.runInNewContext({document, Image, MutationObserver}, {timeout: 1000});
    const dispose = mount(store, 'logo', {system: 'system', channel: 'cover'});
    return {
        classes, styles, link, dispose,
        select(id) { channels.currentChannelId = id; listener?.(); },
        change(href) { link.href = href; notify?.(); return link.href; },
        assertStopped() { assert.equal(notify, null); assert.equal(listener, null); },
    };
}

test('channel art follows public, private, group and direct conversations', () => {
    const f = fixture();
    assert.ok(f.classes.has('gc-custom-art'));
    assert.ok(f.classes.has('gc-channel-art'));
    for (const id of ['D', 'P', 'D', 'G', 'D', 'O']) {
        f.select(id);
        assert.equal(f.classes.has('gc-channel-art'), id !== 'D', id);
    }
    f.dispose();
});

test('each native badge has distinct artwork and cleanup restores the latest native URL', () => {
    const f = fixture();
    const urls = new Set();
    for (const type of ['default', 'mentions', 'unread']) {
        const href = f.change(nativeIcon(type));
        assert.match(href, /^data:image\/png;base64,/);
        assert.equal(f.link.dataset.gcBadge, type);
        urls.add(href);
    }
    assert.equal(urls.size, 3);
    f.dispose();
    f.assertStopped();
    assert.equal(f.link.href, nativeIcon('unread'));
    assert.equal(f.link.dataset.gcBadge, undefined);
    assert.equal(f.styles.size, 0);
    assert.equal(f.classes.size, 0);
    assert.equal(f.change(nativeIcon('mentions')), nativeIcon('mentions'));
});

test('unknown icon URLs remain untouched at mount and during updates', () => {
    const f = fixture('/custom/icon.png');
    assert.equal(f.link.href, '/custom/icon.png');
    assert.equal(f.change('/custom/favicon-other.png'), '/custom/favicon-other.png');
    f.dispose();
    assert.equal(f.link.href, '/custom/favicon-other.png');
});

test('cleanup preserves artwork supplied later by another extension', () => {
    const f = fixture();
    assert.notEqual(f.link.href, nativeIcon('default'));
    const other = 'extension://synthetic/icon.png';
    assert.equal(f.change(other), other);
    f.dispose();
    assert.equal(f.link.href, other);
    assert.equal(f.link.dataset.gcBadge, undefined);
});
