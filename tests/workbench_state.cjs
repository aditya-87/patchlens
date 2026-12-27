// Optional offline UI regression check. Run node --test tests/workbench_state.cjs.
// Exercise the actual event handlers with a minimal DOM and simulated HTTP replies.
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const vm = require('node:vm');
const asset = file => readFileSync('lens/static/' + file, 'utf8');

class Element {
    constructor() { this.value = ''; this.children = []; this.selectionStart = 0; }
    setSelectionRange(start, end) { this.selectionStart = start; this.selectionEnd = end; }
    focus() {}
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

test('an example that skips the quoted statement is withheld on screen and in copied notes', async () => {
    const ui = Object.fromEntries([...asset('index.html').matchAll(/\bid="([^"]+)"/g)]
        .map(m => [m[1], new Element()]));
    ui.example.value = 'own';
    const document = {getElementById: id => ui[id], createElement: () => new Element()};
    const item = {line: 3, severity: 'medium', evidence: 'return 0', problem: 'Check this result.',
        test: 'AI test withheld. The suggested input skips the cited statement.', prediction_check: 'off_path'};
    const scan = {status: 'ready', rejected: 0, findings: [item], model: 'stub'};
    const data = {findings: [], ai: {status: 'off'}, suggestions: scan};
    let copied;
    const navigator = {clipboard: {writeText: async text => { copied = text; }}};
    const fetch = async path => ({ok: true, json: async () => path === '/api/workbench'
        ? {rules: {}, examples: {}} : data});
    vm.runInNewContext(asset('app.js'), {document, fetch, AbortController, navigator, setTimeout: () => {}});
    ui.source.value = 'def rate(x):\n    if x < 0:\n        return 0\n    return x';
    ui.source.oninput();
    ui.ai.value = 'scan';
    await ui.run.onclick();
    ui.aiView.onclick();
    await ui.copyAI.onclick();
    for (const text of [JSON.stringify(ui.results.children), copied]) {
        assert.match(text, /Example skips the cited statement/);
        assert.match(text, /AI test withheld/);
        assert.doesNotMatch(text, /Test idea ·/);
    }
});

const settle = () => new Promise(resolve => setImmediate(resolve));
const sampleRules = {
    PL101: {title:'Default', reason:'Shared list', fix:'Use None', test:'Call twice'},
    PL103: {title:'Zero divisor', reason:'Zero', fix:'Check input', test:'Try zero'}
};
const sampleRows = [
    {line:1, code:'PL101', severity:'warning', title:'Default', fix:'Use None'},
    {line:3, code:'PL103', severity:'error', title:'Zero divisor', fix:'Check input'},
    {line:9, code:'PL102', severity:'warning', title:'Bare except', fix:'Narrow the catch'}
];

async function startUI() {
    const ui = Object.fromEntries([...asset('index.html').matchAll(/\bid="([^"]+)"/g)]
        .map(m => [m[1], new Element()]));
    ui.example.value = 'cart';
    ui.ruleDialog.showModal = () => { ui.ruleDialog.open = true; };
    ui.ruleDialog.close = () => { ui.ruleDialog.open = false; };
    const document = {getElementById: id => ui[id], createElement: () => new Element()};
    const state = {confirm:false, requests:[], document, ui};
    const navigator = {clipboard:{writeText: async text => { state.copied = text; }}};
    const fetch = async (path, options) => {
        if (path === '/api/workbench') return {ok:true, json:async () => ({rules:sampleRules, examples:{}})};
        const body = JSON.parse(options.body);
        state.requests.push(body);
        if (state.reply) return state.reply();
        const data = {findings:sampleRows, ai:{status:'off'}, elapsed_ms:1, changed:[3], filtered:0};
        if (body.scan) data.suggestions = {model:'stub', status:'ready', rejected:0,
            findings:[{line:6, severity:'high', problem:'Example', evidence:'return 0', test:'Try two'}]};
        return {ok:true, json:async () => data};
    };
    vm.runInNewContext(asset('app.js'), {document, fetch, AbortController, navigator, setTimeout:()=>{},
        window:{confirm:()=>state.confirm}, getComputedStyle:()=>({lineHeight:'26px'})});
    await settle();
    return state;
}

test('severity filtering keeps the full report and updates gutter markers without a request', async () => {
    const state = await startUI();
    const {ui} = state;
    assert.deepEqual(ui.severity.children.map(o=>o.textContent),
        ['All findings (3)', 'Errors (1)', 'Warnings (2)', 'Style (0)']);
    assert.equal(ui.severity.children[3].disabled,true);
    ui.severity.value = 'error';
    ui.severity.onchange();
    assert.equal(ui.results.children.length,2);
    assert.equal(ui.numbers.children[0].className,'');
    assert.equal(ui.numbers.children[2].className,'hit');
    assert.equal(ui.place.textContent,'1 shown');
    assert.equal(ui.copy.textContent,'Copy all rules');
    await ui.copy.onclick();
    assert.match(state.copied,/PL101[\s\S]*PL103[\s\S]*PL102/);
    assert.equal(state.requests.length,1);
});

test('next and previous wrap within filtered results and jump to the right line', async () => {
    const {ui,document} = await startUI();
    ui.severity.value='warning';
    ui.severity.onchange();
    ui.prev.onclick();
    assert.equal(ui.place.textContent,'2 / 2');
    assert.equal(ui.source.value.slice(ui.source.selectionStart,ui.source.selectionEnd).trim(),'except:');
    assert.equal(ui.results.children[2]['aria-current'],'true');
    ui.next.onclick();
    assert.equal(ui.place.textContent,'1 / 2');
    assert.equal(ui.source.selectionStart,0);
    document.onkeydown({key:'F8',shiftKey:true,preventDefault(){}});
    assert.equal(ui.place.textContent,'2 / 2');
    assert.equal(ui.numbers.children[8].className,'hit current');
    ui.results.children[1].children[0].onclick();
    assert.equal(ui.place.textContent,'1 / 2');
    assert.equal(ui.results.children[1].children[1].children[0].textContent,'Explanation and test idea');
});

test('editing clears filter state, shortcuts and stale navigation', async () => {
    const {ui,document} = await startUI();
    ui.severity.value='error';
    ui.severity.onchange();
    ui.source.value += '\n';
    ui.source.oninput();
    assert.equal(ui.tools.hidden,true);
    assert.equal(ui.copy.disabled,true);
    assert.equal(ui.edited.hidden,false);
    document.onkeydown({key:'F8', preventDefault:assert.fail});
    await ui.run.onclick();
    assert.equal(ui.severity.value,'all');
    assert.equal(ui.place.textContent,'3 shown');
});

test('cancelling reset or switching examples preserves both versions and their cursors', async () => {
    const state = await startUI();
    const {ui} = state;
    ui.compare.onclick();
    ui.source.value = 'changed';
    ui.source.oninput();
    ui.source.setSelectionRange(2,4);
    ui.before.onclick();
    ui.source.value = 'original';
    ui.source.oninput();
    ui.source.setSelectionRange(1,5);
    ui.reset.onclick();
    ui.example.value='own';
    ui.example.onchange();
    assert.equal(ui.example.value,'cart');
    assert.equal(ui.source.value,'original');
    ui.after.onclick();
    assert.equal(ui.source.value,'changed');
    assert.equal(ui.source.selectionStart,2);
    ui.before.onclick();
    assert.equal(ui.source.selectionEnd,5);
    state.confirm=true;
    ui.reset.onclick();
    await settle();
    assert.equal(ui.edited.hidden,true);
    assert.match(ui.source.value,/def add_to_cart/);
});

test('rule guide searches the loaded catalog and suspends shortcuts while open', async () => {
    const {ui,document,requests} = await startUI();
    ui.rules.onclick();
    for (const term of [' pl103 ', 'diViSor', 'check input']) {
        ui.search.value=term;
        ui.search.oninput();
        assert.equal(ui.guide.children[0].hidden,true);
        assert.equal(ui.guide.children[1].hidden,false);
        assert.equal(ui.matches.textContent,'1 rule');
    }
    ui.search.value='nonsense';
    ui.search.oninput();
    assert.equal(ui.matches.textContent,'No matches');
    document.onkeydown({key:'Enter',metaKey:true});
    document.onkeydown({key:'F8'});
    assert.equal(requests.length,1);
    ui.close.onclick();
    ui.rules.onclick();
    assert.equal(ui.matches.textContent,'2 rules');
});

test('AI suggestions have separate navigation and retain the previous rule filter', async () => {
    const {ui} = await startUI();
    ui.ai.value='scan';
    await ui.run.onclick();
    ui.severity.value='error';
    ui.severity.onchange();
    ui.aiView.onclick();
    assert.equal(ui.severity.hidden,true);
    ui.next.onclick();
    assert.equal(ui.numbers.children[5].className,'ai-hit current');
    assert.equal(ui.copy.hidden,true);
    ui.ruleView.onclick();
    assert.equal(ui.severity.value,'error');
    assert.equal(ui.place.textContent,'1 shown');
    assert.equal(ui.numbers.children[5].className,'');
});

test('blank original is labeled as full file in the pane and copied report', async () => {
    const state = await startUI();
    const {ui} = state;
    ui.compare.onclick();
    await ui.run.onclick();
    assert.match(ui.results.children[0].textContent,/Blank original · Full file/);
    await ui.copy.onclick();
    assert.doesNotMatch(state.copied,/on changed lines/);
});

test('an older response cannot restore tools after edits', async () => {
    const state = await startUI();
    const {ui} = state;
    let complete;
    state.reply = () => new Promise(resolve => { complete=resolve; });
    const running = ui.run.onclick();
    ui.source.value='changed';
    ui.source.oninput();
    complete({ok:true, json:async () => ({findings:sampleRows,ai:{status:'off'}})});
    await running;
    assert.equal(ui.tools.hidden,true);
    assert.equal(ui.copy.disabled,true);
    assert.match(ui.results.children[0].textContent,/Code changed/);
});
