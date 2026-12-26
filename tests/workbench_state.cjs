// Optional offline UI regression check. Run node --test tests/workbench_state.cjs.
// Exercise the actual event handlers with a minimal DOM and simulated HTTP replies.
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const asset = file => readFileSync('lens/static/' + file, 'utf8');

class Element {
    constructor() { this.value = ''; this.children = []; this.selectionStart = 0; }
    append(...items) { this.children.push(...items); }
    replaceChildren(...items) { this.children = items; }
    setAttribute(key, value) { this[key] = value; }
}

test('a failed request clears the previous scan and a retry restores it', async () => {
    const ids = [...asset('index.html').matchAll(/\bid="([^"]+)"/g)];
    const ui = Object.fromEntries(ids.map(m => [m[1], new Element()]));
    ui.example.value = 'cart';
    const document = {getElementById: id => ui[id], createElement: () => new Element()};
    let fail = false;
    const fetch = async (path, options) => {
        if (fail) throw new Error('simulated disconnection');
        if (path === '/api/workbench') return {ok: true, json: async () => ({rules: {}, examples: {}})};
        const item = {line: 1, code: 'PL101', severity: 'warning', title: 'Default', fix: 'Use None.'};
        const result = {findings: [item, {...item, line: 9, code: 'PL102'}], ai: {status: 'off'}};
        if (JSON.parse(options.body).scan) {
            result.suggestions = {findings: [], status: 'ready', model: 'stub'};
        }
        return {ok: true, json: async () => result};
    };
    vm.runInNewContext(asset('app.js'), {document, fetch, AbortController});
    await new Promise(resolve => setImmediate(resolve));
    ui.ai.value = 'scan';
    await ui.run.onclick();
    assert.equal(ui.ruleView.textContent, 'Rules · 2');
    ui.aiView.onclick();
    fail = true;
    await ui.run.onclick();
    assert.match(ui.results.children[0].textContent, /Could not reach/);
    assert.equal(ui.views.hidden, true);
    assert.equal(ui.ruleView.textContent, 'Rules');
    assert.equal(ui.aiView.textContent, 'AI suggestions');
    assert.equal(ui.copy.disabled, true);
    ui.ruleView.onclick();
    ui.aiView.onclick();
    fail = false;
    await ui.run.onclick();
    assert.equal(ui.views.hidden, false);
    assert.equal(ui.ruleView.textContent, 'Rules · 2');
    assert.equal(ui.copy.disabled, false);
});

test('prediction labels separate calculation checks from diagnosis', () => {
    const js = asset('app.js');
    const start = js.indexOf('function predictionLabel(');
    const end = js.indexOf('function card(', start);
    const label = vm.runInNewContext(js.slice(start, end)+'\npredictionLabel');
    assert.match(label('consistent'), /one local calculation/);
    assert.match(label('conflict'), /conflicts/);
    assert.match(label('local_exception'), /Exception inferred/);
    assert.match(label('no_difference'), /does not demonstrate/);
    assert.equal(label(undefined), 'Output not checked');
});

test('docstring disagreements appear in the workbench and copied rule report', async () => {
    const ids = [...asset('index.html').matchAll(/\bid="([^"]+)"/g)];
    const ui = Object.fromEntries(ids.map(m => [m[1], new Element()]));
    ui.example.value = 'cart';
    const document = {getElementById: id => ui[id], createElement: () => new Element()};
    const data = {findings: [], ai: {status: 'off'}, contracts: [{
        line: 3, call: 'average(2, 6)', calculated: '5.0', expected: '4.0',
        reason: 'Here division happens before addition.'
    }]};
    let copied;
    const navigator = {clipboard: {writeText: async text => { copied = text; }}};
    const fetch = async path => ({ok: true, json: async () => path === '/api/workbench'
        ? {rules: {}, examples: {}} : data});
    vm.runInNewContext(asset('app.js'), {document, fetch, AbortController, navigator, setTimeout: () => {}});
    await new Promise(resolve => setImmediate(resolve));
    await ui.run.onclick();
    assert.match(JSON.stringify(ui.results.children), /Possible docstring mismatch/);
    assert.doesNotMatch(JSON.stringify(ui.results.children), /No static rule findings/);
    await ui.copy.onclick();
    assert.match(copied, /L3 Possible docstring mismatch/);
    assert.match(copied, /average\(2, 6\) gives 5\.0 by calculation/);
    assert.match(copied, /docstring suggests 4\.0/);
    assert.match(copied, /0 rule finding/);
});
