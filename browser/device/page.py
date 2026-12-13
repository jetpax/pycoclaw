"""
The script PFC runs in a browser tab, so that the page does the reducing.

A page's HTML or accessibility tree runs to hundreds of kilobytes, more than the board
takes in one message. So tools/browser_tools.py sends this script to the tab (through the
debugger's Runtime.evaluate, in a script world of its own that the page's scripts can't
see), and what comes back is already small: a list of the page's fields, buttons and
links with a ref each, or its prose cut to a limit. The refs stay in the page, so a later
click or type finds the same element.

It only looks. Clicks and typing are the debugger's own input commands, which a page
takes as real ones, and a password field's value never leaves the page.

__pfc is made once per page and kept, so a ref from one call is there for the next.
"""

JS = r"""
(() => {
if (globalThis.__pfc) return;
const SEL = 'a[href],button,input:not([type=hidden]),textarea,select,summary,[contenteditable=""],[contenteditable="true"],[contenteditable="plaintext-only"],[role=button],[role=link],[role=textbox],[role=searchbox],[role=checkbox],[role=radio],[role=combobox],[role=menuitem],[role=tab],[role=switch],[role=option]';
const HEAD = 'h1,h2,h3';
const INPUTS = {checkbox: 'checkbox', radio: 'radio', submit: 'button', button: 'button', reset: 'button', image: 'button', file: 'button', range: 'slider', search: 'searchbox'};
const TAGS = {A: 'link', BUTTON: 'button', TEXTAREA: 'textbox', SELECT: 'combobox', SUMMARY: 'button'};
const clean = (s, n) => { s = (s || '').replace(/\s+/g, ' ').trim(); return s.length > n ? s.slice(0, n - 1) + '…' : s; };
const shown = el => {
  const r = el.getBoundingClientRect();
  if (r.width < 2 || r.height < 2) return false;
  const s = el.ownerDocument.defaultView.getComputedStyle(el);
  return s.visibility !== 'hidden' && s.display !== 'none' && !el.closest('[aria-hidden="true"],[hidden],[inert]');
};
const byIds = (el, attr) => (el.getAttribute(attr) || '').split(/\s+/).map(id => id && el.ownerDocument.getElementById(id)).filter(Boolean).map(n => n.textContent).join(' ');
const editable = el => el.hasAttribute('contenteditable') && el.getAttribute('contenteditable') !== 'false';
const role = el => el.getAttribute('role') || (editable(el) ? 'textbox' : TAGS[el.tagName] || (el.tagName === 'INPUT' ? INPUTS[el.type] || 'textbox' : el.tagName.toLowerCase()));
const name = el => clean(
  el.getAttribute('aria-label') || byIds(el, 'aria-labelledby') ||
  (el.labels && el.labels[0] && el.labels[0].innerText) ||
  el.getAttribute('placeholder') || el.getAttribute('alt') || el.getAttribute('title') ||
  (el.matches('input[type=submit],input[type=button],input[type=reset]') && el.value) ||
  (editable(el) || el.matches('textarea,input,select') ? '' : el.innerText) ||
  (el.querySelector('img[alt]') || {}).alt || (el.querySelector('svg title') || {}).textContent ||
  byIds(el, 'aria-describedby') || el.getAttribute('name') || '', 80);
const walk = (root, out) => {
  for (const el of root.querySelectorAll('*')) {
    if (el.matches(SEL) || el.matches(HEAD)) out.push(el);
    if (el.shadowRoot) walk(el.shadowRoot, out);
    if (el.tagName === 'IFRAME') {
      let doc = null;
      try { doc = el.contentDocument; } catch (e) {}
      if (doc && doc.body) walk(doc, out);
    }
  }
};
const get = ref => {
  const el = api.refs.get(ref);
  return el && el.isConnected ? el : null;
};
const gone = ref => ({error: 'No element ' + ref + ' on this page now. Take a new snapshot.'});
const api = {
  refs: new Map(),
  snapshot(o) {
    o = o || {};
    const root = o.selector ? document.querySelector(o.selector) : document;
    if (!root) return 'No element matches ' + o.selector;
    const found = [];
    if (root !== document && root.matches(SEL)) found.push(root);
    walk(root, found);
    api.refs = new Map();
    let lines = [], unnamed = 0, n = 0;
    for (const el of found) {
      if (!shown(el)) continue;
      if (el.matches(HEAD)) {
        const t = clean(el.innerText, 80);
        if (t) lines.push({s: '- heading "' + t + '"'});
        continue;
      }
      const r = role(el), nm = name(el);
      const field = r === 'textbox' || r === 'searchbox' || r === 'combobox';
      if (!nm && !field) { unnamed++; continue; }
      const ref = 'e' + (++n);
      api.refs.set(ref, el);
      let s = '- ' + r + ' "' + nm + '"';
      if (field && el.type !== 'password') {
        const v = clean(el.tagName === 'SELECT' ? (el.selectedOptions[0] || {}).text : 'value' in el ? el.value : el.innerText, 80);
        if (v) s += ' value="' + v + '"';
      }
      if (el.checked || el.getAttribute('aria-checked') === 'true') s += ' [checked]';
      if (el.disabled || el.getAttribute('aria-disabled') === 'true') s += ' [disabled]';
      lines.push({s: s + ' [ref=' + ref + ']', link: r === 'link'});
    }
    const words = (o.query || '').toLowerCase().split(/\s+/).filter(Boolean);
    if (words.length) lines = lines.filter(l => words.every(w => l.s.toLowerCase().includes(w)));
    const max = o.maxChars || 8000;
    let body = lines.map(l => l.s).join('\n'), note = '';
    if (body.length > max) {
      const kept = lines.filter(l => !l.link);
      note = '\n(' + (lines.length - kept.length) + ' links left out to fit; query or selector shows them)';
      body = kept.map(l => l.s).join('\n');
      if (body.length > max) {
        body = body.slice(0, max);
        body = body.slice(0, body.lastIndexOf('\n'));
        note += '\n(cut at ' + max + ' characters)';
      }
    }
    if (unnamed) note += '\n(' + unnamed + ' controls with no name left out)';
    return 'Page: ' + clean(document.title, 120) + '\nURL: ' + location.href.slice(0, 300) + '\n' + body + note;
  },
  text(o) {
    o = o || {};
    const el = o.selector ? document.querySelector(o.selector) : document.querySelector('article') || document.querySelector('main') || document.body;
    if (!el) return 'No element matches ' + o.selector;
    const t = (el.innerText || '').replace(/[ \t]+\n/g, '\n').replace(/\n{3,}/g, '\n\n').trim();
    const max = o.maxChars || 8000;
    return t.length > max ? t.slice(0, max) + '\n(cut: ' + (t.length - max) + ' more characters)' : t;
  },
  point(ref) {
    const el = get(ref);
    if (!el) return gone(ref);
    el.scrollIntoView({block: 'center', inline: 'center', behavior: 'instant'});
    const r = el.getBoundingClientRect();
    let x = r.left + r.width / 2, y = r.top + r.height / 2, w = el.ownerDocument.defaultView;
    while (w && w !== window && w.frameElement) {
      const f = w.frameElement, fr = f.getBoundingClientRect();
      x += fr.left + f.clientLeft;
      y += fr.top + f.clientTop;
      w = w.parent;
    }
    return {x: Math.round(x), y: Math.round(y)};
  },
  ready(ref) {
    const el = get(ref);
    if (!el) return gone(ref);
    const doc = el.ownerDocument;
    if (doc.activeElement !== el && !el.contains(doc.activeElement)) el.focus();
    if (typeof el.select === 'function') el.select();
    else if (el.isContentEditable) {
      const range = doc.createRange();
      range.selectNodeContents(el);
      const sel = doc.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
    }
    return {ok: true};
  },
  choose(ref, values) {
    const el = get(ref);
    if (!el) return gone(ref);
    if (el.tagName !== 'SELECT') return {error: ref + ' is not a list of options'};
    let hit = 0;
    for (const o of el.options) {
      const on = values.includes(o.value) || values.includes(o.text.trim());
      if (on) hit++;
      if (el.multiple || on) o.selected = on;
    }
    if (!hit) return {error: 'No option of ' + ref + ' matches'};
    el.dispatchEvent(new Event('input', {bubbles: true}));
    el.dispatchEvent(new Event('change', {bubbles: true}));
    return {ok: true};
  },
};
globalThis.__pfc = api;
})();
"""
