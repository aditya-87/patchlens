'use strict';
const $ = id => document.getElementById(id);
const editor = $('source');
const cart = `def add_to_cart(item, cart=[]):
    cart.append(item)
    return cart


def read_quantity(text):
    try:
        return int(text)
    except:
        return 0`;
const fixed = `def add_to_cart(item, cart=None):
    if cart is None:
        cart = []
    cart.append(item)
    return cart


def read_quantity(text):
    try:
        return int(text)
    except ValueError:
        return 0`;
const invoice = 'def total(price, tax):\n    if tax == None:\n        tax = 0\n    return price + tax';
const samples = {
    cart: ['cart.py', '', cart],
    fixed: ['cart.py', '', fixed],
    diff: ['invoice.py', invoice, invoice + '\n\n\ndef unit_price(amount):\n    return amount / 0'],
    own: ['snippet.py', '', '']
};
let original, updated, comparing, onOriginal, active, report, version = 0;
function el(type, text, className='') {
    const node = document.createElement(type);
    node.textContent = text;
    node.className = className;
    return node;
}
function position() {
    const rows = editor.value.slice(0, editor.selectionStart).split('\n');
    $('position').textContent = 'Ln ' + rows.length + '  Col ' + (rows.at(-1).length + 1);
}
function numbers() {
    const length = editor.value.split('\n').length;
    const hits = new Set(onOriginal ? [] : report?.findings.map(f => f.line));
    const gutter = $('numbers');
    gutter.replaceChildren();
    for (let i=1; i<=Math.min(length,1500); i++) {
        gutter.append(el('span', i, hits.has(i) ? 'hit' : ''));
    }
    $('lines').textContent = length + (length===1 ? ' line' : ' lines');
    gutter.scrollTop = editor.scrollTop;
    position();
}
function showTab(old) {
    onOriginal = old;
    $('tabs').hidden = !comparing;
    $('before').setAttribute('aria-pressed', String(old));
    $('after').setAttribute('aria-pressed', String(!old));
    $('compare').setAttribute('aria-pressed',String(comparing));
    editor.setAttribute('aria-label', old ? 'Original Python source' : 'Updated Python source');
    editor.value = old ? original : updated;
    editor.scrollTop = 0;
    numbers();
}
function jump(line) {
    if (onOriginal) showTab(false);
    const rows = editor.value.split('\n');
    const start = rows.slice(0, line-1).reduce((n,s) => n+s.length+1, 0);
    editor.focus();
    editor.setSelectionRange(start,start+rows[line-1].length);
    editor.scrollTop = Math.max(0,(line-3) * parseFloat(getComputedStyle(editor).lineHeight));
    position();
}
function explanationLabel(note) {
    return note.observation_source === 'ai_selected'
        ? 'Selected by local AI from rule explanations' : 'Local AI · Verify manually';
}
function card(line, severity, code, title, fix, note) {
    const node = el('button','','card');
    const tag = el('div','','tag');
    tag.append(el('span',severity==='ai' ? 'Local AI' : severity[0].toUpperCase()+severity.slice(1),severity),
               el('strong',code), el('em','Line '+line+' ↗'));
    node.append(tag,el('b',title),el('p',fix));
    if (note) {
        const section = el('div','','explanation');
        if (note.status === 'ready') {
            section.append(el('strong',explanationLabel(note)),el('p', note.observation));
        } else if (note.rule_explanation) {
            section.append(el('strong','Rule-based explanation · Local AI '+note.status),
                           el('p',note.rule_explanation));
        } else {
            section.append(el('strong','Local AI · '+note.status),
                           el('p','No usable explanation for this finding. The rule check still applies.'));
        }
        if (note.rule_test || note.test) {
            const test = el('p','');
            test.append(el('strong',note.rule_test ? 'Rule-based test · ' : 'AI test idea · '),
                        el('span',note.rule_test || note.test));
            section.append(test);
        }
        node.append(section);
    }
    node.onclick = () => jump(line);
    $('results').append(node);
}
function noteFor(data, index) {
    const note = data.ai.items?.[index];
    const finding = data.findings[index];
    return note && note.index === index && note.line === finding.line && note.code === finding.code
        ? note : null;
}
function display(data) {
    report = data;
    const box = $('results');
    const count = data.findings.length;
    $('count').textContent = count;
    const stats = comparing ? data.changed.length + ' changed lines · ' + data.filtered + ' hidden' : 'Full file · 4 rules';
    box.replaceChildren(el('div',stats+' · '+data.elapsed_ms+' ms','meta'));
    const ai = data.ai;
    if (ai.items) {
        const selected = ai.items.filter(note => note.observation_source === 'ai_selected').length;
        const fallback = ai.items.filter(note => note.rule_explanation).length;
        let progress = 'Explanations · '+(ai.explained-selected)+' AI-written · '+selected+' AI-selected · '+fallback+' rule-based';
        if (count > ai.limit) progress += ' · First '+ai.limit+' findings only';
        if (ai.status==='unavailable') progress += ' · Open Ollama and check the model is installed.';
        box.append(el('div',progress,'coverage'));
    }
    if (!count) box.append(el('p','No findings from the four rules in this review.','empty good'));
    data.findings.forEach((row, i) => {
        card(row.line,row.severity,row.code,row.title,row.fix,noteFor(data,i));
    });
    if (!ai.items && ai.status==='ready') {
        card(ai.line,'ai','Test idea',ai.observation,ai.test);
    } else if (!ai.items && ai.status!=='off') {
        box.append(el('p','AI: '+ai.status+'. Rule results are still available. See Rule guide.','empty'));
    }
    box.scrollTop = 0;
    $('copy').disabled = false;
    numbers();
}
function invalidate(message='Code changed. Run review to refresh the findings.') {
    version++;
    active?.abort();
    report = null;
    $('results').replaceChildren(el('p',message,'empty'));
    $('count').textContent = '–';
    $('copy').disabled = true;
    $('run').disabled = false;
    numbers();
}
async function run() {
    invalidate($('ai').checked ? 'Checking the rules and asking Ollama for explanations…' : 'Checking the updated file…');
    const request = version;
    active = new AbortController();
    $('run').disabled = true;
    try {
        const res = await fetch('/api/review',{method:'POST',headers:{'Content-Type':'application/json'},
            signal:active.signal,body:JSON.stringify({source:updated,before:comparing ? original : null,ai:$('ai').checked})});
        const data = await res.json();
        if (request!==version) return;
        if (!res.ok) $('results').replaceChildren(el('p', data.detail || 'Cannot review this file.', 'empty bad'));
        else display(data);
    } catch (e) {
        if (request===version) invalidate('Could not reach PatchLens. Restart the local server.');
    } finally {
        if (request===version) $('run').disabled = false;
    }
}
function loadSample() {
    const sample = samples[$('example').value];
    $('file').textContent = sample[0];
    original = sample[1];
    updated = sample[2];
    comparing = Boolean(original);
    $('ai').checked = false;
    showTab(false);
    if (updated) run();
    else invalidate('Paste code in the editor and run a review.');
}
editor.oninput = () => {
    if (onOriginal) original = editor.value;
    else updated = editor.value;
    invalidate();
};
editor.onscroll = () => { $('numbers').scrollTop = editor.scrollTop; };
editor.onkeyup = editor.onclick = position;
$('example').onchange = $('reset').onclick = loadSample;
$('compare').onclick = () => { comparing = !comparing; showTab(false); invalidate(); };
$('before').onclick = () => showTab(true);
$('after').onclick = () => showTab(false);
$('ai').onchange = () => invalidate('Run review to apply the AI setting.');
$('run').onclick = run;
document.onkeydown = e => {
    if ((e.metaKey || e.ctrlKey) && e.key==='Enter' && !$('run').disabled) run();
};
$('rules').onclick = () => document.querySelector('dialog').showModal();
$('close').onclick = () => document.querySelector('dialog').close();
$('copy').onclick = async () => {
    if (!report) return;
    const rows = ['## PatchLens · '+$('file').textContent,
                  report.findings.length+' rule finding(s)'+(comparing?' on changed lines':'')];
    // Keep untrusted model text in plain, single-line Markdown code spans.
    function addNote(note) {
        if (!note) return;
        const plain = text => text.replace(/[`@<>\r\n]/g,' ').replace(/ +/g,' ').trim();
        if (note.status === 'ready') {
            rows.push('  - '+explanationLabel(note)+': `'+plain(note.observation)+'`');
        } else if (note.code) {
            rows.push('  - Local AI: '+note.status);
            if (note.rule_explanation) rows.push('  - Rule-based explanation: '+plain(note.rule_explanation));
        }
        if (note.rule_test) rows.push('  - Rule-based test: '+note.rule_test);
        else if (note.test) rows.push('  - AI test idea: `'+plain(note.test)+'`');
    }
    report.findings.forEach((f,i) => {
        rows.push('- L'+f.line+' '+f.code+' '+f.title+'. '+f.fix);
        addNote(noteFor(report,i));
    });
    if (!report.findings.length) addNote(report.ai);
    try {
        await navigator.clipboard.writeText(rows.join('\n'));
        $('copy').textContent='Copied!';
    } catch { $('copy').textContent='Clipboard blocked'; }
    setTimeout(()=>{$('copy').textContent='Copy report';},1800);
};
loadSample();
