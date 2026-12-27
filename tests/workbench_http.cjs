// Real HTTP with the workbench event handlers and a simulated DOM and clipboard.
// Run python -m tests.workbench_http, or point PATCHLENS_TEST_PORT at the local container.
const test = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {setTimeout: wait} = require('node:timers/promises');
const {mount} = require('./workbench_dom.cjs');

const port = Number(process.env.PATCHLENS_TEST_PORT);
assert.ok(Number.isInteger(port) && port > 0 && port <= 65535, 'Run python -m tests.workbench_http');
const base = 'http://127.0.0.1:' + port;

function request(path, options = {}) {
    const timeout = AbortSignal.timeout(8000);
    const signal = options.signal ? AbortSignal.any([timeout, options.signal]) : timeout;
    return fetch(base + path, {...options, signal, redirect:'error'});
}

async function ready(ui) {
    const deadline = Date.now() + 10000;
    while (ui.run.disabled && Date.now() < deadline) await wait(10);
    assert.equal(ui.run.disabled, false, 'Review timed out');
    assert.equal(ui.copy.disabled, false, ui.announce.textContent);
}

async function sample(name) {
    const state = mount(request);
    const {ui} = state;
    await ready(ui);
    assert.equal(ui.count.textContent, 2, 'Shopping cart should start with two findings');
    ui.example.value = name;
    ui.example.onchange();
    await ready(ui);
    return state;
}

test('server delivers the current workbench, scripts, styles and tab icon', async () => {
    const health = await request('/health');
    assert.equal(health.status, 200);
    assert.deepEqual(await health.json(), {status:'ok'});
    for (const [path, file] of [['/', 'index.html'], ['/assets/app.js', 'app.js'],
        ['/assets/style.css', 'style.css'], ['/assets/patchlens.svg', 'patchlens.svg'],
        ['/favicon.ico', 'patchlens.svg']]) {
        const res = await request(path);
        assert.equal(res.status, 200, path);
        const actual = Buffer.from(await res.arrayBuffer());
        assert.ok(actual.equals(readFileSync('lens/static/' + file)), 'Unexpected contents at ' + path);
    }
});

test('student report filters errors, wraps navigation and copies all ten findings', async () => {
    const state = await sample('report');
    const {ui} = state;
    assert.equal(ui.count.textContent, 10);
    ui.severity.value = 'error';
    ui.severity.onchange();
    assert.equal(ui.place.textContent, '3 shown');
    for (const line of [28, 39, 48, 28]) {
        ui.next.onclick();
        assert.equal(ui.numbers.children[line-1].className, 'hit current');
        assert.equal(ui.source.value.slice(ui.source.selectionStart, ui.source.selectionEnd),
                     ui.source.value.split('\n')[line-1]);
    }
    await ui.copy.onclick();
    assert.equal(state.copied.match(/^- L\d+ PL\d+/gm).length, 10);
    assert.match(state.copied, /L40 PL114/);
    ui.rules.onclick();
    ui.search.value = 'pl114';
    ui.search.oninput();
    assert.equal(ui.matches.textContent, '1 rule');
    assert.match(ui.guide.children.find(row => !row.hidden).children[0].textContent, /PL114/);
});

test('fixing a name clears its warning and the corrected report clears all findings', async () => {
    const state = await sample('report');
    const {ui} = state;
    ui.source.value = ui.source.value.replace('socre', 'score');
    ui.source.oninput();
    await ui.run.onclick();
    assert.equal(ui.count.textContent, 9);
    await ui.copy.onclick();
    assert.doesNotMatch(state.copied, /PL114/);
    state.confirm = true;
    ui.example.value = 'corrected';
    ui.example.onchange();
    await ready(ui);
    assert.equal(ui.count.textContent, 0);
    assert.equal(ui.tools.hidden, true);
    assert.match(ui.results.children[1].textContent, /No static rule findings/);
});

test('comparison includes the new divisor error and hides the existing None check', async () => {
    const state = await sample('diff');
    const {ui} = state;
    assert.equal(ui.count.textContent, 1);
    assert.match(ui.results.children[0].textContent, /4 changed lines · 1 hidden/);
    ui.before.onclick();
    ui.next.onclick();
    assert.equal(ui.source.value.slice(ui.source.selectionStart, ui.source.selectionEnd).trim(),
                 'return amount / 0');
    await ui.copy.onclick();
    assert.match(state.copied, /L8 PL103/);
    assert.doesNotMatch(state.copied, /PL104/);
});

test('a syntax error clears the report and valid input restores the controls', async () => {
    const {ui} = await sample('fixed');
    ui.source.value = 'def broken(';
    ui.source.oninput();
    await ui.run.onclick();
    assert.match(ui.announce.textContent, /Invalid Python/);
    assert.equal(ui.copy.disabled, true);
    ui.source.value = 'x = 1 / 0';
    ui.source.oninput();
    await ui.run.onclick();
    assert.equal(ui.count.textContent, 1);
    assert.equal(ui.copy.disabled, false);
    assert.equal(ui.place.textContent, '1 shown');
});
