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
const delivery = `def delivery_fee(order_total):
    """Delivery is free for orders of 500 or more. Otherwise the fee is 50."""
    return 0 if order_total >= 500 else 50`;
const samples = {
    cart: ['cart.py', '', cart],
    fixed: ['cart.py', '', fixed],
    diff: ['invoice.py', invoice, invoice + '\n\n\ndef unit_price(amount):\n    return amount / 0'],
    delivery: ['delivery.py', delivery, delivery.replace('>=', '>')],
    own: ['snippet.py', '', '']
};
let original, updated, comparing, onOriginal, active, report, showingAI = false, version = 0;
function el(type, text, className='') {
    const node = document.createElement(type);
    node.textContent = text;
    node.className = className;
    return node;
}
let rules = {};
let sampleId, severity = 'all', selected = -1, entries = [];
let positions = {};
const guideRows = [];
function searchGuide() {
    const term = $('search').value.trim().toLowerCase();
    let count = 0;
    for (const {row, text} of guideRows) {
        row.hidden = !text.includes(term);
        if (!row.hidden) count++;
    }
    $('help').hidden = Boolean(term);
    $('matches').textContent = !guideRows.length ? '' : count ? count + (count===1 ? ' rule' : ' rules') : 'No matches';
    $('ruleDialog').scrollTop = 0;
}
$('search').oninput = searchGuide;
async function loadWorkbench() {
    try {
        const res = await fetch('/api/workbench');
        if (!res.ok) throw new Error();
        const data = await res.json();
        rules = data.rules;
        $('ruleCount').textContent = Object.keys(rules).length + ' rules · Python only';
        for (const [code, rule] of Object.entries(rules)) {
            const row = el('p','');
            row.append(el('b',code+' · '+rule.title),el('br',''),el('span',rule.reason+' '+rule.fix));
            $('guide').append(row);
            guideRows.push({row, text: [code,rule.title,rule.reason,rule.fix].join(' ').toLowerCase()});
        }
        searchGuide();
        for (const [id, title] of [['report','Student report · 50 lines'],['corrected','Corrected report · 50 lines']]) {
            samples[id] = ['report.py','',data.examples[id]];
            const option = el('option',title);
            option.value = id;
            $('example').append(option);
        }
    } catch {
        $('guide').textContent = 'Could not load the guide or extra examples. Restart the server and reload.';
    }
}
function position() {
    const rows = editor.value.slice(0, editor.selectionStart).split('\n');
    $('position').textContent = 'Ln ' + rows.length + '  Col ' + (rows.at(-1).length + 1);
}
function numbers() {
    const length = editor.value.split('\n').length;
    const visible = showingAI ? report?.suggestions?.findings : report?.findings;
    const hits = new Set(onOriginal ? [] : visible?.filter(matchesSeverity).map(f => f.line));
    const comparisons = new Set(onOriginal ? [] : (report?.boundaries || report?.probes || []).map(note => note.line));
    if (!onOriginal) for (const note of report?.contracts || []) comparisons.add(note.line);
    const gutter = $('numbers');
    gutter.replaceChildren();
    for (let i=1; i<=Math.min(length,1500); i++) {
        const mark = hits.has(i) ? (showingAI ? 'ai-hit' : 'hit') : comparisons.has(i) ? 'compared' : '';
        const current = !onOriginal && entries[selected]?.line === i;
        gutter.append(el('span', i, current ? mark+' current' : mark));
    }
    $('lines').textContent = length + (length===1 ? ' line' : ' lines');
    gutter.scrollTop = editor.scrollTop;
    position();
}
function showTab(old) {
    if (onOriginal !== undefined) {
        positions[onOriginal] = [editor.selectionStart, editor.selectionEnd, editor.scrollTop, editor.scrollLeft];
    }
    onOriginal = old;
    $('tabs').hidden = !comparing;
    $('before').setAttribute('aria-pressed', String(old));
    $('after').setAttribute('aria-pressed', String(!old));
    $('compare').setAttribute('aria-pressed',String(comparing));
    editor.setAttribute('aria-label', old ? 'Original Python source' : 'Updated Python source');
    const value = old ? original : updated;
    if (editor.value !== value) editor.value = value;
    const [start, end, top, left] = positions[old] || [0, 0, 0, 0];
    editor.setSelectionRange(start, end);
    editor.scrollTop = top;
    editor.scrollLeft = left;
    numbers();
}
function jump(line) {
    if (onOriginal) showTab(false);
    const rows = editor.value.split('\n');
    if (!Number.isInteger(line) || line < 1 || line > rows.length) return;
    const start = rows.slice(0, line-1).reduce((n,s) => n+s.length+1, 0);
    editor.focus({preventScroll:true});
    editor.setSelectionRange(start,start+rows[line-1].length);
    editor.scrollTop = Math.max(0,(line-3) * parseFloat(getComputedStyle(editor).lineHeight));
    editor.scrollLeft = 0;
    $('numbers').scrollTop = editor.scrollTop;
    editor.scrollIntoView?.({block:'nearest'});
    position();
}
function matchesSeverity(item) {
    return showingAI || severity==='all' || item.severity===severity;
}
function selectFinding(index) {
    if (!entries.length) return;
    selected = (index + entries.length) % entries.length;
    const entry = entries[selected];
    entries.forEach(({node}, i) => node.setAttribute('aria-current', String(i===selected)));
    $('place').textContent = (selected+1)+' / '+entries.length;
    const box = $('results');
    // Scroll just the results pane before bringing the editor into view on phones.
    const top = entry.node.offsetTop;
    const bottom = top + entry.node.offsetHeight;
    if (top < box.scrollTop || bottom > box.scrollTop + box.clientHeight) {
        box.scrollTop = Math.max(0, top-10);
    }
    jump(entry.line);
    numbers();
}
function step(by) {
    selectFinding(selected < 0 ? (by > 0 ? 0 : -1) : selected + by);
}
$('prev').onclick = () => step(-1);
$('next').onclick = () => step(1);
$('severity').onchange = () => {
    if (!report || showingAI) return;
    severity = $('severity').value;
    display(report);
};
function resetTools() {
    copyVersion++;
    selected = -1;
    entries = [];
    $('tools').hidden = true;
    $('place').textContent = '';
    $('copy').textContent = 'Copy report';
    $('copyAI').textContent = 'Copy AI notes';
}
function showTools() {
    const rows = report.findings;
    const filtered = !showingAI && severity!=='all';
    $('tools').hidden = !entries.length;
    $('severity').hidden = showingAI;
    if (!showingAI) {
        const options = [];
        for (const [level, name] of [['all','All findings'], ['error','Errors'], ['warning','Warnings'], ['style','Style']]) {
            const n = level==='all' ? rows.length : rows.filter(item => item.severity===level).length;
            const option = el('option', name+' ('+n+')');
            option.value = level;
            option.disabled = !n;
            options.push(option);
        }
        $('severity').replaceChildren(...options);
        $('severity').value = severity;
    }
    $('prev').disabled = $('next').disabled = !entries.length;
    $('place').textContent = entries.length+' shown';
    $('copy').textContent = filtered ? 'Copy all rules' : 'Copy report';
    $('announce').textContent = showingAI ? entries.length+' AI suggestions' :
        entries.length+' of '+rows.length+' rule findings shown';
}
function explanationLabel(note) {
    return note.observation_source === 'ai_selected'
        ? 'Selected by local AI from rule explanations' : 'Local AI · Verify manually';
}
const requirementWarning = 'Check the assumed requirement. No enclosing function or module docstring was found.';
function predictionLabel(status) {
    if (status === 'consistent') return 'Predicted output matches one local calculation';
    if (status === 'conflict') return 'Predicted output conflicts with the code';
    if (status === 'local_exception') return 'Exception inferred from literal code';
    if (status === 'off_path') return 'Example skips the cited statement';
    if (status === 'no_difference') return 'Example does not demonstrate a failure';
    return 'Output not checked';
}
function testLabel(check) {
    return ['conflict','no_difference','local_exception','off_path'].includes(check) ? '' : 'Test idea · ';
}
function card(line, severity, code, title, fix, note) {
    const node = el('div','','card');
    const main = el('button','','card-main');
    node.append(main);
    const tag = el('span','','tag');
    tag.append(el('span',severity==='ai' ? 'Local AI' : severity[0].toUpperCase()+severity.slice(1),severity),
               el('strong',code), el('em','Line '+line+' ↗'));
    main.append(tag,el('b',title),el('span',fix));
    if (severity==='ai' && note?.suggestion) {
        main.append(el('span',predictionLabel(note.check),'coverage'));
        if (note.requirement) main.append(el('span',requirementWarning));
        const hint = el('span',testLabel(note.check)+note.test);
        main.append(hint);
    } else if (!note && rules[code]) {
        const section = el('details','','explanation');
        section.append(el('summary','Explanation and test idea'));
        section.append(el('strong','Rule-based explanation'),el('p',rules[code].reason),
                       el('p','Test idea · '+rules[code].test));
        node.append(section);
    } else if (note) {
        const section = el('details','','explanation');
        section.open = true;
        section.append(el('summary','Explanation and test idea'));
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
    if (severity==='ai' && !note?.suggestion) {
        main.onclick = () => jump(line);
    } else {
        const index = entries.length;
        entries.push({node, line});
        main.onclick = () => selectFinding(index);
    }
    $('results').append(node);
}
function noteFor(data, index) {
    const note = data.ai.items?.[index];
    const finding = data.findings[index];
    return note && note.index === index && note.line === finding.line && note.code === finding.code
        ? note : null;
}
function pyValue(value) {
    return typeof value === 'boolean' ? (value ? 'True' : 'False') : String(value);
}
function boundaryTitle(note) {
    const row = note.rows[1];
    if (!note.from_op) return 'At '+note.name+' = '+row.input+', the result is '+pyValue(row.updated)+'.';
    return 'At '+note.name+' = '+row.input+', the result changes from '+
        pyValue(row.original)+' to '+pyValue(row.updated)+'.';
}
function contractTitle(note) {
    return note.call+' gives '+note.calculated+' by calculation. The docstring suggests '+note.expected+'.';
}
function displayContract(note) {
    const section = el('section','','boundary');
    const tag = el('div','','tag');
    const link = el('button','Line '+note.line+' ↗');
    link.onclick = () => jump(note.line);
    tag.append(el('strong','Possible docstring mismatch'), link);
    section.append(tag, el('h3',contractTitle(note)),
        el('p',note.reason+' Check the requirement before changing the code. No code was run.'));
    $('results').append(section);
}
function displayBoundary(note) {
    const section = el('section','','boundary');
    const tag = el('div','','tag');
    const link = el('button','Line '+note.line+' ↗');
    link.onclick = () => jump(note.line);
    const diff = Boolean(note.from_op);
    tag.append(el('strong',diff ? 'Integer boundary' : 'Integer examples'),
               el('span',diff ? note.from_op+' → '+note.to_op : note.to_op), link);
    const table = el('table','');
    table.setAttribute('aria-label','Results for three integer inputs');
    const head = el('tr','');
    head.append(el('th',note.name));
    if (diff) head.append(el('th','Original'));
    head.append(el('th',diff ? 'Updated' : 'Result'));
    table.append(head);
    for (const row of note.rows) {
        const highlight = diff ? row.original !== row.updated : row.input === note.rows[1].input;
        const tr = el('tr','',highlight ? 'different' : '');
        tr.append(el('td',row.input));
        if (diff) tr.append(el('td',pyValue(row.original)));
        tr.append(el('td',pyValue(row.updated)));
        table.append(tr);
    }
    section.append(tag, el('h3',boundaryTitle(note)), table,
        el('p','Check which result the requirement specifies at equality. PatchLens calculated these examples without running your code.'));
    $('results').append(section);
}
const rejectionLabels = {
    rule_line: 'Line already flagged by a rule',
    outside_target: 'Line outside this block’s review targets',
    bad_quote: 'Missing, mismatched or insufficient quote',
    valid_index: 'Literal index is within the sequence',
    valid_decimal: 'Valid base-10 integer string',
    true_division: 'The / operator uses true division for ordinary numbers',
    constant_write: 'Assignment stores a fixed value',
    first_branch: 'The first condition can be true before later checks',
    handled_value_error: 'A direct handler catches ValueError',
    valid_unpack: 'Sequence length fits the unpacking targets',
    style_only: 'Naming or documentation advice',
    same_result: 'Test gives identical expected and actual results',
    duplicate: 'Repeated line and quote',
    malformed: 'Invalid suggestion format'
};
function scanSummary(scan) {
    if (scan.status === 'compared locally') {
        $('results').append(el('div','No AI request needed. Local checks covered every eligible line.','coverage'));
        return;
    }
    let text = 'AI bug scan · '+scan.model+' · '+scan.status;
    if (scan.skipped_boundary_lines) text += ' · Boundary lines compared locally · '+scan.skipped_boundary_lines;
    if (scan.failed_blocks) text += ' · '+scan.failed_blocks+' block'+(scan.failed_blocks===1 ? '' : 's')+' missed ('+scan.problems.join(', ')+')';
    if (scan.skipped_rule_lines) text += ' · Skipped '+scan.skipped_rule_lines+' line'+(scan.skipped_rule_lines===1 ? '' : 's')+' with rule findings';
    if (scan.problems?.includes('Ollama or model unavailable')) text += '. Check Ollama and the installed model.';
    const bar = el('div',text,'coverage');
    if (scan.rejected) {
        const details = el('details','');
        const list = el('ul','');
        for (const [reason,n] of Object.entries(scan.rejected_by_reason)) {
            list.append(el('li',rejectionLabels[reason]+' · '+n));
        }
        details.append(el('summary',scan.rejected+' rejected suggestion'+(scan.rejected===1 ? '' : 's')),list);
        bar.append(details);
    }
    $('results').append(bar);
}
function displaySuggestions(scan) {
    const box = $('results');
    if (scan.status === 'compared locally') return;
    if (!scan.findings.length) {
        const message = {
            'no changes': 'No changed code to scan.',
            'covered by rules': 'All eligible lines already have rule findings. No AI request was needed.',
            'unavailable': 'The AI scan could not complete. Rule findings are still available.'
        }[scan.status] || 'No AI suggestions to show. Run tests to check behavior.';
        box.append(el('p',message,'empty'));
        return;
    }
    box.append(el('p','PatchLens checks quotes and some numeric examples. Verify every claim and test. Copied AI notes include code excerpts.','coverage'));
    for (const item of scan.findings) {
        card(item.line,'ai','Unverified · '+item.severity,item.problem,'Evidence · '+item.evidence,
             {suggestion:true,test:item.test,check:item.prediction_check,requirement:item.check_requirement});
    }
}
function showView(scan, showAI) {
    showingAI = showAI;
    $('heading').hidden = Boolean(scan);
    $('views').hidden = !scan;
    $('copy').hidden = showAI;
    $('copyAI').hidden = !showAI;
    $('copyAI').disabled = !scan?.findings.length;
    $('ruleView').textContent = scan ? 'Rules · '+report.findings.length : 'Rules';
    $('aiView').textContent = scan ? 'AI suggestions · '+scan.findings.length : 'AI suggestions';
    $('ruleView').setAttribute('aria-pressed', String(!showAI));
    $('aiView').setAttribute('aria-pressed', String(showAI));
}
function display(data, showAI=false) {
    resetTools();
    report = data;
    const box = $('results');
    const count = data.findings.length;
    $('count').textContent = count;
    const stats = comparing && original.trim()
        ? data.changed.length + (data.changed.length===1 ? ' changed line · ' : ' changed lines · ') + data.filtered + ' hidden'
        : (comparing ? 'Blank original · Full file' : 'Full file')+' · Name checks '+($('names').checked ? 'on' : 'off');
    box.replaceChildren(el('div',stats+' · '+data.elapsed_ms+' ms','meta'));
    box.scrollTop = 0;
    showView(data.suggestions,showAI);
    numbers();
    for (const note of data.contracts || []) displayContract(note);
    for (const note of data.boundaries || data.probes || []) displayBoundary(note);
    if (data.suggestions) {
        scanSummary(data.suggestions);
        if (showAI) {
            displaySuggestions(data.suggestions);
            showTools();
            return;
        }
    }
    const ai = data.ai;
    if (ai.items) {
        const c = ai.coverage;
        let progress = 'Explanations · '+c.ai_selected+' AI-selected · '+c.rule_based+' rule-based';
        if (c.outside_limit) progress += '. AI covers up to the first '+ai.limit+' findings.';
        if (ai.status==='unavailable') progress += ' · Open Ollama and check the model is installed.';
        box.append(el('div',progress,'coverage'));
    }
    if (!count && !data.contracts?.length && !data.boundaries?.length && !data.probes?.length) {
        const n = data.suggestions?.findings.length;
        const next = n ? 'Check AI suggestions for unverified notes.' : 'Run your tests to verify behavior.';
        box.append(el('p','No static rule findings. '+next,'empty good'));
    }
    data.findings.forEach((row, i) => {
        if (!matchesSeverity(row)) return;
        card(row.line,row.severity,row.code,row.title,row.fix,noteFor(data,i));
    });
    if (!ai.items && ai.status==='ready') {
        card(ai.line,'ai','Unverified test idea',ai.observation,ai.test);
    } else if (ai.status==='compared locally') {
        box.append(el('div','The local check supplies the test cases. No AI request was needed.','coverage'));
    } else if (!ai.items && ai.status!=='off') {
        box.append(el('p','AI: '+ai.status+'. Rule results are still available. See Rule guide.','empty'));
    }
    showTools();
    $('copy').disabled = false;
}
function invalidate(message='Code changed. Run review to refresh the findings.') {
    version++;
    active?.abort();
    report = null;
    severity = 'all';
    resetTools();
    $('announce').textContent = message;
    showView(null,false);
    $('results').replaceChildren(el('p',message,'empty'));
    $('count').textContent = '–';
    $('copy').disabled = true;
    $('run').disabled = false;
    numbers();
}
async function run() {
    if (!updated.trim()) {
        invalidate('Add Python code to the updated file before reviewing.');
        return;
    }
    const mode = $('ai').value;
    invalidate(mode==='scan' ? 'Scanning for additional bugs with local AI…' :
               mode==='explain' ? 'Checking the rules and asking Ollama for explanations…' : 'Checking the updated file…');
    const request = version;
    active = new AbortController();
    $('run').disabled = true;
    try {
        const res = await fetch('/api/review',{method:'POST',headers:{'Content-Type':'application/json'},
            signal:active.signal,body:JSON.stringify({source:updated,before:comparing ? original : null,ai:mode==='explain',scan:mode==='scan',
                check_names:$('names').checked})});
        const data = await res.json();
        await workbench;
        if (request!==version) return;
        if (!res.ok) {
            const message = data.detail || 'Cannot review this file.';
            $('results').replaceChildren(el('p',message,'empty bad'));
            $('announce').textContent = message;
        } else display(data);
    } catch (e) {
        if (request===version) invalidate('Could not reach PatchLens. Restart the local server.');
    } finally {
        if (request===version) $('run').disabled = false;
    }
}
function loadSample() {
    if (edited() && !window.confirm('Discard the edits to this example? Both file versions will be reset.')) {
        $('example').value = sampleId;
        return;
    }
    sampleId = $('example').value;
    const sample = samples[sampleId];
    positions = {};
    onOriginal = undefined;
    $('edited').hidden = true;
    $('file').textContent = sample[0];
    original = sample[1];
    updated = sample[2];
    comparing = Boolean(original);
    $('ai').value = 'off';
    $('names').checked = true;
    showTab(false);
    if (updated) run();
    else invalidate('Paste code in the editor and run a review.');
}
function edited() {
    const sample = samples[sampleId];
    return sample && (sample[1] !== original || sample[2] !== updated);
}
editor.oninput = () => {
    if (onOriginal) original = editor.value;
    else updated = editor.value;
    $('edited').hidden = !edited();
    invalidate();
};
editor.onscroll = () => { $('numbers').scrollTop = editor.scrollTop; };
editor.onkeyup = editor.onclick = position;
$('example').onchange = $('reset').onclick = loadSample;
$('compare').onclick = () => { comparing = !comparing; showTab(false); invalidate(); };
$('before').onclick = () => showTab(true);
$('after').onclick = () => showTab(false);
$('names').onchange = () => invalidate('Run review to apply the name check setting.');
$('ai').onchange = () => invalidate('Run review to apply the AI setting.');
$('run').onclick = run;
document.onkeydown = e => {
    if ($('ruleDialog').open || e.isComposing) return;
    if ((e.metaKey || e.ctrlKey) && e.key==='Enter') {
        e.preventDefault();
        if (!$('run').disabled) run();
    } else if (e.key==='F8' && entries.length && !e.altKey && !e.ctrlKey && !e.metaKey) {
        e.preventDefault();
        step(e.shiftKey ? -1 : 1);
    }
};
$('rules').onclick = () => {
    $('search').value = '';
    searchGuide();
    $('ruleDialog').showModal();
};
$('close').onclick = () => $('ruleDialog').close();
$('ruleView').onclick = () => { if (report?.suggestions) display(report); };
$('aiView').onclick = () => { if (report?.suggestions) display(report,true); };

let copyVersion = 0;
async function copyRows(button, rows, label) {
    const currentReport = report;
    const token = ++copyVersion;
    try {
        await navigator.clipboard.writeText(rows.join('\n'));
        if (report !== currentReport || token !== copyVersion) return;
        button.textContent = 'Copied!';
    } catch {
        if (report !== currentReport || token !== copyVersion) return;
        button.textContent = 'Clipboard blocked';
    }
    setTimeout(() => {if (token === copyVersion) button.textContent = label;},1800);
}
function plain(text) {
    return text.replace(/[`@<>\r\n]/g,' ').replace(/ +/g,' ').trim();
}
function codeSpan(text) {
    // A longer delimiter preserves comparisons, spacing and embedded backticks.
    const ticks = '`'.repeat(1 + Math.max(0,...(text.match(/`+/g) || []).map(run => run.length)));
    return ticks+' '+text+' '+ticks;
}
$('copyAI').onclick = async () => {
    const scan = report?.suggestions;
    if (!scan?.findings.length) return;
    const rows = ['## PatchLens · Unverified AI suggestions · '+$('file').textContent,
        'Verify each claim and test. Review code excerpts for private data before sharing.',
        'Scan status · '+scan.status+' · '+scan.findings.length+' suggestion'+(scan.findings.length===1 ? '' : 's')+' · '+scan.rejected+' rejected'];
    for (const item of scan.findings) {
        rows.push('- L'+item.line+' · '+item.severity+' · '+codeSpan(item.problem),
                  '  - Evidence · '+codeSpan(item.evidence),
                  '  - '+predictionLabel(item.prediction_check),
                  '  - '+testLabel(item.prediction_check)+codeSpan(item.test));
        if (item.check_requirement) rows.push('  - '+requirementWarning);
    }
    await copyRows($('copyAI'),rows,'Copy AI notes');
};
$('copy').onclick = async () => {
    if (!report) return;
    const rows = ['## PatchLens · '+$('file').textContent,
                  report.findings.length+' rule finding(s)'+(comparing && original.trim()?' on changed lines':'')];
    for (const note of report.contracts || []) {
        rows.push('- L'+note.line+' Possible docstring mismatch · '+codeSpan(contractTitle(note))+' '+note.reason);
    }
    for (const note of report.boundaries || []) {
        rows.push('- L'+note.line+' Integer boundary · '+codeSpan(note.from_op+' → '+note.to_op)+
                  ' · '+codeSpan(boundaryTitle(note))+' Check the intended result at equality.');
        for (const row of note.rows) {
            rows.push('  - Input '+row.input+' · original '+pyValue(row.original)+' · updated '+pyValue(row.updated));
        }
    }
    for (const note of report.probes || []) {
        rows.push('- L'+note.line+' Integer examples · '+codeSpan(boundaryTitle(note))+
                  ' Check the intended result at equality.');
        for (const row of note.rows) {
            rows.push('  - Input '+row.input+' · result '+pyValue(row.updated));
        }
    }
    // Keep untrusted model text in plain, single-line Markdown code spans.
    function addNote(note) {
        if (!note) return;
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
        const note = noteFor(report,i);
        if (!note && rules[f.code]) {
            rows.push('  - Rule-based explanation: '+rules[f.code].reason);
            rows.push('  - Rule-based test: '+rules[f.code].test);
        } else addNote(note);
    });
    if (!report.findings.length) addNote(report.ai);
    await copyRows($('copy'),rows,severity==='all' ? 'Copy report' : 'Copy all rules');
};
const workbench = loadWorkbench();
loadSample();
