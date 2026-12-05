// Translations for the text that app.js writes into the page after it loads (fork: French by default).
// The server already translated the page itself (art_frames/i18n.py); this file applies the same
// catalog to every text node and attribute that appears or changes later.
(function () {
  'use strict';
  const me = document.currentScript;
  if (!me) return;
  const lang = me.dataset.lang;
  const url = me.dataset.catalog;
  const ATTRIBUTES = ['title', 'placeholder', 'aria-label', 'alt', 'data-countdown-text', 'data-countdown-done',
    'data-preview-label-text', 'data-confirm', 'data-step-text', 'data-drag-hint'];
  const SKIP = new Set(['SCRIPT', 'STYLE', 'TEXTAREA', 'PRE', 'CODE']);
  const SPACE = /\s+/g;
  const RANGE = /\b(1[0-2]|0?[1-9])(?::([0-5]\d))? to (1[0-2]|0?[1-9])(?::([0-5]\d))? ?(AM|PM)\b/g;
  const TIME = /\b(1[0-2]|0?[1-9])(?::([0-5]\d))? ?(AM|PM)\b/g;
  let exact = new Map();
  let patterns = [];

  const pad = (n) => String(n).padStart(2, '0');
  const hour24 = (h, p) => (Number(h) % 12) + (p === 'PM' ? 12 : 0);

  function clock24(text) {
    text = text.replace(RANGE, (all, h1, m1, h2, m2, p) => {
      const end = hour24(h2, p);
      let start = hour24(h1, p);
      if (start > end) start = hour24(h1, p === 'PM' ? 'AM' : 'PM');
      return `${pad(start)}:${m1 || '00'} à ${pad(end)}:${m2 || '00'}`;
    });
    return text.replace(TIME, (all, h, m, p) => `${pad(hour24(h, p))}:${m || '00'}`);
  }

  const escape = (s) => s.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');

  function compile(source) {
    const names = [];
    let last = 0, out = '';
    const re = /\{([a-zA-Z_][a-zA-Z0-9_]*)(?::(n))?\}/g;
    let m;
    while ((m = re.exec(source))) {
      out += escape(source.slice(last, m.index));
      names.push(m[1]);
      out += m[2] ? '(-?\\d+(?:[.,]\\d+)?)' : '([\\s\\S]+?)';
      last = m.index + m[0].length;
    }
    out += escape(source.slice(last));
    // Little fixed text ("{a} at {b}") would match whole English sentences: its values must be short.
    const loose = source.replace(re, '').replace(/\s/g, '').length < 8;
    return { re: new RegExp('^' + out + '$'), names, loose };
  }

  function lookup(text, depth) {
    const key = text.replace(SPACE, ' ').trim();
    if (!key) return null;
    if (exact.has(key)) return exact.get(key);
    if (depth > 3) return null;
    for (const p of patterns) {
      const m = key.match(p.re);
      if (!m) continue;
      if (p.loose && m.slice(1).some((v) => v.length > 30 || v.trim().split(/\s+/).length > 3 || v.includes('. '))) continue;
      const values = {};
      p.names.forEach((name, i) => { values[name] = lookup(m[i + 1], depth + 1) ?? m[i + 1]; });
      // A name, a number or a known word only: never a piece of an English sentence.
      const nameLike = (raw, done) => /\d/.test(raw) || done !== raw
        || (!/[.!?,]\s*$/.test(raw) && raw.split(/\s+/).filter((w) => /^[a-z]/.test(w)).length <= 1);
      if (p.loose && !p.names.every((name, i) => nameLike(m[i + 1], values[name]))) continue;
      return p.target.replace(/\{([a-zA-Z_][a-zA-Z0-9_]*)(?::n)?\}/g, (all, name) => values[name] ?? all);
    }
    return null;
  }

  function translate(text) {
    if (!text || !text.trim()) return text;
    const start = text.match(/^\s*/)[0];
    const end = text.match(/\s*$/)[0];
    const core = text.trim();
    const fixed = clock24(core);
    let found = lookup(fixed, 0);
    if (found === null && sentences(fixed).length > 1) {
      const parts = sentences(fixed).map((part) => lookup(part, 0));
      if (parts.some((part) => part !== null)) found = parts.map((part, i) => part ?? sentences(fixed)[i]).join(' ');
    }
    if (found === null) {
      for (const separator of [' · ', ': ']) {
        if (!fixed.includes(separator)) continue;
        const parts = fixed.split(separator), done = parts.map((part) => lookup(part, 0));
        if (done.some((part) => part !== null)) {
          found = parts.map((part, i) => done[i] ?? part).join(separator === ': ' ? ' : ' : separator);
          break;
        }
      }
    }
    if (found === null && fixed !== core) found = fixed;
    return found === null ? text : start + found + end;
  }

  function skipped(node) {
    for (let el = node.parentElement; el; el = el.parentElement) {
      if (SKIP.has(el.tagName) || el.isContentEditable) return true;
    }
    return false;
  }

  function textNode(node) {
    if (skipped(node)) return;
    const next = translate(node.nodeValue);
    if (next !== node.nodeValue) node.nodeValue = next;
  }

  function element(el) {
    if (SKIP.has(el.tagName)) return;
    for (const name of ATTRIBUTES) {
      const value = el.getAttribute(name);
      if (value) {
        const next = translate(value);
        if (next !== value) el.setAttribute(name, next);
      }
    }
    if (el.tagName === 'INPUT' && /^(submit|button)$/i.test(el.type) && el.value) {
      const next = translate(el.value);
      if (next !== el.value) el.value = next;
    }
  }

  function walk(root) {
    if (root.nodeType === Node.TEXT_NODE) { textNode(root); return; }
    if (root.nodeType !== Node.ELEMENT_NODE) return;
    element(root);
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    let node;
    while ((node = walker.nextNode())) {
      if (node.nodeType === Node.TEXT_NODE) textNode(node); else element(node);
    }
  }

  const sentences = (text) => text.trim().split(/(?<=[.!?])\s+(?=[A-Z«“"ÀÉÈ])/).filter(Boolean);

  function start(data) {
    exact = new Map(Object.entries(data.exact || {}).map(([k, v]) => [k.replace(SPACE, ' ').trim(), v]));
    // Each sentence of a translated description, as the server does.
    for (const [key, value] of [...exact]) {
      const ours = sentences(key), theirs = sentences(value);
      if (ours.length > 1 && ours.length === theirs.length) {
        ours.forEach((sentence, i) => {
          if (!exact.has(sentence)) exact.set(sentence, theirs[i]);
          const rest = ours.slice(i).join(' ');
          if (!exact.has(rest)) exact.set(rest, theirs.slice(i).join(' '));
        });
      }
    }
    patterns = (data.patterns || []).map(([source, target]) => ({ ...compile(source), target }));
    // Messages that app.js shows with alert() or confirm() go through the same catalog.
    const ask = window.confirm.bind(window);
    const tell = window.alert.bind(window);
    window.confirm = (text) => ask(translate(String(text)));
    window.alert = (text) => tell(translate(String(text)));
    walk(document.body);
    new MutationObserver((records) => {
      for (const r of records) {
        if (r.type === 'characterData') textNode(r.target);
        else if (r.type === 'attributes') element(r.target);
        else r.addedNodes.forEach(walk);
      }
    }).observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true,
      attributeFilter: ATTRIBUTES });
  }

  function load() {
    fetch(url, { credentials: 'same-origin' }).then((r) => (r.ok ? r.json() : {})).then(start).catch(() => {});
  }
  if (document.body) load(); else document.addEventListener('DOMContentLoaded', load);
})();
