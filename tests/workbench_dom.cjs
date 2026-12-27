// Shared DOM stand-ins. These check handler behaviour, not browser rendering.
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

function mount(request) {
    const ui = Object.fromEntries([...asset('index.html').matchAll(/\bid="([^"]+)"/g)]
        .map(m => [m[1], new Element()]));
    ui.example.value = 'cart';
    ui.ruleDialog.showModal = () => { ui.ruleDialog.open = true; };
    ui.ruleDialog.close = () => { ui.ruleDialog.open = false; };
    const document = {getElementById: id => ui[id], createElement: () => new Element()};
    const state = {confirm:false, requests:[], document, ui};
    const navigator = {clipboard:{writeText: async text => { state.copied = text; }}};
    const fetch = (path, options) => request(path, options, state);
    vm.runInNewContext(asset('app.js'), {document, fetch, AbortController, navigator, setTimeout:()=>{},
        window:{confirm:()=>state.confirm}, getComputedStyle:()=>({lineHeight:'26px'})});
    return state;
}

module.exports = {Element, mount};
