/* EDITH – command-center interface. Talks to the local Python engine (edith_core/server.py). */
'use strict';

const TOKEN = document.querySelector('meta[name="edith-token"]').content;
const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const PROVIDERS = {
  edith: { name: 'EDITH', short: 'EDITH' },
  ollama: { name: 'Local model', short: 'Local' },
  gemini: {
    name: 'Gemini', short: 'Gemini',
    steps: ['Go to aistudio.google.com/apikey and sign in with Google.', 'Click "Create API key".', 'Copy the key and paste it below.'],
    note: 'Gemini has a free tier with low limits. On the free tier, Google may use your messages to improve its products.',
  },
  anthropic: {
    name: 'Claude', short: 'Claude',
    steps: ['Go to console.anthropic.com and sign in.', 'Open "API Keys" and click "Create Key".', 'Copy the key and paste it below.'],
    note: 'Claude API use is billed per message and is separate from a Claude Pro subscription.',
  },
  openai: {
    name: 'ChatGPT', short: 'ChatGPT',
    steps: ['Go to platform.openai.com/api-keys and sign in.', 'Click "Create new secret key".', 'Copy the key and paste it below.'],
    note: 'OpenAI API use is billed per message and is separate from a ChatGPT Plus subscription.',
  },
};
const CLOUDS = ['gemini', 'anthropic', 'openai'];
const MODES = {
  auto: { title: 'Auto (recommended)', desc: 'EDITH answers on this laptop and hands a question to the backup brain only when the local model can\'t do it.' },
  ollama: { title: 'Local only', desc: 'Everything stays on this laptop. Nothing is ever sent to the cloud.' },
  gemini: { title: 'Always Gemini', desc: 'Every message goes to Google Gemini.' },
  anthropic: { title: 'Always Claude', desc: 'Every message goes to Anthropic Claude.' },
  openai: { title: 'Always ChatGPT', desc: 'Every message goes to OpenAI ChatGPT.' },
};

const RECOMMENDED = [
  { id: 'llama3.2:3b', size: '2 GB', what: 'Fastest, everyday chat' },
  { id: 'qwen3:4b', size: '2.5 GB', what: 'Smarter, maths and code' },
  { id: 'gemma3:4b', size: '3.3 GB', what: 'Can look at images' },
  { id: 'qwen2.5-coder:7b', size: '4.7 GB', what: 'Best for coding, slower' },
];

const JOBS = { chat: 'Everyday chat', code: 'Coding', reason: 'Maths and reasoning', vision: 'Pictures' };
const JOB_SHORT = { chat: 'chat', code: 'coding', reason: 'maths', vision: 'pictures' };
const localName = () => (state.settings?.models.ollama === 'auto' ? 'Auto, picks per job' : state.settings?.models.ollama);

const SUGGESTIONS = [
  { title: 'Explain a topic', text: 'Explain how photosynthesis works, like I\'m in class 10.' },
  { title: 'Fix my code', text: 'Help me find the bug in this Python code:\n\n' },
  { title: 'Read a PDF', text: 'Summarize the attached PDF in 5 key points.' },
  { title: 'Plan my studies', text: 'Make me a 2-week study plan for my exams. Ask me what subjects I have first.' },
];

const TEXT_EXT = /\.(txt|md|markdown|csv|tsv|json|jsonl|xml|yaml|yml|toml|ini|cfg|conf|log|html?|css|scss|js|mjs|cjs|jsx|ts|tsx|py|ipynb|java|kt|c|h|cpp|hpp|cc|cs|go|rs|rb|php|swift|m|r|sql|sh|bash|ps1|bat|cmd|lua|pl|dart|vue|svelte|tex|srt|vtt|env|gitignore)$/i;
const SERVER_EXT = /\.(pdf|docx|docm|pptx|pptm|doc|ppt|xls|xlsx|xlsm)$/i;
const IMAGE_TYPES = ['image/png', 'image/jpeg', 'image/webp', 'image/gif'];

const state = {
  view: 'dashboard', settings: null, status: null, dash: null, chats: [], chat: null,
  models: {}, pending: [], streaming: null, stickToBottom: true,
  features: null, voice: null, tasks: {}, listening: false,
  todos: [], study: null, alarms: [],
};
const isLocalEdition = () => state.status?.edition === 'local';
const isWeb = () => state.status?.edition === 'web';

const els = {
  messages: $('#messages'), input: $('#input'), composer: $('#composer'), sendBtn: $('#sendBtn'),
  fileInput: $('#fileInput'), attachments: $('#attachments'), mode: $('#modeSelect'), model: $('#modelSelect'),
  toast: $('#toast'), drop: $('#dropOverlay'), chatList: $('#chatList'),
};

/* ================================================================ helpers */

async function api(path, { method = 'GET', body, raw, signal } = {}) {
  const opts = { method, headers: { 'X-Edith-Token': TOKEN }, signal };
  if (body !== undefined) { opts.body = JSON.stringify(body); opts.headers['Content-Type'] = 'application/json'; }
  if (raw !== undefined) { opts.body = raw; opts.headers['Content-Type'] = 'application/octet-stream'; }
  const res = await fetch(path, opts);
  if (!res.ok) {
    let msg = `Request failed (${res.status})`;
    try { msg = (await res.json()).error || msg; } catch (_) { /* not JSON */ }
    throw new Error(msg);
  }
  return res;
}
const getJSON = async (path) => (await api(path)).json();
const sendJSON = async (path, method, body) => (await api(path, { method, body })).json();

async function readStream(res, onEvent) {
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let nl;
    while ((nl = buffer.indexOf('\n')) >= 0) {
      const line = buffer.slice(0, nl).trim();
      buffer = buffer.slice(nl + 1);
      if (line) onEvent(JSON.parse(line));
    }
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer));
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (v == null || v === false) continue;
    if (k === 'class') node.className = v;
    else if (k === 'text') node.textContent = v;
    else if (k.startsWith('on')) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v === true ? '' : v);
  }
  for (const c of children.flat()) if (c != null && c !== false) node.append(c);
  return node;
}

function icon(name, cls = 'ic') {
  const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg');
  s.setAttribute('class', cls);
  s.setAttribute('aria-hidden', 'true');
  const u = document.createElementNS('http://www.w3.org/2000/svg', 'use');
  u.setAttribute('href', `#i-${name}`);
  s.append(u);
  return s;
}

let toastTimer;
function toast(message, kind = '') {
  els.toast.textContent = message;
  els.toast.className = 'toast ' + kind;
  els.toast.hidden = false;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { els.toast.hidden = true; }, kind === 'error' ? 6000 : 2800);
}

async function copyText(text) {
  try { await navigator.clipboard.writeText(text); return true; } catch (_) {
    const ta = el('textarea', { style: 'position:fixed;opacity:0' }); ta.value = text;
    document.body.append(ta); ta.select();
    const ok = document.execCommand('copy'); ta.remove(); return ok;
  }
}

function formatBytes(n) {
  if (!n) return '';
  if (n > 1e9) return (n / 1e9).toFixed(1) + ' GB';
  if (n > 1e6) return (n / 1e6).toFixed(0) + ' MB';
  return Math.max(1, Math.round(n / 1e3)) + ' KB';
}

function timeAgo(ts) {
  const s = Math.max(0, (Date.now() - ts) / 1000);
  if (s < 60) return 'just now';
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  return new Date(ts).toLocaleDateString(undefined, { day: 'numeric', month: 'short' });
}

const plural = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const mode = () => state.settings?.provider || 'auto';
const modelProvider = () => (mode() === 'auto' ? 'ollama' : mode());
const backup = () => state.status?.backup || '';
const localReady = () => !!(state.status?.ollama.running && state.status.ollama.models);

/* ================================================================ markdown */

marked.setOptions({ gfm: true, breaks: false });

function splitThink(text) {
  const start = text.indexOf('<think>');
  if (start === -1) {
    const end = text.indexOf('</think>');            // some models drop the opening tag: everything before is thinking
    return end === -1 ? { thinking: '', answer: text } : { thinking: text.slice(0, end), answer: text.slice(end + 8) };
  }
  const end = text.indexOf('</think>', start);
  if (end === -1) return { thinking: text.slice(start + 7), answer: text.slice(0, start) };
  return { thinking: text.slice(start + 7, end), answer: text.slice(0, start) + text.slice(end + 8) };
}

/* Maths: $...$ or \(...\) inline, $$...$$ or \[...\] on their own line, drawn with KaTeX (bundled, works offline).
   The formulas are taken out before markdown runs (so _ and * inside them survive) and put back afterwards. */
function takeOutMath(src) {
  const maths = [];
  const keep = (tex, display) => { maths.push({ tex: tex.trim(), display }); return `EDITHMATH${maths.length - 1}X`; };   // formulas on their own line are shown as blocks by CSS
  // leave code alone: fenced blocks and `inline code`
  const parts = (src || '').split(/(```[\s\S]*?(?:```|$)|`[^`\n]*`)/);
  const out = parts.map((part, i) => {
    if (i % 2 === 1) return part;
    return part
      .replace(/\$\$([\s\S]+?)\$\$/g, (_, t) => keep(t, true))
      .replace(/\\\[([\s\S]+?)\\\]/g, (_, t) => keep(t, true))
      .replace(/\\\(([\s\S]+?)\\\)/g, (_, t) => keep(t, false))
      // $x^2$ but not prices: no space just inside the $ signs, and no digit right after the closing one
      .replace(/(^|[^\\$\w])\$(?!\s)([^$\n]{1,400}?)(?<![\s\\])\$(?![\d$])/g, (_, pre, t) => pre + keep(t, false))
      // small models often write $ (x + \frac{n}{4}) $ with spaces: allow that when what's inside is clearly maths
      .replace(/(^|[^\\$\w])\$\s+([^$\n]{1,400}?)\s+\$(?![\d$])/g, (all, pre, t) => (looksLikeMath(t) ? pre + keep(t, false) : all))
      // plain-text maths a small model wrote without $ signs, like e^(-((x-μ)^2)/(2σ^2)): draw it properly too
      .split('\n').map((line) => plainMathLine(line, keep)).join('\n')
      // lim_{n→∞} or ∏_{k=1} left outside $ signs: keep the _ from starting italics
      .replace(/(^|[^\\])_\{/g, '$1\\_{');
  }).join('');
  return { text: out, maths };
}

/* ---- plain-text maths -> LaTeX. Small models sometimes ignore the LaTeX rule and write f(x) = (1/σ√(2π)) * e^(...).
   Only stretches with a power, root, integral or sum are changed, so dates (21/12/2026), "24/7", paths and words stay. */
const TEX_SYMBOL = { 'α': '\\alpha', 'β': '\\beta', 'γ': '\\gamma', 'δ': '\\delta', 'ε': '\\varepsilon', 'θ': '\\theta',
  'λ': '\\lambda', 'μ': '\\mu', 'π': '\\pi', 'ρ': '\\rho', 'σ': '\\sigma', 'τ': '\\tau', 'φ': '\\phi', 'ω': '\\omega',
  'Δ': '\\Delta', 'Σ': '\\Sigma', 'Ω': '\\Omega', 'Φ': '\\Phi', '∞': '\\infty', '±': '\\pm', '×': '\\times', '·': '\\cdot',
  '≤': '\\le', '≥': '\\ge', '≠': '\\ne', '≈': '\\approx', '→': '\\to', '∂': '\\partial', '∇': '\\nabla', '∫': '\\int',
  '∑': '\\sum', '∏': '\\prod' };
const TEX_FUNC = /^(sin|cos|tan|cot|sec|csc|sinh|cosh|tanh|log|ln|exp|lim|max|min|det|arcsin|arccos|arctan)$/;
const PLAIN_TOKEN = /^[A-Za-z0-9α-ωΑ-Ω∞√∫∑∏±×·≤≥≠≈→∂∇()[\]{}+\-*/^_=<>.,!']+$/;
const PLAIN_STRONG = /\^|√|sqrt\(|∫|∑|∏/;

function plainMathToken(tok) {
  if (!PLAIN_TOKEN.test(tok) || /\*\*|__|:\/\/|^www\./.test(tok) || /^\*.*\*$/.test(tok)) return false;
  if (/^[A-Za-z]+$/.test(tok)) return tok.length === 1 ? !/^[aAI]$/.test(tok) : TEX_FUNC.test(tok);
  for (const word of tok.match(/[A-Za-z]{3,}/g) || []) if (!TEX_FUNC.test(word) && word !== 'sqrt') return false;   // real words end a formula
  return !/^[.,!']+$/.test(tok);
}

function plainMathLine(line, keep) {
  if (!PLAIN_STRONG.test(line)) return line;
  const lead = (line.match(/^(\s*(?:[-*+]\s+|\d+[.)]\s+|#{1,6}\s+|>\s*)*)/) || [''])[0];
  const parts = line.slice(lead.length).split(/(\s+)/);
  const out = [];
  let span = [];
  const flush = () => {
    if (!span.length) return;
    let gap = '';                                         // spaces after the formula stay after it
    while (span.length && /^\s+$/.test(span[span.length - 1])) gap = span.pop() + gap;
    let text = span.join('');
    let tail = '';
    for (;;) {                                            // trailing full stop or comma, and a ")" that closes nothing
      const m = text.match(/[.,;:?]+$/);
      if (m) { tail = m[0] + tail; text = text.slice(0, -m[0].length); continue; }
      if (text.endsWith(')') && (text.match(/\)/g) || []).length > (text.match(/\(/g) || []).length) { tail = ')' + tail; text = text.slice(0, -1); continue; }
      break;
    }
    let head = '';
    while (text.startsWith('(') && (text.match(/\(/g) || []).length > (text.match(/\)/g) || []).length) { head += '('; text = text.slice(1); }
    const whole = !lead.trim() && out.every((x) => !x.trim()) && !tail.replace(/[.,]/g, '') && !head;
    if (PLAIN_STRONG.test(text) && text.length >= 3) {
      const tex = plainToTex(text);
      out.push(head + (tex ? keep(tex, whole && text.length > 24) : text) + tail + gap);
    } else out.push(head + text + tail + gap);
    span = [];
  };
  for (const part of parts) {
    if (/^\s+$/.test(part)) { if (span.length) span.push(part); else out.push(part); continue; }
    if (plainMathToken(part.replace(/[.,;:?]+$/, ''))) span.push(part);
    else { flush(); out.push(part); }
  }
  flush();
  return lead + out.join('');
}

// A small parser: (a)/(b) and a/bc become fractions, ^(..) and _(..) become powers and subscripts, √(..) a root.
function plainToTex(src) {
  let i = 0;
  const strip = (a) => (a.group ? a.inner : a.tex);
  function atom(bare) {                                  // bare: no powers of its own (the operand of ^ or _)
    const c = src[i];
    let t = null;
    if (c === undefined) return null;
    if (c === '(' || c === '[' || c === '{') {
      const close = { '(': ')', '[': ']', '{': '}' }[c];
      i++;
      const r = expr(close);
      if (src[i] === close) i++;
      const shown = c === '{' ? `{${r.tex}}` : `${c}${r.tex}${close}`;    // { } only group, like in LaTeX
      t = { group: true, inner: r.tex, shown, tex: r.onlyFrac || c === '{' ? (c === '{' ? shown : r.tex) : shown };
    } else if (c === '√') {
      i++;
      const a = atom();
      t = { tex: `\\sqrt{${a ? strip(a) : ''}}` };
    } else if (/[A-Za-z]/.test(c)) {
      let w = '';
      while (i < src.length && /[A-Za-z]/.test(src[i])) w += src[i++];
      if (w === 'sqrt' && src[i] === '(') { const a = atom(); t = { tex: `\\sqrt{${strip(a)}}` }; }
      else t = { tex: TEX_FUNC.test(w) ? `\\${w} ` : w };
    } else if (/[0-9.]/.test(c)) {
      let n = '';
      while (i < src.length && /[0-9.]/.test(src[i])) n += src[i++];
      t = { tex: n };
    } else if (TEX_SYMBOL[c] && !'±×·≤≥≠≈→'.includes(c)) {
      i++;
      t = { tex: TEX_SYMBOL[c] + ' ' };
    } else return null;
    if (bare) return t;
    for (;;) {                                             // powers, subscripts and n!
      if ((src[i] === '^' || src[i] === '_') && src[i + 1] !== undefined) {
        const op = src[i++];
        let sign = '';
        if (src[i] === '-' || src[i] === '+') sign = src[i++];
        const a = atom(true);
        t = { tex: `${t.group ? t.shown : t.tex}${op}{${sign}${a ? strip(a) : ''}}` };   // (k/n)^2 keeps its brackets
      } else if (src[i] === '!') { i++; t = { tex: t.tex + '!' }; }
      else break;
    }
    return t;
  }
  function term() {
    const parts = [];
    for (let a = atom(); a; a = atom()) parts.push(a);
    return parts;
  }
  const joinStrip = (parts) => (parts.length === 1 ? strip(parts[0]) : parts.map((p) => p.tex).join(''));
  function expr(close) {
    let tex = '';
    let fracs = 0, other = 0;
    while (i < src.length && src[i] !== close) {
      const parts = term();
      if (parts.length) {
        if (src[i] === '/' && src[i + 1] !== '/') {
          i++;
          const den = term();
          if (den.length) { tex += `\\frac{${joinStrip(parts)}}{${joinStrip(den)}}`; fracs++; continue; }
          tex += parts.map((p) => p.tex).join('') + '/'; other++; continue;
        }
        tex += parts.map((p) => p.tex).join(''); other++;
        continue;
      }
      const c = src[i++];
      if (c === '*') { tex += ' \\cdot '; other++; }
      else if (/\s/.test(c)) tex += ' ';
      else if (TEX_SYMBOL[c]) { tex += ` ${TEX_SYMBOL[c]} `; other++; }
      else if ('+-=<>,/!\''.includes(c)) { tex += c; other++; }
      else if (c === ')' || c === ']' || c === '}') { tex += c === '}' ? '' : c; other++; }
      else return { tex: null };
    }
    return { tex, onlyFrac: fracs === 1 && other === 0 };
  }
  try {
    const r = expr(undefined);
    return r.tex && r.tex.trim() ? r.tex.trim() : null;
  } catch (_) { return null; }
}

// "x + n", "\\frac{n}{4}", "a^2 = b" are maths; "5 and" (from "$ 5 and $ 10") is not.
function looksLikeMath(t) {
  if (/\\[a-zA-Z]+|[\^_{}]/.test(t) || /^[a-zA-Z](_?\d+)?$/.test(t.trim())) return true;
  return /(^|[^a-zA-Z])[a-zA-Z]([^a-zA-Z]|$)/.test(t) && /[+\-*/=<>]/.test(t) && !/\b(and|or|to|for|per|the|each|only)\b/i.test(t);
}

function putBackMath(root, maths) {
  if (!maths.length) return;
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  const hits = [];
  while (walker.nextNode()) if (/EDITHMATH\d+X/.test(walker.currentNode.nodeValue)) hits.push(walker.currentNode);
  for (const node of hits) {
    if (node.parentElement?.closest('code, pre')) continue;
    const frag = document.createDocumentFragment();
    node.nodeValue.split(/(EDITHMATH\d+X)/).forEach((bit) => {
      const m = bit.match(/^EDITHMATH(\d+)X$/);
      if (!m) { if (bit) frag.append(document.createTextNode(bit)); return; }
      const { tex, display } = maths[+m[1]];
      const span = document.createElement('span');
      span.className = display ? 'math-display' : 'math-inline';
      try {
        const html = window.katex ? katex.renderToString(tex, { displayMode: display, throwOnError: false, errorColor: '#9FB3C8', output: 'html', strict: false }) : null;
        if (html) span.innerHTML = DOMPurify.sanitize(html, { USE_PROFILES: { html: true, svg: true } });
        else span.textContent = display ? tex : `$${tex}$`;
      } catch (_) { span.textContent = tex; }
      frag.append(span);
    });
    // a formula alone in its paragraph is shown centred on its own line
    const p = node.parentElement;
    node.replaceWith(frag);
    if (p && p.tagName === 'P' && p.childNodes.length === 1 && p.firstChild.classList?.contains('math-display')) p.classList.add('math-para');
  }
}

function renderMarkdown(src, final) {
  const { text, maths } = takeOutMath(src);
  const html = DOMPurify.sanitize(marked.parse(text), { USE_PROFILES: { html: true } });
  const tpl = document.createElement('template');
  tpl.innerHTML = html;
  putBackMath(tpl.content, maths);
  tpl.content.querySelectorAll('pre > code').forEach((code) => {
    const pre = code.parentElement;
    const lang = ((code.className || '').match(/language-([\w+#.-]+)/) || [])[1] || '';
    if (final && window.hljs) {
      try {
        const out = lang && hljs.getLanguage(lang) ? hljs.highlight(code.textContent, { language: lang })
          : (code.textContent.length < 20000 ? hljs.highlightAuto(code.textContent) : null);
        if (out) code.innerHTML = out.value;
      } catch (_) { /* leave it plain */ }
    }
    const head = el('div', { class: 'codeblock-head' }, el('span', { text: lang || 'code' }),
      el('button', { type: 'button', class: 'copy-code', text: 'Copy' }));
    const box = el('div', { class: 'codeblock' }, head);
    pre.replaceWith(box);
    box.append(pre);
  });
  tpl.content.querySelectorAll('a').forEach((a) => { a.target = '_blank'; a.rel = 'noopener noreferrer'; });
  return tpl.content;
}

/* ================================================================ status, health, top & bottom bars */

async function refreshStatus() {
  try { state.status = await getJSON('/api/status'); } catch (_) { state.status = null; }
  renderChrome();
}

function health() {
  const s = state.status;
  if (!s) return { level: 'bad', word: 'Offline', core: 'offline', line: 'Engine stopped. Restart EDITH.' };
  const m = mode();
  if (m === 'auto' || m === 'ollama') {
    if (localReady()) return { level: 'ok', word: 'Online', core: 'idle', line: `Local brain online: ${localName() || 'ready'}` };
    const why = !s.ollama.running ? (s.ollama.installed ? 'Ollama is not running' : 'Ollama is not installed') : 'No local model downloaded';
    if (m === 'auto' && backup()) return { level: 'warn', word: 'Cloud backup', core: 'cloud', line: `${why}. Using ${PROVIDERS[backup()].name}` };
    return { level: 'bad', word: 'Offline', core: 'offline', line: why };
  }
  if (s.keys[m]?.saved) return { level: 'ok', word: 'Online', core: 'cloud', line: `Connected to ${PROVIDERS[m].name}` };
  return { level: 'bad', word: 'Needs key', core: 'offline', line: `${PROVIDERS[m].name} needs an API key` };
}

function renderChrome() {
  const h = health();
  const pill = $('#sysPill');
  pill.className = 'sys-pill ' + h.level;
  $('#sysState').textContent = h.word;
  if (!state.streaming) {
    EdithCore.setState(h.core === 'cloud' ? 'idle' : h.core);
    const cs = $('#coreStatus');
    cs.textContent = h.line;
    cs.className = 'core-status' + (h.level === 'bad' ? ' bad' : h.level === 'warn' ? ' cloud' : '');
  }
  const m = mode();
  const localModel = localName();
  const autoLocal = state.settings?.models.ollama === 'auto';
  $('#brainState').textContent = autoLocal ? (m === 'auto' || m === 'ollama' ? 'Auto: picks per job' : PROVIDERS[m].name)
    : m === 'auto' ? `Auto: ${localModel || 'local'}` : m === 'ollama' ? `Local: ${localModel || 'none'}` : PROVIDERS[m].name;
  $('#dataState').textContent = m === 'ollama' ? 'Stays on laptop' : m === 'auto' ? 'Local first' : `Sent to ${PROVIDERS[m].name}`;
  const connected = CLOUDS.filter((p) => state.status?.keys?.[p]?.saved).length + (localReady() ? 1 : 0);
  $('#brainCount').textContent = connected;
  els.mode.value = m;
  document.body.classList.toggle('edition-local', isLocalEdition());
  if (isLocalEdition()) $$('#modeSelect option').forEach((o) => { if (o.value !== 'ollama') o.remove(); });
  document.body.classList.toggle('edition-web', isWeb());
  if (isWeb()) $$('#modeSelect option').forEach((o) => { if (o.value !== 'anthropic') o.remove(); else o.textContent = 'Claude (website)'; });
  const vOn = !!state.settings?.voice_replies;
  const canSpeak = !!state.voice?.can_speak;
  $('#voiceState').textContent = !canSpeak ? 'Not set up' : vOn ? 'On' : 'Off';
  $('#voiceToggle').classList.toggle('off', !vOn || !canSpeak);
  $('#voiceIcon').setAttribute('href', vOn && canSpeak ? '#i-speaker' : '#i-mute');
  const hk = (state.settings?.hotkey || 'ctrl+alt+space').split('+').map((k) => k[0].toUpperCase() + k.slice(1)).join(' + ');
  $('#hotkeyLine').textContent = isWeb() ? (state.voice?.can_listen ? 'Click the mic to talk' : 'Voice input needs Chrome or Edge on claude.ai')
    : state.voice?.can_listen ? `Press ${hk} anywhere` : 'Voice isn\'t set up yet';
  $('#voiceLine').textContent = state.listening ? 'Listening…' : 'Talk to EDITH';
  $('#micBtn').classList.toggle('disabled', !state.voice?.can_listen);
  renderRouteLine();
}

function renderRouteLine() {
  const m = mode();
  const b = backup();
  let line;
  if (m === 'auto') line = b ? `Auto: local model first, ${PROVIDERS[b].name} as backup` : 'Auto: local model (connect a cloud brain for backup)';
  else if (m === 'ollama') line = 'Local only: nothing leaves this laptop';
  else line = `Every message goes to ${PROVIDERS[m].name}`;
  $('#routeLine').textContent = line;
  $('#modelLabel').textContent = m === 'auto' || m === 'ollama' ? 'Local model' : `${PROVIDERS[m].name} model`;
}

function tickClock() {
  const now = new Date();
  $('#dateLine').textContent = now.toLocaleDateString(undefined, { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' });
  $('#timeLine').textContent = now.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit', hour12: true }).toLowerCase();
  $('#netState').textContent = navigator.onLine ? 'Online' : 'Offline';
  tickStudy();
}

/* ================================================================ settings & brains */

async function saveSettings(patch) {
  try {
    state.settings = await sendJSON('/api/settings', 'PUT', patch);
  } catch (e) { toast(e.message, 'error'); }
}

async function loadModels(provider, { quiet = false } = {}) {
  let result = { models: [], default: '' };
  try {
    result = await getJSON(`/api/models?provider=${provider}`);
  } catch (e) {
    if (!quiet) toast(e.message, 'error');
  }
  state.models[provider] = result.models;
  const saved = state.settings.models[provider];
  const autoOk = provider === 'ollama' && saved === 'auto' && result.models.length > 1;
  if (result.models.length && !autoOk && !result.models.some((m) => m.id === saved)) {
    await saveSettings({ models: { [provider]: result.default || result.models[0].id } });
  }
  return result.models;
}

function renderModelSelect() {
  const p = modelProvider();
  const list = state.models[p] || [];
  els.model.innerHTML = '';
  if (!list.length) els.model.append(el('option', { value: '', text: p === 'ollama' ? 'No local model yet' : 'No models found' }));
  if (p === 'ollama' && list.length > 1) els.model.append(el('option', { value: 'auto', text: 'Auto: best model for each job' }));
  for (const m of list) els.model.append(el('option', { value: m.id, text: m.label }));
  els.model.value = state.settings.models[p] || list[0]?.id || '';
  if (!els.model.value && list.length) els.model.value = list[0].id;
  els.model.disabled = !list.length;
}

async function switchMode(m) {
  if (CLOUDS.includes(m) && !state.status?.keys?.[m]?.saved) {
    const ok = await askForKey(m);
    if (!ok) { els.mode.value = mode(); return; }
  }
  await saveSettings({ provider: m });
  await refreshStatus();
  await loadModels(modelProvider(), { quiet: true });
  renderModelSelect();
  renderChrome();
  if (state.view === 'brains') renderBrains();
  if (state.view === 'dashboard') renderDashboard();
  if (!state.chat?.messages.length && state.view === 'chat') renderChat();
}

function askForKey(provider) {
  return new Promise((resolve) => {
    const dlg = $('#keyDialog');
    const info = PROVIDERS[provider];
    $('#keyTitle').textContent = `Connect ${info.name}`;
    $('#keyIntro').textContent = `To use ${info.name}, I need your ${info.name} API key. Here's how to get one:`;
    const steps = $('#keySteps'); steps.innerHTML = '';
    info.steps.forEach((s) => steps.append(el('li', { text: s })));
    $('#keyNote').textContent = info.note + ' Your key is stored on this laptop in Windows Credential Manager.';
    const input = $('#keyInput'); input.value = '';
    const err = $('#keyError'); err.hidden = true;
    const saveBtn = $('#keySave'); saveBtn.disabled = false; saveBtn.textContent = 'Save and connect';
    let settled = false;
    const finish = (ok) => {
      if (settled) return; settled = true;
      $('#keyForm').onsubmit = null; $('#keyCancel').onclick = null; dlg.onclose = null;
      if (dlg.open) dlg.close();
      resolve(ok);
    };
    $('#keyCancel').onclick = () => finish(false);
    dlg.onclose = () => finish(false);
    $('#keyForm').onsubmit = async (ev) => {
      ev.preventDefault();
      const key = input.value.trim();
      if (!key) { input.focus(); return; }
      saveBtn.disabled = true; saveBtn.textContent = 'Checking the key…'; err.hidden = true;
      try {
        const r = await sendJSON('/api/keys', 'POST', { provider, key });
        state.status.keys = r.keys;
        state.models[provider] = r.models;
        if (!r.models.some((x) => x.id === state.settings.models[provider])) await saveSettings({ models: { [provider]: r.default } });
        await refreshStatus();
        toast(`${info.name} is connected.`);
        finish(true);
      } catch (e) {
        err.textContent = e.message; err.hidden = false;
        saveBtn.disabled = false; saveBtn.textContent = 'Save and connect';
      }
    };
    dlg.showModal();
    input.focus();
  });
}

/* ================================================================ views */

function showView(name) {
  state.view = name;
  $$('.view').forEach((v) => v.classList.toggle('active', v.id === `view-${name}`));
  $$('.nav-item[data-view]').forEach((b) => b.classList.toggle('active', b.dataset.view === name));
  if (name === 'dashboard') { EdithCore.start(); refreshDashboard(); }
  if (name === 'chat') { renderModelSelect(); if (!state.chat.messages.length) renderChat(); scrollToBottom(true); }
  if (name === 'brains') renderBrains();
  if (name === 'memory') fillMemory();
  if (name === 'tasks') renderTasks();
  if (name === 'settings') renderSettingsView();
  if (name === 'hardware') { loadHardware(); if (state.hw?.config.connection === 'usb') scanPorts(true); }
}

/* ---------------------------------------------------------------- dashboard */

async function refreshDashboard() {
  try { state.dash = await getJSON('/api/dashboard'); } catch (_) { return; }
  renderDashboard();
}

function renderDashboard() {
  const d = state.dash;
  if (!d) return;
  const s = state.status;
  const st = d.stats;

  // core systems
  const list = $('#sysList'); list.innerHTML = '';
  const local = s?.ollama;
  const localLine = !local ? ['Unknown', 'bad'] : !local.running ? [local.installed ? 'Ollama is not running' : 'Ollama is not installed', 'bad']
    : !local.models ? ['No model downloaded', 'warn'] : [`Online: ${localName()}`, 'ok'];
  const b = backup();
  const m = mode();
  const items = isWeb() ? [
    ['cloud', s?.keys?.anthropic?.saved ? 'violet' : 'amber', 'Brain', s?.keys?.anthropic?.saved ? 'Claude, through claude.ai' : 'Waiting for permission to ask Claude', s?.keys?.anthropic?.saved ? 'ok' : 'warn'],
    ['memory', '', 'Memory', `${plural(st.chats, 'chat')} saved in this browser`, ''],
    voiceItem(),
    ['cursor', 'dim', 'PC & Chrome control', 'Desktop versions only', ''],
    ['shield', '', 'Website demo', 'Nothing is installed on your PC', ''],
  ] : [
    ['chip', localLine[1] === 'ok' ? 'green' : localLine[1] === 'warn' ? 'amber' : 'red', 'Local brain', localLine[0], localLine[1]],
    isLocalEdition() ? ['shield', 'green', 'Cloud', 'Never used: EDITH Local', 'ok']
      : ['cloud', b ? 'violet' : 'dim', 'Backup brain', b ? `${PROVIDERS[b].name} on standby` : 'Not linked', ''],
    ['memory', '', 'Memory', `${plural(st.chats, 'chat')}, ${plural(st.messages, 'message')}`, ''],
    voiceItem(),
    pcItem(),
    hardwareItem(),
  ].filter(Boolean);
  for (const [ic, tone, title, line, cls] of items) {
    list.append(el('div', { class: 'sys-item' }, el('span', { class: `tile ${tone}` }, icon(ic)),
      el('div', {}, el('b', { text: title }), el('small', { class: cls, text: line }))));
  }

  // activity feed
  const feed = $('#feed'); feed.innerHTML = '';
  if (!d.activity.length) feed.append(el('li', { class: 'empty', text: 'Nothing yet. Activity shows up here as EDITH works.' }));
  const kinds = { system: ['bolt', '', 'System', ''], brain: ['brain', 'green', 'Brain', 'ok'], escalation: ['cloud', 'violet', 'Cloud', 'cloud'], error: ['warn', 'amber', 'Warning', 'warn'] };
  for (const a of d.activity) {
    const [ic, tone, tag, tagCls] = kinds[a.kind] || kinds.system;
    feed.append(el('li', {}, el('span', { class: `tile ${tone}` }, icon(ic)),
      el('div', {}, el('p', { text: a.text }), el('small', { text: timeAgo(a.ts) })), el('span', { class: `tag ${tagCls}`, text: tag })));
  }

  // brains
  const grid = $('#brainGrid'); grid.innerHTML = '';
  const tiles = isWeb() ? [['anthropic', 'Claude (website)']] : [['ollama', 'Local']].concat(isLocalEdition() ? [] : CLOUDS.map((p) => [p, PROVIDERS[p].name]));
  for (const [p, name] of tiles) {
    let line, cls, role = '';
    if (p === 'ollama') {
      line = !local?.running ? 'Not running' : plural(local.models, 'model');
      cls = localReady() ? 'ok' : 'warn';
      if (m === 'auto' || m === 'ollama') role = 'Primary';
    } else {
      const on = s?.keys?.[p]?.saved;
      line = on ? 'Connected' : 'Not linked'; cls = on ? 'ok' : '';
      if (m === p) role = 'Active'; else if (m === 'auto' && b === p) role = 'Backup';
    }
    const tone = p === 'ollama' ? (localReady() ? 'green' : 'amber') : (s?.keys?.[p]?.saved ? 'violet' : 'dim');
    grid.append(el('button', { type: 'button', class: 'brain-tile', onclick: async () => {
      if (p !== 'ollama' && !s?.keys?.[p]?.saved) { if (await askForKey(p)) refreshDashboard(); } else showView('brains');
    } }, el('span', { class: `tile ${tone}` }, icon(p === 'ollama' ? 'chip' : 'cloud')),
    el('div', {}, el('b', {}, name, role ? el('span', { class: 'role', text: role }) : null), el('small', { class: cls, text: line }))));
  }
  $('#brainNote').textContent = `${$('#brainCount').textContent} ready`;

  renderGauges(d.system);

  renderMemStats(st);
  renderTaskMini();

  // privacy meter
  const total = st.local_answers + st.cloud_answers;
  const pct = total ? Math.round((st.local_answers / total) * 100) : null;
  $('#privacyPct').textContent = pct == null ? '-' : `${pct}%`;
  $('#privacyArc').style.strokeDashoffset = String(201 - (201 * (pct || 0)) / 100);
  $('#privacyText').textContent = pct == null ? 'No answers yet' : 'of answers stayed on this laptop';
  $('#chatCount').textContent = st.chats;
}

function renderGauges(sys) {
  const box = $('#gauges');
  if (!box.children.length) {
    for (const k of ['cpu', 'ram', 'disk']) {
      box.append(el('div', { class: 'gauge', id: `g-${k}` }));
      const label = sys?.browser ? { cpu: 'TAB', ram: 'HEAP', disk: 'STORE' }[k] : k.toUpperCase();
      $(`#g-${k}`).innerHTML = `<svg viewBox="0 0 90 90"><circle class="track" cx="45" cy="45" r="38"/><circle class="val" cx="45" cy="45" r="38"/></svg><div class="lab"><small>${label}</small><b>-</b></div>`;
    }
  }
  if (sys?.disk_free_gb != null) $('#diskNote').textContent = `Windows drive: ${sys.disk_free_gb} GB free`;
  for (const k of ['cpu', 'ram', 'disk']) {
    const g = $(`#g-${k}`);
    const v = sys?.[k];
    $('b', g).textContent = v == null ? '-' : `${v}%`;
    $('.val', g).style.strokeDashoffset = String(238.8 - (238.8 * (v || 0)) / 100);
    g.classList.toggle('hot', (v || 0) >= 85);
  }
}

/* ---------------------------------------------------------------- brains view */

function renderBrains() {
  const s = state.status;
  const m = mode();
  const cards = $('#modeCards'); cards.innerHTML = '';
  for (const [key, info] of Object.entries(MODES)) {
    if (isLocalEdition() && key !== 'ollama') continue;
    const needsKey = CLOUDS.includes(key) && !s?.keys?.[key]?.saved;
    cards.append(el('button', { type: 'button', class: 'mode-card' + (m === key ? ' active' : ''), onclick: () => switchMode(key) },
      el('span', { class: 'radio' }), el('div', {}, el('b', { text: info.title + (needsKey ? ' (needs a key)' : '') }), el('small', { text: info.desc }))));
  }
  $('#backupSelect').value = state.settings.backup_provider || '';
  $('#confirmCloud').checked = !!state.settings.confirm_cloud;

  const rows = $('#keyRows'); rows.innerHTML = '';
  for (const p of CLOUDS) {
    const k = s?.keys?.[p] || {};
    const acts = el('div', { class: 'acts' });
    const mid = el('div', { class: 'mid' }, el('span', { class: 'state' + (k.saved ? ' on' : ''), text: k.saved ? `Connected, key ${k.hint}` : 'Not linked' }));
    if (k.saved) {
      const sel = el('select', { class: 'select', 'aria-label': `${PROVIDERS[p].name} model` });
      const fill = (list) => {
        sel.innerHTML = '';
        for (const mm of list) sel.append(el('option', { value: mm.id, text: mm.label }));
        sel.value = state.settings.models[p] || list[0]?.id || '';
      };
      if (state.models[p]) fill(state.models[p]);
      else { sel.append(el('option', { text: 'Loading…' })); loadModels(p, { quiet: true }).then(fill); }
      sel.onchange = () => saveSettings({ models: { [p]: sel.value } });
      mid.append(sel);
      acts.append(
        el('button', { type: 'button', class: 'btn', text: 'Change key', onclick: async () => { if (await askForKey(p)) renderBrains(); } }),
        el('button', { type: 'button', class: 'btn btn-ghost btn-danger', text: 'Remove', onclick: async () => {
          const r = await sendJSON(`/api/keys/${p}`, 'DELETE');
          state.status.keys = r.keys; delete state.models[p];
          if (mode() === p) await switchMode('auto');
          await refreshStatus(); renderBrains();
        } }));
    } else {
      acts.append(el('button', { type: 'button', class: 'btn', text: 'Add key', onclick: async () => { if (await askForKey(p)) renderBrains(); } }));
    }
    rows.append(el('div', { class: 'key-row' }, el('span', { class: 'name', text: PROVIDERS[p].name }), mid, acts));
  }

  $('#tempInput').value = state.settings.temperature;
  $('#tempValue').textContent = Number(state.settings.temperature).toFixed(1);
  $('#thinkLimit').value = String(state.settings.think_limit ?? 600);
  $('#autoAnswer').checked = state.settings.auto_answer !== false;
  $('#ctxInput').value = String(state.settings.context_length);
  if (!$('#ctxInput').value) $('#ctxInput').value = '8192';
  $('#gpuInput').checked = state.settings.use_gpu;
  $('#oneBrain').checked = state.settings.one_brain !== false;
  $('#hinglishCloud').checked = !!state.settings.hinglish_cloud;
  $('#picturesCloud').checked = !!state.settings.pictures_cloud;
  renderWeatherPanel();
  renderLocalModels();
}

async function renderLocalModels() {
  const s = state.status;
  const note = $('#ollamaNote');
  const box = $('#installedModels'); box.innerHTML = '';
  const choices = $('#modelChoices'); choices.innerHTML = '';
  if (!s?.ollama.running) {
    note.textContent = '';
    box.append(renderOllamaSetup(s?.ollama.installed));
    return;
  }
  note.textContent = `Ollama ${s.ollama.version} running`;
  const models = await loadModels('ollama', { quiet: true });
  if (!models.length) box.append(el('p', { class: 'fine', text: 'No local models yet. Download one below. With 16 GB of RAM, the 3–4B models feel quickest.' }));
  if (models.length > 1) {
    const autoOn = state.settings.models.ollama === 'auto';
    box.append(el('div', { class: 'model-row auto' + (autoOn ? ' active' : ''), role: 'button', tabindex: '0', onclick: async () => {
      await saveSettings({ models: { ollama: 'auto' } }); renderLocalModels(); renderModelSelect(); renderChrome();
    } }, el('span', { class: 'radio' }), el('span', { class: 'name', text: 'Auto: the best model for each job' }), autoOn ? el('small', { text: 'In use' }) : null));
  }
  renderJobs(models);
  for (const mm of models) {
    const active = state.settings.models.ollama === mm.id;
    const row = el('div', { class: 'model-row' + (active ? ' active' : ''), role: 'button', tabindex: '0', onclick: async () => {
      if (row.classList.contains('confirming')) return;
      await saveSettings({ models: { ollama: mm.id } }); renderLocalModels(); renderModelSelect(); renderChrome();
    } }, el('span', { class: 'radio' }), el('span', { class: 'name', text: mm.label }), active ? el('small', { text: 'In use' }) : null,
      el('button', { type: 'button', class: 'icon-btn model-del', title: `Delete ${mm.id}`, 'aria-label': `Delete ${mm.id}`,
        onclick: (e) => { e.stopPropagation(); askDeleteModel(row, mm); } }, icon('trash')));
    box.append(row);
  }
  for (const r of RECOMMENDED.filter((x) => !models.some((mm) => mm.id === x.id))) {
    const btn = el('button', { type: 'button', class: 'btn', text: 'Download' });
    btn.onclick = () => pullModel(r.id, btn);
    choices.append(el('div', { class: 'model-choice' }, el('div', { class: 'info' }, el('b', { text: r.id }), `${r.what}. ${r.size}.`), btn));
  }
}

// Delete a downloaded brain: the row asks "sure?" first, because getting it back means downloading it again.
function askDeleteModel(row, mm) {
  if (state.streaming) { toast('Wait until EDITH finishes answering, then delete it.'); return; }
  const roles = Object.entries(state.settings.local_roles || {}).filter(([, m]) => m === mm.id).map(([job]) => JOBS[job] || job);
  const size = mm.bytes ? ` It frees ${formatBytes(mm.bytes)}.` : '';
  const after = roles.length ? ` ${roles.join(' and ')} will go back to “EDITH decides”.` : '';
  const yes = el('button', { type: 'button', class: 'btn btn-ghost btn-danger', text: 'Delete' });
  const no = el('button', { type: 'button', class: 'btn btn-ghost', text: 'Cancel', onclick: (e) => { e.stopPropagation(); renderLocalModels(); } });
  yes.onclick = async (e) => {
    e.stopPropagation();
    yes.disabled = true; no.disabled = true; yes.textContent = 'Deleting…';
    try {
      const r = await sendJSON('/api/ollama/delete', 'POST', { model: mm.id });
      if (r.settings) state.settings = r.settings;
      toast(`${mm.id} deleted.${mm.bytes ? ` ${formatBytes(mm.bytes)} freed.` : ''}`);
    } catch (err) { toast(err.message, 'error'); }
    await refreshStatus();
    await loadModels('ollama', { quiet: true });
    renderModelSelect();
    rerenderCurrent();
  };
  row.classList.add('confirming');
  row.replaceChildren(el('div', { class: 'del-ask' },
    el('b', { text: `Delete ${mm.id}?` }),
    el('span', { text: `${size} To use it again you'd have to download it again.${after}` })), yes, no);
  no.focus();
}

function renderOllamaSetup(installed) {
  const card = el('div', { class: 'setup-card' });
  if (installed) {
    card.append(el('h3', { text: 'Ollama is installed but not running' }),
      el('p', { text: 'Ollama is the free program that runs EDITH\'s local brain. I can start it for you.' }));
    const btn = el('button', { type: 'button', class: 'btn btn-primary', text: 'Start Ollama' });
    btn.onclick = async () => {
      btn.disabled = true; btn.textContent = 'Starting…';
      const r = await sendJSON('/api/ollama/start', 'POST', {});
      await refreshStatus();
      if (r.ok) { await loadModels('ollama', { quiet: true }); renderModelSelect(); rerenderCurrent(); }
      else { btn.disabled = false; btn.textContent = 'Start Ollama'; toast('Ollama didn\'t start. Open "Ollama" from the Start menu, then try again.', 'error'); }
    };
    card.append(el('div', { class: 'row' }, btn));
  } else {
    card.append(el('h3', { text: 'Install Ollama (free, one time)' }),
      el('p', { text: 'Ollama runs EDITH\'s local brain on your laptop.' }),
      el('ol', {}, el('li', { text: 'Open ollama.com/download in your browser and get the Windows version.' }),
        el('li', { text: 'Run the installer. Ollama starts by itself afterwards.' }),
        el('li', { text: 'Come back here and click "Check again".' })));
    const again = el('button', { type: 'button', class: 'btn btn-primary', text: 'Check again' });
    again.onclick = async () => { await refreshStatus(); if (state.status?.ollama.running) { await loadModels('ollama', { quiet: true }); renderModelSelect(); } rerenderCurrent(); };
    card.append(el('div', { class: 'row' }, again));
  }
  return card;
}

function rerenderCurrent() {
  renderChrome();
  if (state.view === 'brains') renderBrains();
  else if (state.view === 'dashboard') refreshDashboard();
  else if (state.view === 'chat' && !state.chat.messages.length) renderChat();
}

async function pullModel(name, button) {
  name = (name || '').trim();
  if (!name) return;
  const box = $('#pullProgress');
  box.hidden = false;
  const bar = $('.bar span', box); const label = $('p', box);
  bar.style.width = '0%'; label.textContent = `Starting download of ${name}…`;
  state.pullPct = 0;
  $$('.model-choice .btn, #pullBtn').forEach((b) => { b.disabled = true; });
  if (button) button.textContent = 'Downloading…';
  let failed = '';
  try {
    const res = await api('/api/ollama/pull', { method: 'POST', body: { model: name } });
    await readStream(res, (ev) => {
      if (ev.type === 'progress') {
        if (ev.total) {
          const pct = Math.max(state.pullPct || 0, Math.min(100, (ev.completed / ev.total) * 100));   // never jumps back
          state.pullPct = pct;
          bar.style.width = pct.toFixed(1) + '%';
          label.textContent = `Downloading ${name}: ${formatBytes(ev.completed)} of ${formatBytes(ev.total)} (${pct.toFixed(0)}%)`;
        } else label.textContent = `${name}: ${ev.status}`;
      } else if (ev.type === 'error') failed = ev.message;
    });
  } catch (e) { failed = e.message; }
  $$('.model-choice .btn, #pullBtn').forEach((b) => { b.disabled = false; });
  if (button) button.textContent = 'Download';
  if (failed) { label.textContent = failed; toast(failed, 'error'); return; }
  bar.style.width = '100%'; label.textContent = `${name} is ready.`;
  toast(`${name} downloaded. EDITH's local brain is ready.`);
  // only becomes your model if you hadn't picked one: with Auto, it just joins the team (a picture reader, say)
  if (!(state.settings.models?.ollama || '').trim()) await saveSettings({ models: { ollama: name } });
  await refreshStatus();
  await loadModels('ollama', { quiet: true });
  renderModelSelect();
  rerenderCurrent();
}

/* ---------------------------------------------------------------- memory view */

async function fillMemory() {
  // read it fresh: "remember …" in chat may have changed it since this page was last filled
  try { state.settings = await getJSON('/api/settings'); } catch (_) { /* keep what we have */ }
  $('#aboutInput').value = state.settings.about_me;
  $('#personaInput').value = state.settings.persona;
  $('#chatRecall').value = state.settings.chat_recall || 'local';
  $('#chatRecall').onchange = () => saveSettings({ chat_recall: $('#chatRecall').value });
  renderMemStats(state.dash?.stats);
  loadLearned();
}

function bindLearnForm() {
  const form = $('#learnForm');
  if (!form || form.dataset.bound) return;
  form.dataset.bound = '1';
  form.onsubmit = async (e) => {
    e.preventDefault();
    const say = $('#learnSay').value.trim(), means = $('#learnMeans').value.trim();
    if (!say || !means) { toast('Fill in both: what you’ll say, and what it should do.', 'error'); return; }
    try {
      const r = await sendJSON('/api/learned/add', 'POST', { say, means });
      toast(r.message, r.ok ? undefined : 'error');
      if (r.ok) { $('#learnSay').value = ''; $('#learnMeans').value = ''; }
    } catch (err) { toast(err.message, 'error'); }
    loadLearned();
  };
}

async function loadLearned() {
  bindLearnForm();
  const list = $('#learnedList');
  if (!list) return;
  let items = [];
  try { items = (await getJSON('/api/learned')).items || []; } catch (_) { return; }
  list.innerHTML = '';
  if (!items.length) { list.append(el('li', { class: 'empty', text: 'No phrases yet.' })); return; }
  for (const p of items.slice().reverse()) {
    const forget = el('button', { class: 'link-btn', type: 'button', text: 'Forget' });
    forget.onclick = async () => {
      try { await sendJSON('/api/learned/forget', 'POST', { say: p.say }); } catch (e) { toast(e.message, 'error'); }
      loadLearned();
    };
    list.append(el('li', {}, el('span', { class: 'say', text: `“${p.say}”` }), el('span', { class: 'arrow', text: '→' }),
      el('span', { class: 'means', text: p.means }), el('span', { class: 'uses', text: p.uses ? `used ${p.uses}×` : '' }), forget));
  }
}

/* ================================================================ chats */

async function refreshChatList() {
  try { state.chats = (await getJSON('/api/chats')).chats; } catch (_) { state.chats = []; }
  $('#chatCount').textContent = state.chats.length;
  renderChatList();
}

function groupLabel(ts) {
  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  if (ts >= startOfToday) return 'Today';
  if (ts >= startOfToday - 86400000) return 'Yesterday';
  if (ts >= startOfToday - 6 * 86400000) return 'Previous 7 days';
  return new Date(ts).toLocaleDateString(undefined, { month: 'long', year: 'numeric' });
}

function renderChatList() {
  els.chatList.innerHTML = '';
  if (!state.chats.length) els.chatList.append(el('p', { class: 'fine', style: 'padding:8px', text: 'Your conversations will appear here.' }));
  let lastGroup = '';
  for (const c of state.chats) {
    const g = groupLabel(c.updated);
    if (g !== lastGroup) { els.chatList.append(el('div', { class: 'chat-group', text: g })); lastGroup = g; }
    const item = el('div', { class: 'chat-item' + (state.chat?.id === c.id ? ' active' : '') });
    const open = el('button', { type: 'button', class: 'chat-open', text: c.title || 'New chat', title: c.title, onclick: () => openChat(c.id) });
    const rename = el('button', { type: 'button', title: 'Rename', 'aria-label': 'Rename chat', onclick: () => startRename(item, c) }, icon('edit'));
    const del = el('button', { type: 'button', title: 'Delete', 'aria-label': 'Delete chat' }, icon('trash'));
    del.addEventListener('click', async () => {
      if (!del.classList.contains('confirm')) {
        del.classList.add('confirm'); del.textContent = 'Delete?';
        setTimeout(() => { if (del.isConnected) { del.classList.remove('confirm'); del.textContent = ''; del.append(icon('trash')); } }, 3000);
        return;
      }
      await api(`/api/chats/${c.id}`, { method: 'DELETE' });
      if (state.chat?.id === c.id) newChat();
      refreshChatList();
    });
    item.append(open, el('div', { class: 'chat-actions' }, rename, del));
    els.chatList.append(item);
  }
}

function startRename(item, c) {
  const input = el('input', { class: 'chat-rename', value: c.title || '' });
  item.replaceChildren(input);
  input.focus(); input.select();
  let done = false;
  const commit = async (save) => {
    if (done) return; done = true;
    const title = input.value.trim();
    if (save && title && title !== c.title) {
      const chat = state.chat?.id === c.id ? state.chat : await getJSON(`/api/chats/${c.id}`);
      chat.title = title;
      await sendJSON(`/api/chats/${c.id}`, 'PUT', chat);
      if (state.chat?.id === c.id) $('#chatTitle').textContent = title;
    }
    refreshChatList();
  };
  input.addEventListener('keydown', (e) => { if (e.key === 'Enter') commit(true); if (e.key === 'Escape') commit(false); });
  input.addEventListener('blur', () => commit(true));
}

function newChat() {
  if (state.streaming) stopStreaming();
  state.chat = { id: null, title: '', messages: [] };
  state.pending = [];
  renderAttachments();
  renderChat();
  renderChatList();
}

async function openChat(id) {
  if (state.streaming) stopStreaming();
  try { state.chat = await getJSON(`/api/chats/${id}`); } catch (e) { toast(e.message, 'error'); refreshChatList(); return; }
  renderChat();
  renderChatList();
}

async function saveChat() {
  const chat = state.chat;
  if (!chat || !chat.messages.length) return;
  if (!chat.id) chat.id = (await getJSON('/api/new-id')).id;
  try { await sendJSON(`/api/chats/${chat.id}`, 'PUT', chat); } catch (e) { toast('Couldn\'t save this chat: ' + e.message, 'error'); }
  refreshChatList();
}

function makeTitle(text) {
  const t = (text || '').replace(/\s+/g, ' ').trim();
  return t.length > 48 ? t.slice(0, 46).trimEnd() + '…' : (t || 'New chat');
}

/* ================================================================ rendering messages */

function renderChat() {
  els.messages.innerHTML = '';
  $('#chatTitle').textContent = state.chat?.title || 'New conversation';
  const msgs = state.chat?.messages || [];
  if (!msgs.length) { els.messages.append(renderWelcome()); return; }
  msgs.forEach((m, i) => els.messages.append(renderMessage(m, i === msgs.length - 1)));
  scrollToBottom(true);
}

function greeting() {
  const h = new Date().getHours();
  return h < 5 ? 'Working late' : h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
}

function renderWelcome() {
  const box = el('div', { class: 'welcome' });
  const s = state.status;
  const m = mode();
  const localOff = (m === 'auto' || m === 'ollama') && s && !localReady();
  if (localOff && !(m === 'auto' && backup())) {
    box.append(el('h2', { text: `${greeting()}. Let's wake up my local brain.` }),
      el('p', { text: 'I need Ollama and one downloaded model to think on this laptop.' }));
    if (!s.ollama.running) box.append(renderOllamaSetup(s.ollama.installed));
    else box.append(el('div', { class: 'setup-card' }, el('h3', { text: 'Download a local model' }),
      el('p', { text: 'Open Brains and pick a model. llama3.2:3b is the fastest place to start.' }),
      el('div', { class: 'row' }, el('button', { type: 'button', class: 'btn btn-primary', text: 'Open Brains', onclick: () => showView('brains') }))));
    return box;
  }
  box.append(el('h2', { text: `${greeting()}. What can I do for you?` }),
    el('p', { text: localOff ? `My local brain is offline, so ${PROVIDERS[backup()].name} will answer for now.` : 'Ask me anything, attach a file or PDF, or paste some code.' }),
    el('div', { class: 'suggestions' }, SUGGESTIONS.map((sg) => el('button', {
      type: 'button', class: 'suggestion',
      onclick: () => { els.input.value = sg.text; autoGrow(); els.input.focus(); els.input.setSelectionRange(sg.text.length, sg.text.length); },
    }, el('b', { text: sg.title }), sg.text.split('\n')[0]))));
  return box;
}

function renderMessage(m, isLast) {
  if (m.role === 'user') {
    const stack = el('div', { class: 'stack' });
    if (m.images?.length) stack.append(el('div', { class: 'msg-images' }, m.images.map((img) => el('img', { src: `data:${img.mime};base64,${img.data}`, alt: 'Attached image' }))));
    const files = (m.attachments || []).filter((a) => a.kind !== 'image');
    if (files.length) stack.append(el('div', { class: 'msg-files' }, files.map((a) => el('span', { class: 'chip' }, icon('file'), el('span', { class: 'name', text: a.name }), a.note ? el('span', { class: 'note', text: a.note }) : null))));
    const shown = m.display ?? m.content;
    if (shown) stack.append(el('div', { class: 'bubble', text: shown }));
    const meta = el('div', { class: 'msg-meta user-meta' });
    if (m.ts) meta.append(el('time', { class: 'msg-time', datetime: new Date(m.ts).toISOString(), title: `Sent ${fullTime(m.ts)}`, text: msgTime(m.ts) }));
    if (shown) meta.append(speakButton(shown, 'your message'));
    if (meta.childNodes.length) stack.append(meta);
    return el('div', { class: 'msg user' }, stack);
  }
  const node = el('div', { class: 'msg assistant' + (isLast ? ' last' : '') });
  const avatar = el('span', { class: 'avatar', 'aria-hidden': 'true' });
  const body = el('div', { class: 'body' });
  node.append(avatar, body);
  node._parts = { avatar, body };
  fillAssistant(node, m, true);
  return node;
}

// After the thinking limit: she's still thinking with no answer. Keep going, hand it to the cloud brain, or stop.
function thinkLimitNotice(m, redraw) {
  const mins = Math.max(1, Math.round((Date.now() - m.thinkStart) / 60000));
  const box = el('div', { class: 'think-limit', role: 'status' },
    el('p', { text: `She's been thinking for ${mins} minute${mins === 1 ? '' : 's'} without settling on an answer. Small models sometimes go in circles on hard questions.` }));
  const row = el('div', { class: 'think-limit-actions' });
  if (m.provider === 'ollama') {
    row.append(el('button', { class: 'btn btn-primary', type: 'button', text: m.answerAsked ? 'Asking her to answer…' : 'Answer now',
      disabled: m.answerAsked ? '' : null, title: 'Write the answer from what she has worked out so far', onclick: () => answerNow(m, redraw) }));
  }
  const keep = el('button', { class: 'btn', type: 'button', text: 'Keep thinking' });
  keep.onclick = () => {
    m.limitAsked = false;
    m.limitAt = Date.now() - m.thinkStart + (state.settings?.think_limit || 600) * 1000;   // ask again after another round
    box.remove();
  };
  row.append(keep);
  if (backup()) {
    const ask = el('button', { class: 'btn btn-violet', type: 'button', text: `Ask ${PROVIDERS[backup()].name}` });
    ask.onclick = async () => {
      stopStreaming();
      for (let i = 0; i < 50 && state.streaming; i++) await new Promise((r) => setTimeout(r, 100));
      rerunLast({ force: 'cloud' });
    };
    row.append(ask);
  }
  const stop = el('button', { class: 'btn', type: 'button', text: 'Stop' });
  stop.onclick = () => stopStreaming();
  row.append(stop);
  if (m.read?.text) row.append(el('span', { class: 'fine', text: 'Tip: check what was read from your picture above. A misread question can’t be solved.' }));
  box.append(row);
  return box;
}

// "Answer now": she stops re-checking and writes the answer from the thinking she has done so far.
async function answerNow(m, redraw) {
  m.answerAsked = true; m.limitAsked = false;
  redraw();
  try {
    const r = await sendJSON('/api/answer_now', 'POST', {});
    if (!r.ok) { m.answerAsked = false; redraw(); }
  } catch (e) { toast(e.message, 'error'); m.answerAsked = false; redraw(); }
}

// "Solve with this": put your corrected question in place of what was read, and answer again from it.
function solveFixed(m) {
  const msgs = state.chat.messages;
  const q = msgs[msgs.indexOf(m) - 1];
  const text = (m.fixText || '').trim();
  if (!q || !text) return;
  q.content = q.content
    .replace(/\[The user attached a picture\.[^\]]*\]/, '[The user attached a picture and typed out its question themselves.]')
    .replace(/<picture_text read_by="[^"]*">[\s\S]*?<\/picture_text>/, `<picture_text read_by="you">\n${text}\n</picture_text>`);
  m.fixing = false;
  rerunLast({});
}

// Keep the line breaks of text copied from a picture (options on their own lines), but not inside code blocks.
function keepLines(text) {
  return text.split(/(```[\s\S]*?```)/).map((part, i) => (i % 2 ? part : part.replace(/([^\n])\n(?!\n)/g, '$1  \n'))).join('');
}

function fillAssistant(node, m, final) {
  const { body, avatar } = node._parts;
  const cloud = m.provider && m.provider !== 'ollama' && m.provider !== 'edith';
  avatar.classList.toggle('cloud', !!cloud);
  // the thinking box has its own scroll bar: remember where it was, so redrawing for each new word doesn't jump it
  const oldThink = body.querySelector('.thinking-text');
  if (oldThink) {
    m.thinkScroll = oldThink.scrollTop;
    m.thinkAtEnd = oldThink.scrollTop + oldThink.clientHeight >= oldThink.scrollHeight - 12;
  }
  body.innerHTML = '';
  if (m.escalated && m.provider) {
    body.append(el('div', { class: 'handoff' }, icon('cloud'), `Handed to ${PROVIDERS[m.provider]?.name || m.provider}: ${m.reason || 'needs a stronger brain'}`));
  }
  if (m.readNote && !m.read?.text) body.append(el('div', { class: 'handoff note-line' }, icon('eye'), m.readNote));
  if (m.read?.text) {
    const byYou = m.read.model === 'you';
    const det = el('details', { class: 'thinking read-box' },
      el('summary', {}, icon('eye'), byYou ? 'The question, as you corrected it' : `What ${m.read.model} read from your picture`));
    det.open = !!m.readOpen || !!m.fixing;
    det.addEventListener('toggle', () => { m.readOpen = det.open; });
    const msgs = state.chat?.messages || [];
    const isLast = msgs[msgs.length - 1] === m;
    if (m.fixing) {
      // correct what was read, then solve that instead (no reading again)
      const area = el('textarea', { class: 'area read-fix', rows: Math.min(12, m.fixText.split('\n').length + 2), spellcheck: 'false' });
      area.value = m.fixText;
      area.addEventListener('input', () => { m.fixText = area.value; });
      const solve = el('button', { class: 'btn btn-primary', type: 'button', text: 'Solve with this' });
      solve.onclick = () => solveFixed(m);
      const cancel = el('button', { class: 'btn', type: 'button', text: 'Cancel' });
      cancel.onclick = () => { m.fixing = false; fillAssistant(node, m, final); };
      det.append(area, el('div', { class: 'read-actions' }, solve, cancel,
        el('span', { class: 'fine', text: 'Fix any wrong number or symbol. Maths can stay as it is ($\\frac{a}{b}$, x^2) or be plain text.' })));
      requestAnimationFrame(() => area.focus());
    } else {
      det.append(el('div', { class: 'read-text' }, renderMarkdown(keepLines(m.read.text), final)));
      const row = el('div', { class: 'read-actions' });
      if (isLast) {
        const fix = el('button', { class: 'btn', type: 'button', text: 'Fix it' });
        fix.onclick = async () => {
          if (state.streaming?.msg === m) {            // still solving the wrong question: stop first
            stopStreaming();
            for (let i = 0; i < 50 && state.streaming; i++) await new Promise((r) => setTimeout(r, 100));
          }
          m.fixing = true; m.fixText = m.read.text;
          fillAssistant(node, m, true);
        };
        row.append(fix);
      }
      row.append(el('span', { class: 'read-note', text: byYou ? 'Solved from your corrected text.'
        : 'If something here is wrong, the answer will be too. Press “Fix it” to correct it.' }));
      det.append(row);
    }
    body.append(det);
  }
  const { thinking: tagThinking, answer } = splitThink(m.content || '');
  const thinking = (m.thinking || '') + tagThinking;
  if (thinking.trim()) {
    // hidden unless you open it; your choice sticks while new words stream in
    const still = !final && !answer.trim() && !m.settled;
    const secs = m.thinkStart ? Math.max(1, Math.round(((still || !m.thinkEnd ? Date.now() : m.thinkEnd) - m.thinkStart) / 1000)) : 0;
    const label = still ? `Thinking… ${secs ? `${secs} s` : ''}` : secs ? `Thought for ${secs} s` : 'Thought process';
    const box = el('div', { class: 'thinking-text', text: thinking.trim() });
    const det = el('details', { class: 'thinking' }, el('summary', { text: label }), box);
    det.open = !!m.thinkOpen;
    det.addEventListener('toggle', () => {
      if (det.open === !!m.thinkOpen) return;          // our own redraw re-opening it, not your click
      m.thinkOpen = det.open;
      if (det.open && still) { box.scrollTop = box.scrollHeight; m.thinkAtEnd = true; }   // you opened it while thinking: show the newest
    });
    box.addEventListener('scroll', () => {
      m.thinkScroll = box.scrollTop;
      m.thinkAtEnd = box.scrollTop + box.clientHeight >= box.scrollHeight - 12;
    }, { passive: true });
    body.append(det);
    if (still && m.limitAsked) body.append(thinkLimitNotice(m, () => fillAssistant(node, m, final)));
    else if (still && m.provider === 'ollama') {
      body.append(el('div', { class: 'think-actions' },
        el('button', { type: 'button', class: 'btn btn-ghost answer-now', text: m.answerAsked ? 'Asking her to answer…' : 'Answer now',
          disabled: m.answerAsked ? '' : null, title: 'Stop re-checking and write the answer from what she has worked out so far',
          onclick: () => answerNow(m, () => fillAssistant(node, m, final)) })));
    }
    if (m.settled) {
      const most = m.settled.answer ? ` Her thinking reached ${m.settled.answer} most often, so her answer ends on that.` : '';
      body.append(el('div', { class: 'handoff note-line' }, icon('check'), m.settled.by === 'you'
        ? `You asked her to answer now: she writes it from what she worked out.${most}`
        : m.settled.by === 'time'
        ? `She reached the longest thinking you set, so EDITH asked her to write her answer from what she worked out.${most}`
        : m.settled.by === 'loop'
        ? `She was going over the same steps again, so EDITH stopped her and asked her to write her answer from what she worked out.${most}`
        : m.settled.by === 'code'
        ? 'She had written the code and was only re-checking it, so EDITH stopped the re-checking and asked her to write it up.'
        : `She kept arriving at ${m.settled.answer || 'the same answer'} and checking it again, so EDITH stopped the re-checking and asked her to write it up.`));
    }
    if (det.open) {
      // follow the newest thought while you're at the bottom; otherwise stay where you scrolled to
      requestAnimationFrame(() => {
        box.scrollTop = still && m.thinkAtEnd !== false ? box.scrollHeight : (m.thinkScroll || 0);
      });
    }
  }
  const content = el('div', { class: 'content' });
  if (answer.trim()) content.append(renderMarkdown(answer, final));
  else if (!final && (!thinking.trim() || m.settled)) {
    content.append(el('span', { class: 'waiting', text: m.settled ? 'Writing her answer…' : m.reading ? `Reading your picture with ${m.reading}…` : m.read && !m.provider ? `Handing the question to the ${JOB_SHORT.reason || 'maths'} brain…` : !m.provider ? 'Choosing a brain…' : m.provider === 'ollama' ? 'Thinking… (the first reply can take a moment while the model loads)' : `${PROVIDERS[m.provider]?.name} is thinking…` }));
  }
  body.append(content);
  if (m.confirm && !answer.trim()) {
    const name = PROVIDERS[m.confirm.provider]?.name;
    const localPossible = !/isn't running|no local model/.test(m.confirm.reason || '');
    body.append(el('div', { class: 'confirm-box' },
      el('p', { text: `My local brain can't do this well: ${m.confirm.reason}. Send it to ${name}? Your message${state.chat.messages.some((x) => x.attachments?.length) ? ' and files' : ''} will leave this laptop.` }),
      el('div', { class: 'row' },
        el('button', { type: 'button', class: 'btn btn-violet', text: `Send to ${name}`, onclick: () => rerunLast({ allowCloud: true }) }),
        localPossible ? el('button', { type: 'button', class: 'btn', text: 'Answer locally anyway', onclick: () => rerunLast({ force: 'local' }) }) : null)));
  }
  if (m.task_id) body.append(renderTaskCard(m.task_id));
  if (m.stopped) body.append(el('p', { class: 'stopped-note', text: 'Stopped.' }));
  if (m.error) {
    body.append(el('div', { class: 'msg-error' }, el('span', { text: m.error }),
      el('button', { type: 'button', class: 'btn', text: 'Try again', onclick: () => rerunLast({}) })));
  }
  if (m.speed && final) body.append(el('div', { class: 'handoff note-line speed-line' }, icon('clock'), `Time: ${m.speed}`));
  if (final && (answer.trim() || m.provider)) {
    const pname = PROVIDERS[m.provider]?.short || '';
    const who = el('span', { class: 'who' + (cloud && m.provider !== 'edith' ? ' cloud' : ''), text: m.provider === 'edith' ? 'EDITH · command' : `${pname}${m.model ? ' · ' + m.model : ''}${m.job ? ' · auto: ' + (JOB_SHORT[m.job] || m.job) : ''}${m.read?.model && m.read.model !== m.model ? ` · picture read by ${m.read.model}` : ''}` });
    const actions = el('span', { class: 'meta-actions' });
    const when = m.ts ? el('time', { class: 'msg-time', datetime: new Date(m.ts).toISOString(),
      title: `Received ${fullTime(m.ts)}${m.seconds ? ` · took ${m.seconds} s` : ''}`, text: msgTime(m.ts) }) : null;
    if (answer.trim()) {
      const copyBtn = el('button', { type: 'button', title: 'Copy answer', 'aria-label': 'Copy answer' }, icon('copy'));
      copyBtn.onclick = async () => { if (await copyText(answer.trim())) { copyBtn.replaceChildren(icon('check')); setTimeout(() => copyBtn.replaceChildren(icon('copy')), 1400); } };
      actions.append(copyBtn);
    }
    const msgs = state.chat?.messages || [];
    if (msgs[msgs.length - 1] === m) {
      actions.append(el('button', { type: 'button', title: 'Answer again', 'aria-label': 'Answer again', onclick: () => rerunLast({}) }, icon('retry')));
      if (m.provider === 'ollama' && backup() && answer.trim()) {
        actions.append(el('button', { type: 'button', title: `Ask ${PROVIDERS[backup()].name} instead`, onclick: () => rerunLast({ force: 'cloud' }) }, icon('up'), `Ask ${PROVIDERS[backup()].name}`));
      }
    }
    const speak = answer.trim() ? speakButton(answer, 'this answer') : null;      // always visible, unlike copy and retry
    if (m.provider) body.append(el('div', { class: 'msg-meta' }, who, when, speak, actions));
  }
}

function scrollToBottom(force) {
  if (force || state.stickToBottom) els.messages.scrollTop = els.messages.scrollHeight;
}

/* ================================================================ sending */

function setBusy(busy) {
  els.sendBtn.classList.toggle('is-stop', busy);
  els.sendBtn.setAttribute('aria-label', busy ? 'Stop' : 'Send');
  els.composer.classList.toggle('busy', busy);
}

function stopStreaming() { state.streaming?.ctrl.abort(); sendJSON('/api/voice/stop', 'POST', {}).catch(() => {}); }

async function send(opts = {}) {
  if (state.streaming) { stopStreaming(); return; }
  if (state.pending.some((a) => a.loading)) { toast('One moment, still reading your file.'); return; }
  const text = els.input.value.trim();
  if (!text && !state.pending.length) return;
  const m = mode();
  if (m !== 'auto' && !els.model.value && (state.models[modelProvider()] || []).length === 0) {
    await loadModels(modelProvider(), { quiet: true }); renderModelSelect();
  }
  if (m !== 'auto' && !els.model.value) {
    toast(m === 'ollama' ? 'Download a local model first (open Brains).' : 'Pick a model first.', 'error');
    return;
  }
  if (state.view !== 'chat') showView('chat');
  const images = state.pending.filter((a) => a.kind === 'image').map((a) => ({ mime: a.mime, data: a.data }));
  const docs = state.pending.filter((a) => a.kind !== 'image');
  let content = docs.map((d) => `<file name="${d.name.replace(/"/g, "'")}">\n${d.text}\n</file>`).join('\n\n');
  const ask = text || (images.length && !docs.length ? 'Please look at this image.' : 'Please read the attached file(s) and tell me what they are about.');
  content = content ? `${content}\n\n${ask}` : ask;
  const userMsg = { role: 'user', content, display: text, via: opts.spoken ? 'voice' : 'text', attachments: state.pending.map((a) => ({ name: a.name, kind: a.kind, note: a.note || '' })), images, ts: Date.now() };
  const chat = state.chat;
  if (!chat.messages.length) els.messages.innerHTML = '';
  if (!chat.title) { chat.title = makeTitle(text || state.pending[0]?.name); $('#chatTitle').textContent = chat.title; }
  chat.messages.push(userMsg);
  els.messages.append(renderMessage(userMsg));
  els.input.value = ''; autoGrow();
  state.pending = []; renderAttachments();
  state.stickToBottom = true;
  await runAssistant({ spoken: !!opts.spoken });
}

async function runAssistant(opts) {
  const chat = state.chat;
  let m = mode();
  if (opts.force === 'cloud' && m === 'ollama') m = 'auto';
  const model = els.model.value;
  const msg = { role: 'assistant', content: '', thinking: '', provider: '', model: '', ts: Date.now() };
  $$('.msg.last', els.messages).forEach((n) => n.classList.remove('last'));
  chat.messages.push(msg);
  const node = renderMessage(msg, true);
  fillAssistant(node, msg, false);
  els.messages.append(node);
  node._parts.avatar.classList.add('busy');
  scrollToBottom(true);

  const ctrl = new AbortController();
  state.streaming = { ctrl, msg };
  const limitWatch = setInterval(() => {
    const limit = state.settings?.think_limit ?? 600;
    if (!limit || !msg.thinkStart || msg.thinkEnd || (msg.content || '').trim() || msg.limitAsked || msg.settled) return;
    if (msg.provider === 'ollama' && state.settings?.auto_answer !== false) return;   // EDITH answers by herself at the limit
    if (Date.now() - msg.thinkStart >= (msg.limitAt || limit * 1000)) { msg.limitAsked = true; schedule(); }
  }, 1000);
  const speak = opts.spoken && state.settings.voice_replies && state.voice?.can_speak;
  const speech = { session: `ui-${Date.now()}`, upto: 0, from: 0 };
  const speakNow = (final) => {
    if (!speak) return;
    // read only the answer, never the thinking (if the thinking ends, start counting again from the answer)
    const c = msg.content;
    const open = c.lastIndexOf('<think>');
    const close = c.lastIndexOf('</think>');
    const from = open > close ? -1 : close === -1 ? 0 : close + 8;      // -1: still thinking, say nothing yet
    if (from !== speech.from) { speech.from = from; speech.upto = 0; }
    if (from === -1) return;
    const text = c.slice(from);
    const ready = final ? text : speakablePrefix(text);
    if (ready.length > speech.upto || final) {
      const chunk = ready.slice(speech.upto);
      speech.upto = ready.length;
      if (chunk.trim() || final) sendJSON('/api/voice/say', 'POST', { text: chunk, session: speech.session, final }).catch(() => {});
    }
  };
  setBusy(true);
  EdithCore.setState('busy');
  const mini = $('#miniCore'); mini.className = 'mini-core busy';
  const cs = $('#coreStatus'); cs.className = 'core-status busy'; cs.textContent = 'Thinking';

  let frame = 0;
  const paint = () => { frame = 0; fillAssistant(node, msg, false); scrollToBottom(); };
  const schedule = () => { if (!frame) frame = requestAnimationFrame(paint); };

  const history = chat.messages.slice(0, -1)
    .filter((x) => !(x.role === 'assistant' && !(x.content || '').trim()))
    .map((x) => ({ role: x.role, content: x.role === 'assistant' ? splitThink(x.content).answer : x.content, images: x.images || [],
                   app: x.role === 'assistant' && x.provider === 'edith' }));

  try {
    const res = await api('/api/chat', { method: 'POST', signal: ctrl.signal,
      body: { provider: m, model, messages: history, force: opts.force || null, allow_cloud: !!opts.allowCloud, spoken: !!opts.spoken } });
    await readStream(res, (ev) => {
      if (ev.type === 'route') {
        msg.provider = ev.provider; msg.model = ev.model; msg.job = ev.job || '';
        if (ev.escalated) { msg.escalated = true; msg.reason = ev.reason; msg.content = ''; msg.thinking = ''; speech.upto = 0; }
        const isCloud = ev.provider !== 'ollama';
        EdithCore.setState(isCloud ? 'cloud' : 'busy');
        mini.className = 'mini-core ' + (isCloud ? 'cloud' : 'busy');
        cs.className = 'core-status ' + (isCloud ? 'cloud' : 'busy');
        cs.textContent = isCloud ? `${PROVIDERS[ev.provider].name} is answering`
          : ev.provider === 'ollama' && ev.job ? `Thinking locally · ${JOB_SHORT[ev.job] || ev.job} brain` : 'Thinking locally';
        schedule();
      } else if (ev.type === 'read') {
        // the model that can see copies the question out of the picture for a better brain to solve
        msg.reading = ev.stage === 'start' ? ev.model : '';
        if (ev.stage === 'done') msg.read = { model: ev.model, text: ev.text };
        if (ev.stage === 'skip' && ev.why === 'ran_out') msg.readNote = `${ev.model} thought about the picture but didn't copy the question out, so it answered by itself.`;
        if (ev.stage === 'start') { cs.className = 'core-status busy'; cs.textContent = `Reading the picture · ${ev.model}`; EdithCore.setState('busy'); }
        schedule();
      } else if (ev.type === 'attach') {
        // EDITH read the screen, the clipboard or a file for this question: keep it with the question
        const q = chat.messages[chat.messages.length - 2];
        if (q && q.role === 'user') {
          q.content = ev.content; q.images = ev.images || [];
          q.attachments = (q.attachments || []).concat(ev.attachments || []);
          const nodes = $$('.msg.user', els.messages);
          if (nodes.length) nodes[nodes.length - 1].replaceWith(renderMessage(q));
        }
      } else if (ev.type === 'text') {
        msg.content += ev.text;
        // how long she thought: from the first thought to the first word of the answer
        if (msg.content.includes('<think>') && !msg.thinkStart) msg.thinkStart = Date.now();
        if (msg.content.includes('</think>') && !msg.thinkEnd) { msg.thinkStart = msg.thinkStart || msg.ts; msg.thinkEnd = Date.now(); }
        else if (msg.thinking && msg.thinkStart && !msg.thinkEnd) msg.thinkEnd = Date.now();
        schedule(); speakNow(false);
      }
      else if (ev.type === 'task') { msg.task_id = ev.task_id; schedule(); }
      else if (ev.type === 'unthink') {      // the model never marked where its thinking ended: it was the answer
        msg.content = (msg.thinking || '') + msg.content; msg.thinking = ''; msg.thinkStart = null; schedule();
      }
      else if (ev.type === 'thinking') { if (!msg.thinkStart) msg.thinkStart = Date.now(); msg.thinking += ev.text; schedule(); }
      else if (ev.type === 'speed') { msg.speed = ev.text; schedule(); }
      else if (ev.type === 'settled') {       // she kept re-checking the same answer (or you said "Answer now"): she writes it now
        msg.settled = { by: ev.by, answer: ev.answer || '' };
        msg.thinkEnd = Date.now(); msg.limitAsked = false;
        cs.className = 'core-status busy'; cs.textContent = 'Writing her answer';
        schedule();
      }
      else if (ev.type === 'confirm') { msg.confirm = { provider: ev.provider, reason: ev.reason }; schedule(); }
      else if (ev.type === 'error') { msg.error = ev.message; }
      else if (ev.type === 'done') { msg.seconds = ev.seconds; }
    });
  } catch (e) {
    if (e.name === 'AbortError') msg.stopped = true;
    else msg.error = e.message || 'Lost the connection to EDITH\'s engine.';
  } finally {
    clearInterval(limitWatch);
    msg.limitAsked = false;
    if (frame) cancelAnimationFrame(frame);
    msg.ts = Date.now();
    if (!msg.stopped && !msg.error) speakNow(true);
    else if (speak && msg.error) sendJSON('/api/voice/say', 'POST', { text: 'Sorry, ' + msg.error, interrupt: true }).catch(() => {});
    state.streaming = null;
    setBusy(false);
    node._parts.avatar.classList.remove('busy');
    mini.className = 'mini-core';
    fillAssistant(node, msg, true);
    scrollToBottom();
    renderChrome();
    if (msg.error && !msg.content) refreshStatus();
    if (!msg.confirm) { await saveChat(); refreshDashboard(); }
  }
}

async function rerunLast(opts) {
  if (state.streaming) return;
  const msgs = state.chat.messages;
  while (msgs.length && msgs[msgs.length - 1].role === 'assistant') msgs.pop();
  if (!msgs.length) return;
  renderChat();
  await runAssistant(opts);
}

/* ================================================================ attachments */

function renderAttachments() {
  els.attachments.innerHTML = '';
  state.pending.forEach((a, i) => {
    const remove = el('button', { type: 'button', 'aria-label': `Remove ${a.name}`, onclick: () => { state.pending.splice(i, 1); renderAttachments(); } }, icon('x'));
    const thumb = a.kind === 'image' && a.data ? el('img', { src: `data:${a.mime};base64,${a.data}`, alt: '' }) : icon('file');
    els.attachments.append(el('span', { class: 'chip' + (a.loading ? ' loading' : ''), title: a.name }, thumb,
      el('span', { class: 'name', text: a.name }), el('span', { class: 'note', text: a.loading ? 'reading…' : (a.note || '') }), remove));
  });
}

function charBudget() {
  // Local-only mode trims files here. In Auto mode the engine decides: trim for the local model, or hand long files to the backup.
  if (mode() === 'ollama' || (mode() === 'auto' && !backup())) return Math.floor((state.settings.context_length || 8192) * 2.4);
  return 300000;
}

// Pictures go to the reader at most 1,600 px on the long side (like EDITH's own screenshots). A full 2560×1600
// screen or a 12 MP phone photo is thousands of pieces for a Qwen-VL reader to take in before it writes a word;
// 1,600 px still keeps small powers and subscripts sharp. Smaller pictures are left exactly as they are.
const MAX_PICTURE_SIDE = 1600;
async function shrinkPicture(dataUrl, mime) {
  if (mime === 'image/gif') return { dataUrl, mime };            // may be animated: leave it
  const img = new Image();
  await new Promise((resolve, reject) => { img.onload = resolve; img.onerror = reject; img.src = dataUrl; });
  const w = img.naturalWidth, h = img.naturalHeight;
  const scale = Math.min(1, MAX_PICTURE_SIDE / Math.max(w, h));
  if (scale >= 1) return { dataUrl, mime, w, h };
  const c = document.createElement('canvas');
  c.width = Math.round(w * scale); c.height = Math.round(h * scale);
  const g = c.getContext('2d');
  g.imageSmoothingQuality = 'high';
  if (mime !== 'image/png') { g.fillStyle = '#fff'; g.fillRect(0, 0, c.width, c.height); }
  g.drawImage(img, 0, 0, c.width, c.height);
  const out = mime === 'image/png' ? 'image/png' : 'image/jpeg';     // screenshots stay PNG: text stays crisp
  return { dataUrl: c.toDataURL(out, 0.92), mime: out, w: c.width, h: c.height, from: [w, h] };
}

function readAs(file, how) {
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result);
    r.onerror = () => reject(r.error);
    if (how === 'dataurl') r.readAsDataURL(file); else r.readAsArrayBuffer(file);
  });
}

async function addFiles(fileList) {
  for (const file of fileList) {
    if (file.size > 60 * 1024 * 1024) { toast(`${file.name} is too big (over 60 MB).`, 'error'); continue; }
    const item = { name: file.name || 'pasted-image.png', kind: 'text', loading: true };
    state.pending.push(item);
    renderAttachments();
    try {
      if (IMAGE_TYPES.includes(file.type)) {
        let pic = { dataUrl: await readAs(file, 'dataurl'), mime: file.type };
        try { pic = await shrinkPicture(pic.dataUrl, pic.mime); } catch (_) { /* can't decode it here: send as it is */ }
        Object.assign(item, { kind: 'image', mime: pic.mime, data: pic.dataUrl.split(',')[1],
          note: pic.from ? `${formatBytes(file.size)}, made smaller to read faster` : formatBytes(file.size) });
      } else if (SERVER_EXT.test(file.name) || TEXT_EXT.test(file.name) || file.type.startsWith('text/') || file.size < 2 * 1024 * 1024) {
        const buf = await readAs(file, 'buffer');
        const r = await (await api(`/api/extract?name=${encodeURIComponent(file.name)}`, { method: 'POST', raw: buf })).json();
        Object.assign(item, { kind: r.kind, text: r.text, chars: r.chars });
      } else {
        throw new Error(`EDITH can't read ${file.name}. Try a PDF, Word, PowerPoint, text, code or image file.`);
      }
      if (item.text) {
        const budget = charBudget();
        if (item.text.length > budget) {
          item.text = item.text.slice(0, budget) + '\n\n[…the rest of this file was cut to fit the model\'s memory]';
          item.note = 'trimmed to fit';
        } else item.note = item.chars > 1000 ? `${Math.round(item.chars / 1000)}k characters` : '';
      }
      item.loading = false;
    } catch (e) {
      state.pending.splice(state.pending.indexOf(item), 1);
      toast(e.message, 'error');
    }
    renderAttachments();
  }
  if (state.pending.some((a) => a.note === 'trimmed to fit')) toast('A file was too long for the local model\'s memory, so it was trimmed. Connect a cloud brain in Brains for long files.');
}

/* ================================================================ events */

function autoGrow() {
  if (!els.input.value) { els.input.style.height = '38px'; els.input.style.overflowY = 'hidden'; return; }
  els.input.style.height = 'auto';
  els.input.style.height = Math.max(38, Math.min(els.input.scrollHeight, 180)) + 'px';
  els.input.style.overflowY = els.input.scrollHeight > 180 ? 'auto' : 'hidden';
}

function bindEvents() {
  els.composer.addEventListener('submit', (e) => { e.preventDefault(); send(); });
  els.input.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); send(); }
    if (e.key === 'Escape' && state.streaming) stopStreaming();
  });
  els.input.addEventListener('input', autoGrow);
  els.input.addEventListener('paste', (e) => {
    const files = [...(e.clipboardData?.files || [])];
    if (files.length) { e.preventDefault(); addFiles(files); }
  });
  $('#attachBtn').onclick = () => els.fileInput.click();
  els.fileInput.onchange = () => { addFiles([...els.fileInput.files]); els.fileInput.value = ''; els.input.focus(); };
  $$('.nav-item[data-view]').forEach((b) => { b.onclick = () => showView(b.dataset.view); });
  $$('[data-goto]').forEach((b) => { b.onclick = () => showView(b.dataset.goto); });
  $('#newChatBtn').onclick = () => { newChat(); els.input.focus(); };
  els.mode.onchange = () => switchMode(els.mode.value);
  els.model.onchange = () => { saveSettings({ models: { [modelProvider()]: els.model.value } }).then(renderChrome); };

  $('#sqNew').onclick = () => { newChat(); showView('chat'); els.input.focus(); };
  $('#sqFile').onclick = () => { showView('chat'); els.fileInput.click(); };
  $('#sqScreen').onclick = () => sayToEdith('explain my screen');
  $('#sqBrief').onclick = () => sayToEdith('brief me');
  $('#sqTodo').onclick = () => { showView('tasks'); setTimeout(() => $('#todoInput').focus(), 50); };
  $('#sqStudy').onclick = () => {
    if (state.study?.current) showView('tasks');
    else studyAction('start', state.settings?.focus_minutes || 25);
  };
  bindPhase23();
  bindDaily();
  bindTones();
  bindWeather();
  bindHardware();

  $('#backupSelect').onchange = async () => { await saveSettings({ backup_provider: $('#backupSelect').value }); await refreshStatus(); renderBrains(); };
  $('#confirmCloud').onchange = () => saveSettings({ confirm_cloud: $('#confirmCloud').checked });
  $('#tempInput').oninput = () => { $('#tempValue').textContent = Number($('#tempInput').value).toFixed(1); };
  $('#tempInput').onchange = () => saveSettings({ temperature: parseFloat($('#tempInput').value) });
  $('#ctxInput').onchange = () => saveSettings({ context_length: parseInt($('#ctxInput').value, 10) });
  $('#thinkLimit').onchange = () => saveSettings({ think_limit: parseInt($('#thinkLimit').value, 10) });
  $('#autoAnswer').onchange = () => saveSettings({ auto_answer: $('#autoAnswer').checked });
  $('#gpuInput').onchange = () => saveSettings({ use_gpu: $('#gpuInput').checked });
  $('#oneBrain').onchange = () => saveSettings({ one_brain: $('#oneBrain').checked });
  $('#hinglishCloud').onchange = () => saveSettings({ hinglish_cloud: $('#hinglishCloud').checked });
  $('#picturesCloud').onchange = () => saveSettings({ pictures_cloud: $('#picturesCloud').checked });
  $('#pullBtn').onclick = () => pullModel($('#pullInput').value);
  $('#pullInput').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); pullModel($('#pullInput').value); } });

  $('#personaReset').onclick = () => { $('#personaInput').value = state.settings.default_persona; };
  $('#memorySave').onclick = async () => {
    await saveSettings({ about_me: $('#aboutInput').value.trim(), persona: $('#personaInput').value.trim() || state.settings.default_persona });
    toast('Memory saved. EDITH will use it from your next message.');
  };

  els.messages.addEventListener('scroll', () => {
    const mm = els.messages;
    state.stickToBottom = mm.scrollHeight - mm.scrollTop - mm.clientHeight < 80;
  });
  els.messages.addEventListener('click', async (e) => {
    const btn = e.target.closest('.copy-code');
    if (!btn) return;
    const code = btn.closest('.codeblock').querySelector('code').textContent;
    if (await copyText(code)) { btn.textContent = 'Copied'; setTimeout(() => { btn.textContent = 'Copy'; }, 1400); }
  });
  let dragDepth = 0;
  window.addEventListener('dragenter', (e) => { if (e.dataTransfer?.types?.includes('Files')) { dragDepth++; els.drop.hidden = false; } });
  window.addEventListener('dragleave', () => { dragDepth = Math.max(0, dragDepth - 1); if (!dragDepth) els.drop.hidden = true; });
  window.addEventListener('dragover', (e) => e.preventDefault());
  window.addEventListener('drop', (e) => {
    e.preventDefault(); dragDepth = 0; els.drop.hidden = true;
    if (e.dataTransfer?.files?.length) addFiles([...e.dataTransfer.files]);
  });
  window.addEventListener('online', tickClock);
  window.addEventListener('resize', () => { clearTimeout(state.resizeT); state.resizeT = setTimeout(renderTaskMini, 200); });
  window.addEventListener('offline', tickClock);
}

/* ================================================================ start */

async function init() {
  bindEvents();
  tickClock();
  setInterval(tickClock, 1000);
  EdithCore.mount($('#coreCanvas'));
  try {
    state.settings = await getJSON('/api/settings');
  } catch (e) {
    $('#coreStatus').textContent = e.message;
    return;
  }
  state.chat = { id: null, title: '', messages: [] };
  await refreshFeatures();
  await refreshStatus();
  if (!isWeb()) { await loadHardware(); loadTodos(); loadStudy(); loadAlarms(); loadTones(); }
  connectEvents();
  heartbeat();
  document.addEventListener('visibilitychange', heartbeat);
  setInterval(heartbeat, 15000);
  try { for (const t of (await getJSON('/api/tasks')).tasks) state.tasks[t.id] = t; } catch (_) { /* none */ }
  $('#coreVersion').textContent = `v${state.status?.app || '1.0.0'}`;
  await loadModels(modelProvider(), { quiet: true });
  renderModelSelect();
  renderChrome();
  await refreshChatList();
  showView('dashboard');
  els.input.focus();
  if (!isWeb()) startBriefing();

  setInterval(async () => {
    if (state.view === 'dashboard' && !document.hidden) {
      try { renderGauges(await getJSON('/api/system')); } catch (_) { /* engine busy */ }
    }
  }, 3000);
  setInterval(async () => {
    if (document.hidden) return;
    const before = JSON.stringify(state.status);
    await refreshStatus();
    if (before !== JSON.stringify(state.status)) {
      await loadModels(modelProvider(), { quiet: true });
      if (!state.streaming) renderModelSelect();
      if (!state.streaming) rerenderCurrent();
    } else if (state.view === 'dashboard') refreshDashboard();
  }, 10000);
}

/* ================================================================ phase 2: voice */

function speakablePrefix(text) {
  let t = text;
  if ((t.match(/```/g) || []).length % 2 === 1) t = t.slice(0, t.lastIndexOf('```'));
  let end = -1;
  const re = /[.!?…।](?=\s)/g;
  let m;
  while ((m = re.exec(t))) end = m.index + 1;
  return end > 0 ? t.slice(0, end) : '';
}

async function refreshFeatures() {
  try { state.features = await getJSON('/api/features'); } catch (_) { state.features = null; }
  try { state.voice = await getJSON('/api/voice/status'); } catch (_) { state.voice = null; }
}

function voiceItem() {
  const v = state.voice;
  if (!v?.can_speak && !v?.can_listen) return ['mic', 'dim', 'Voice', 'Not set up yet (Voice & control)', ''];
  const line = state.listening ? 'Listening…' : state.settings.voice_replies ? 'Ready, replies read aloud' : 'Ready, replies muted';
  return ['mic', 'green', 'Voice', line, 'ok'];
}

function pcItem() {
  if (!state.settings.pc_control) return ['cursor', 'dim', 'PC & Chrome control', 'Switched off', ''];
  if (state.settings.chrome_tasks === false) return ['cursor', 'green', 'PC & Chrome control', 'PC ready, Chrome tasks off', 'ok'];
  return ['cursor', 'green', 'PC & Chrome control', state.features?.chrome ? 'Ready' : 'PC ready, Chrome needs setup', 'ok'];
}

function renderMemStats(st) {
  const mem = $('#memStats'); if (!mem || !st) return;
  mem.innerHTML = '';
  for (const [label, val] of [['Chats', st.chats], ['Messages', st.messages], ['Files read', st.files], ['Answered locally', st.local_answers], ['Handed to cloud', st.escalations]]) {
    mem.append(el('div', { class: 'mem-stat' }, el('small', { text: label }), el('b', { text: String(val) })));
  }
}

async function startListening() {
  if (state.listening) { sendJSON('/api/voice/stop', 'POST', {}).catch(() => {}); return; }
  if (!state.voice?.can_listen) { toast('Voice isn\'t set up yet. Open Voice & control → Components to install it.', 'error'); showView('settings'); return; }
  if (state.streaming) stopStreaming();
  setListening(true);
  try {
    const r = await sendJSON('/api/voice/listen', 'POST', {});
    setListening(false);
    if (r.busy) return;
    if (!r.text) { toast('I didn\'t hear anything. Try again a bit closer to the mic.'); return; }
    els.input.value = r.text;
    await send({ spoken: true });
  } catch (e) {
    setListening(false);
    toast(e.message, 'error');
  }
}

function setListening(on) {
  state.listening = on;
  els.composer.classList.toggle('listening', on);
  $('#micBtn').classList.toggle('listening', on);
  $('#micOrb').classList.toggle('listening', on);
  if (on) { EdithCore.setState('busy'); $('#coreStatus').textContent = 'Listening'; $('#coreStatus').className = 'core-status busy'; }
  else if (!state.streaming) renderChrome();
  renderChrome();
}

/* ================================================================ phase 3: tasks */

const TASK_WORD = { running: 'Working', waiting: 'Needs you', done: 'Done', failed: 'Failed', cancelled: 'Stopped' };

function taskLastLine(t) {
  if (t.status === 'waiting') return t.question;
  if (t.result) return t.result;
  return t.steps.length ? t.steps[t.steps.length - 1].text : 'Starting…';
}

function renderTaskMini() {
  const box = $('#taskMini'); if (!box) return;
  box.innerHTML = '';
  const upper = (t) => (t ? t[0].toUpperCase() + t.slice(1) : t);
  const studyRow = [], alarmRows = [], todoRows = [], taskRows = [];
  const st = state.study?.current;
  if (st) {
    studyRow.push(el('button', { type: 'button', class: 'today-row', onclick: () => showView('tasks') },
      el('span', { class: `tile ${st.phase === 'break' ? 'amber' : 'green'}` }, icon('book')),
      el('div', {}, el('b', { text: st.phase === 'break' ? 'Break time' : `Studying${st.topic ? ': ' + st.topic : ''}` }),
        el('small', { class: 'study-left', text: studyLeftText(st) }))));
  }
  for (const a of (state.alarms || []).slice(0, 2)) {
    const what = ['Timer', 'Alarm', 'Reminder'].includes(a.label) ? upper(a.kind) : upper(a.label);
    alarmRows.push(el('button', { type: 'button', class: 'today-row', onclick: () => showView('tasks') },
      el('span', { class: 'tile amber' }, icon('clock')), el('div', {}, el('b', { text: what }), el('small', { text: a.when }))));
  }
  const open = (state.todos || []).filter((t) => !t.done);
  for (const t of open.slice(0, 6)) {
    todoRows.push(el('div', { class: 'today-row', onclick: () => showView('tasks') },
      el('span', { class: 'tile' }, icon('list')), el('div', {}, el('b', { text: t.text }), el('small', { text: 'To-do' })),
      el('button', { type: 'button', class: 'tick', title: 'Mark as done', 'aria-label': `Mark “${t.text}” as done`,
        onclick: (e) => { e.stopPropagation(); setTodoDone(t, true); } }, icon('check'))));
  }
  const tasks = Object.values(state.tasks).sort((a, b) => b.created - a.created)
    .filter((t) => t.status === 'running' || t.status === 'waiting' || Date.now() / 1000 - t.created < 3600).slice(0, 2);
  for (const t of tasks) {
    taskRows.push(el('button', { type: 'button', class: 'task-row', onclick: () => showView('tasks') },
      el('div', {}, el('b', { text: t.title }), el('small', { text: taskLastLine(t) })),
      el('span', { class: `status-chip ${t.status}`, text: TASK_WORD[t.status] || t.status })));
  }
  // most important first, so whatever doesn't fit drops off the end
  const rows = [...studyRow, ...alarmRows.slice(0, 1), ...todoRows.slice(0, 1), ...taskRows.slice(0, 1),
    ...alarmRows.slice(1), ...todoRows.slice(1), ...taskRows.slice(1)];
  if (!rows.length) box.append(el('p', { class: 'empty', text: 'Nothing planned yet.' }));
  rows.forEach((r) => box.append(r));
  const link = box.parentElement.querySelector('.panel-link');
  if (link && link.offsetParent) {
    const limit = link.getBoundingClientRect().top - 6;
    while (box.children.length > 1 && box.lastElementChild.getBoundingClientRect().bottom > limit) box.lastElementChild.remove();
  }
  const active = Object.values(state.tasks).filter((t) => t.status === 'running' || t.status === 'waiting').length;
  $('#taskNote').textContent = open.length ? `${open.length} to-do${open.length === 1 ? '' : 's'}` : '';
  $('#taskCount').textContent = active || open.length || Object.keys(state.tasks).length;
}

function renderTaskCard(taskId) {
  const t = state.tasks[taskId];
  const card = el('div', { class: 'task-card' + (t?.status === 'waiting' ? ' waiting' : ''), 'data-task': taskId });
  if (!t) { card.append(el('p', { class: 'fine', text: 'Task details aren\'t available any more.' })); return card; }
  card.append(el('div', { class: 'task-card-head' }, icon('globe'), el('b', { text: t.title }),
    el('span', { class: `status-chip ${t.status}`, text: TASK_WORD[t.status] || t.status })));
  if (t.steps.length) card.append(el('ul', { class: 'task-steps' }, t.steps.slice(-8).map((x) => el('li', { text: x.text }))));
  if (t.status === 'waiting') card.append(renderTaskQuestion(t));
  if (t.result) card.append(el('p', { class: 'task-result', text: t.result }));
  if (t.status === 'running') card.append(el('div', { class: 'row-btns', style: 'margin-top:8px' },
    el('button', { type: 'button', class: 'btn btn-ghost btn-danger', text: 'Stop task', onclick: () => answerTask(t.id, 'cancel') })));
  return card;
}

function renderTaskQuestion(t) {
  const box = el('div', { class: 'task-question' }, el('p', { text: t.question }));
  const row = el('div', { class: 'row' });
  if (t.waiting_for === 'approve') {
    row.append(el('button', { type: 'button', class: 'btn btn-amber', text: 'Yes, do it', onclick: () => answerTask(t.id, 'yes') }),
      el('button', { type: 'button', class: 'btn', text: 'No', onclick: () => answerTask(t.id, 'no') }));
  } else if (t.waiting_for === 'signin') {
    row.append(el('button', { type: 'button', class: 'btn btn-amber', text: 'I\'ve signed in, continue', onclick: () => answerTask(t.id, 'yes') }));
  } else {
    const input = el('input', { type: 'text', placeholder: 'Type your answer' });
    const go = () => { if (input.value.trim()) answerTask(t.id, input.value.trim()); };
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') go(); });
    row.append(input, el('button', { type: 'button', class: 'btn btn-amber', text: 'Send', onclick: go }));
  }
  row.append(el('button', { type: 'button', class: 'btn btn-ghost btn-danger', text: 'Stop task', onclick: () => answerTask(t.id, 'cancel') }));
  box.append(row);
  return box;
}

async function answerTask(id, answer) {
  try { await sendJSON(`/api/tasks/${id}`, 'POST', { answer }); } catch (e) { toast(e.message, 'error'); }
}

async function loadAlarms() {
  if (isWeb()) return;
  let items = [];
  try { items = (await getJSON('/api/alarms')).items; } catch (_) { return; }
  state.alarms = items;
  renderTaskMini();
  const box = $('#alarmList'); box.innerHTML = '';
  if (!items.length) { box.append(el('div', { class: 'dev-empty', text: 'Nothing set right now.' })); return; }
  const names = { timer: 'Timer', alarm: 'Alarm', reminder: 'Reminder' };
  for (const i of items) {
    const label = (['Timer', 'Alarm', 'Reminder'].includes(i.label) ? names[i.kind] : `${names[i.kind]}: ${i.label}`) + (i.repeat ? ' ↻' : '');
    box.append(el('div', { class: 'dev-row' }, el('div', { class: 'who' }, el('b', { text: label }), el('small', { text: i.when })),
      el('div', { class: 'acts' }, el('button', { type: 'button', class: 'btn', text: 'Cancel', onclick: async (e) => {
        e.target.disabled = true;
        try { await sendJSON(`/api/alarms/${encodeURIComponent(i.id)}`, 'DELETE'); toast(`${names[i.kind]} cancelled.`); } catch (err) { toast(err.message, 'error'); }
        loadAlarms();
      } }))));
  }
}

function renderTasks() {
  loadAlarms();
  loadTodos();
  loadStudy();
  const box = $('#taskList'); box.innerHTML = '';
  const list = Object.values(state.tasks).sort((a, b) => b.created - a.created);
  if (!list.length) box.append(el('p', { class: 'fine', text: 'No Chrome tasks yet. EDITH works in her own Chrome window and asks before she submits, sends, deletes or pays for anything.' }));
  for (const t of list) box.append(renderTaskCard(t.id));
}

function onTaskUpdate(t) {
  state.tasks[t.id] = t;
  renderTaskMini();
  if (state.view === 'tasks') renderTasks();
  $$(`.task-card[data-task="${t.id}"]`, els.messages).forEach((c) => c.replaceWith(renderTaskCard(t.id)));
}

/* ================================================================ settings view */

function renderSettingsView() {
  const s = state.settings;
  const vs = $('#voiceSelect');
  if (isWeb() && !vs.options.length) {
    for (const [id, label] of [['glassy', 'EDITH (Glassy)'], ['airy', 'Airy'], ['rounded', 'Rounded'], ['buttery', 'Buttery']]) vs.append(el('option', { value: id, text: label }));
  }
  if (!vs.options.length) {
    for (const [id, label] of [['edith', 'EDITH (original blend)'], ['af_heart', 'Heart (American)'], ['af_nova', 'Nova (American)'], ['af_bella', 'Bella (American)'],
      ['af_kore', 'Kore (American)'], ['af_sarah', 'Sarah (American)'], ['bf_emma', 'Emma (British)'], ['bf_isabella', 'Isabella (British)']]) vs.append(el('option', { value: id, text: label }));
  }
  vs.value = s.voice;
  $('#voiceReplies').checked = s.voice_replies;
  $('#speedInput').value = s.voice_speed; $('#speedValue').textContent = Number(s.voice_speed).toFixed(2) + '×';
  $('#voiceEffect').checked = s.voice_effect;
  $('#readFull').checked = s.read_full;
  $('#hotkeySelect').value = s.hotkey;
  $('#sttSelect').value = s.stt_model;
  $('#wakeWord').checked = s.wake_word;
  $('#closeTray').checked = s.close_to_tray;
  $('#pcControl').checked = s.pc_control;
  $('#aiCommands').checked = s.ai_commands !== false;
  $('#chromeTasks').checked = s.chrome_tasks !== false;
  $('#chromeTasks').disabled = !s.pc_control;
  $('#agentBrain').value = s.agent_brain === 'local' ? 'local' : 'auto';
  $('#agentBrainField').classList.toggle('cloud-only', true);
  const f = state.features || {};
  $('#startupBtn').textContent = f.startup ? 'Don\'t start with Windows' : 'Start with Windows';
  $('#startupBtn').disabled = !f.windows; $('#shortcutBtn').disabled = !f.windows;
  $('#signinBtn').disabled = !f.chrome;
  $('#briefingWhen').value = s.daily_greeting === false ? 'off' : (s.briefing_when || 'start');
  $('#batteryAlerts').checked = s.battery_alerts !== false;
  $('#focusMinutes').value = String(s.focus_minutes || 25);
  renderComponents();
}

function renderComponents() {
  const f = state.features || {};
  const box = $('#compRows'); box.innerHTML = '';
  const rows = [
    ['voice', 'Voice', 'Listening and speaking, on this laptop'],
    ['desktop', 'Desktop', 'Tray icon, shortcut key and app window'],
    ['chrome', 'Chrome control', 'Lets EDITH work in its own Chrome window'],
    ['hardware', 'Hardware', 'Talk to an Arduino or ESP board over a USB cable'],
  ];
  for (const [key, name, what] of rows) {
    const ok = !!f[key];
    box.append(el('div', { class: 'comp-row' }, el('div', {}, el('b', { text: name }), el('small', { class: ok ? 'ok' : '', text: ok ? 'Installed' : what })),
      ok ? el('span', { class: 'status-chip done', text: 'Ready' }) : el('button', { type: 'button', class: 'btn', text: 'Install', onclick: (e) => installComponent(key, e.target) })));
  }
}

async function installComponent(group, btn) {
  const log = $('#installLog'); log.hidden = false; log.textContent = '';
  btn.disabled = true; btn.textContent = 'Installing…';
  let failed = '';
  try {
    const res = await api('/api/install', { method: 'POST', body: { group } });
    await readStream(res, (ev) => {
      if (ev.type === 'progress') { log.textContent += ev.text + '\n'; log.scrollTop = log.scrollHeight; }
      else if (ev.type === 'error') failed = ev.message;
      else if (ev.type === 'done') log.textContent += ev.text + '\n';
    });
  } catch (e) { failed = e.message; }
  btn.disabled = false; btn.textContent = 'Install';
  if (failed) toast(failed, 'error'); else toast('Installed. Quit EDITH from the tray and start it again to switch it on.');
  await refreshFeatures(); renderComponents();
}

function bindPhase23() {
  $('#micBtn').onclick = startListening;
  $('#micOrb').onclick = startListening;
  $('#voiceToggle').onclick = async () => {
    if (!state.voice?.can_speak) { showView('settings'); return; }
    await saveSettings({ voice_replies: !state.settings.voice_replies });
    if (!state.settings.voice_replies) sendJSON('/api/voice/stop', 'POST', {}).catch(() => {});
    renderChrome(); if (state.view === 'dashboard') renderDashboard();
  };
  const save = (key, fn) => async () => { await saveSettings({ [key]: fn() }); renderChrome(); };
  $('#voiceReplies').onchange = save('voice_replies', () => $('#voiceReplies').checked);
  $('#voiceSelect').onchange = save('voice', () => $('#voiceSelect').value);
  $('#voicePreview').onclick = async () => {
    if (!state.voice?.can_speak) { toast('Install Voice in Components first.', 'error'); return; }
    toast(state.voice.tts_downloaded ? 'Playing a sample…' : 'Downloading EDITH\'s voice the first time (about 120 MB)…');
    try { await sendJSON('/api/voice/preview', 'POST', { voice: $('#voiceSelect').value }); } catch (e) { toast(e.message, 'error'); }
  };
  $('#speedInput').oninput = () => { $('#speedValue').textContent = Number($('#speedInput').value).toFixed(2) + '×'; };
  $('#speedInput').onchange = save('voice_speed', () => parseFloat($('#speedInput').value));
  $('#voiceEffect').onchange = save('voice_effect', () => $('#voiceEffect').checked);
  $('#readFull').onchange = save('read_full', () => $('#readFull').checked);
  $('#hotkeySelect').onchange = save('hotkey', () => $('#hotkeySelect').value);
  $('#sttSelect').onchange = save('stt_model', () => $('#sttSelect').value);
  $('#wakeWord').onchange = save('wake_word', () => $('#wakeWord').checked);
  $('#closeTray').onchange = save('close_to_tray', () => $('#closeTray').checked);
  $('#pcControl').onchange = async () => {
    await save('pc_control', () => $('#pcControl').checked)();
    $('#chromeTasks').disabled = !$('#pcControl').checked;
  };
  $('#chromeTasks').onchange = save('chrome_tasks', () => $('#chromeTasks').checked);
  $('#aiCommands').onchange = save('ai_commands', () => $('#aiCommands').checked);
  $('#agentBrain').onchange = save('agent_brain', () => $('#agentBrain').value);
  $('#startupBtn').onclick = async () => {
    try {
      const r = await sendJSON('/api/desktop/startup', 'POST', { enabled: !state.features?.startup });
      state.features.startup = r.startup;
      toast(r.startup ? 'EDITH will start quietly in the tray when you sign in to Windows.' : 'EDITH won\'t start with Windows.');
      renderSettingsView();
    } catch (e) { toast(e.message, 'error'); }
  };
  $('#shortcutBtn').onclick = async () => {
    try { await sendJSON('/api/desktop/shortcut', 'POST', {}); toast('Added an EDITH shortcut to your desktop.'); } catch (e) { toast(e.message, 'error'); }
  };
  $('#signinBtn').onclick = async () => {
    try { await sendJSON('/api/agent/signin', 'POST', {}); toast('Sign in to Google in the Chrome window that opened, then close it.'); } catch (e) { toast(e.message, 'error'); }
  };
}

/* ================================================================ live events from the engine */

async function heartbeat() {
  try { await sendJSON('/api/ui/visible', 'POST', { visible: document.visibilityState === 'visible' }); } catch (_) { /* engine busy */ }
}

let eventsBackoff = 1000;
async function connectEvents() {
  try {
    const res = await api('/api/events');
    eventsBackoff = 1000;
    await readStream(res, handleEvent);
  } catch (_) { /* engine restarting */ }
  setTimeout(connectEvents, eventsBackoff);
  eventsBackoff = Math.min(eventsBackoff * 2, 15000);
}

function setWave(level) {
  $$('.wave i').forEach((bar, i) => { bar.style.height = `${6 + Math.round(level * (10 + ((i * 7) % 18)))}px`; });
}

function handleEvent(ev) {
  switch (ev.type) {
    case 'voice_state':
      if (ev.state === 'listening') setListening(true);
      else if (state.listening && ev.state !== 'listening') setListening(false);
      if (ev.state === 'speaking') { EdithCore.setState('busy'); $('#coreStatus').textContent = 'Speaking'; }
      if (ev.state === 'transcribing') $('#coreStatus').textContent = 'Understanding';
      if (ev.state === 'loading') toast(ev.text);
      if (ev.state === 'idle' && !state.streaming) renderChrome();
      if (ev.state === 'speaking' && state.speakBtn) state.speakHeard = true;
      if (ev.state === 'idle' && state.speakHeard) resetSpeakButton();   // ignore the "idle" from stopping the previous speech
      break;
    case 'voice_level': setWave(ev.level); break;
    case 'voice_input':
      if (!state.streaming) { els.input.value = ev.text; send({ spoken: true }); }
      break;
    case 'voice_error': toast(ev.message, 'error'); break;
    case 'voice_download':
      if (ev.finished) toast('Download finished.');
      else if (ev.total) toast(`${ev.what}: ${Math.round((ev.done / ev.total) * 100)}%`);
      break;
    case 'task_update': onTaskUpdate(ev.task); break;
    case 'attention': toast(ev.text); break;
    case 'timer': toast(ev.text); break;
    case 'ringing': showRinging(ev); break;
    case 'ring_end': hideRinging(); break;
    case 'alarms': loadAlarms(); break;
    case 'todos': loadTodos(); break;
    case 'study': loadStudy(); break;
    case 'hardware':
      getJSON('/api/hardware').then((hw) => { state.hw = hw; if (state.view === 'hardware') renderHardware(); }).catch(() => {});
      break;
    case 'capabilities':
      refreshFeatures().then(refreshStatus).then(() => { renderModelSelect(); rerenderCurrent(); });
      break;
    case 'chats_changed':
      refreshChatList();
      if (state.chat?.id && state.chat.id.startsWith('voice-') && !state.streaming) openChat(state.chat.id);
      break;
    default: break;
  }
}

/* ================================================================ weather (OpenWeather) */

PROVIDERS.openweather = {
  name: 'OpenWeather', short: 'Weather',
  steps: ['Go to openweathermap.org and create a free account (no card needed).', 'Open your name (top right) → “My API keys”.', 'Copy the key and paste it below.'],
  note: 'The free plan is plenty for EDITH. A brand-new key can take a couple of hours to start working. Only your city name is ever sent.',
};

function renderWeatherPanel() {
  const k = state.status?.keys?.openweather || {};
  $('#owState').textContent = k.saved ? `Connected, key ${k.hint}` : 'Not linked';
  $('#owState').className = 'state' + (k.saved ? ' on' : '');
  const acts = $('#owActs'); acts.innerHTML = '';
  acts.append(el('button', { type: 'button', class: 'btn', text: k.saved ? 'Change key' : 'Add key', onclick: async () => { if (await askForKey('openweather')) { await refreshStatus(); renderWeatherPanel(); refreshWeather(); } } }));
  if (k.saved) acts.append(el('button', { type: 'button', class: 'btn btn-ghost btn-danger', text: 'Remove', onclick: async () => {
    const r = await sendJSON('/api/keys/openweather', 'DELETE'); state.status.keys = r.keys; renderWeatherPanel(); refreshWeather();
  } }));
  $('#cityInput').value = state.settings.weather_city || '';
  $('#unitsSelect').value = state.settings.weather_units || 'metric';
  $('#weatherNote').textContent = k.saved && state.settings.weather_city ? state.settings.weather_city : '';
}

async function refreshWeather() {
  const stat = $('#weatherStat');
  let tile = null;
  try { tile = (await getJSON('/api/weather')).tile; } catch (_) { tile = null; }
  if (!tile || tile.error) { stat.hidden = true; if (tile?.error) stat.title = tile.error; return; }
  stat.hidden = false;
  $('#weatherCity').textContent = tile.city;
  $('#weatherTemp').textContent = `${tile.temp} ${tile.desc}`;
  stat.title = `${tile.city}: ${tile.temp}, ${tile.desc}`;
}

function bindWeather() {
  $('#citySave').onclick = async () => {
    await saveSettings({ weather_city: $('#cityInput').value.trim(), weather_units: $('#unitsSelect').value });
    toast(state.settings.weather_city ? `Home city set to ${state.settings.weather_city}.` : 'Home city cleared.');
    renderWeatherPanel(); refreshWeather();
  };
  $('#cityInput').addEventListener('keydown', (e) => { if (e.key === 'Enter') $('#citySave').click(); });
  refreshWeather();
  setInterval(() => { if (!document.hidden) refreshWeather(); }, 15 * 60 * 1000);
}

init();

/* ---------------------------------------------------------------- hardware */

const HW_TYPES = { switch: 'Switch', dimmer: 'Dimmable light', servo: 'Servo', sensor: 'Sensor' };
const HW_SENSORS = { dht11: 'DHT11', dht22: 'DHT22', lm35: 'LM35', ultrasonic: 'HC-SR04', analog: 'analog' };
let hwEditing = null;   // device id being edited, '' for a new one

async function loadHardware() {
  try { state.hw = await getJSON('/api/hardware'); } catch (_) { return; }
  renderHardware();
}

async function saveHardware(patch, quiet = false) {
  try {
    state.hw = await sendJSON('/api/hardware', 'PUT', patch);
    renderHardware();
    renderDashboard();
    return true;
  } catch (e) {
    toast(e.message, 'error');
    return false;
  }
}

function hwChip() {
  const hw = state.hw; if (!hw) return ['Off', ''];
  const c = hw.config.connection, st = hw.status;
  if (c === 'off') return ['Off', ''];
  if (st.error) return ['Problem', 'failed'];
  if (st.connected) return [c === 'demo' ? 'Demo' : 'Connected', 'done'];
  return ['Not tested', 'waiting'];
}

function renderHardware() {
  const hw = state.hw; if (!hw) return;
  const c = hw.config.connection;
  $$('#hwConn button').forEach((b) => b.setAttribute('aria-checked', String(b.dataset.conn === c)));
  $('#hwUsb').hidden = c !== 'usb';
  $('#hwWifi').hidden = c !== 'wifi';
  $('#hwDemoNote').hidden = c !== 'demo';
  $('#hwTest').disabled = c === 'off';
  const [chipText, chipCls] = hwChip();
  const chip = $('#hwChip'); chip.textContent = chipText; chip.className = `status-chip ${chipCls}`;
  if (document.activeElement !== $('#hwHost')) $('#hwHost').value = hw.config.host || '';
  $('#hwKey').textContent = hw.config.key || '';
  const sel = $('#hwPort');
  const ports = state.hwPorts || [];
  sel.innerHTML = '';
  sel.append(el('option', { value: 'auto', text: 'Automatic (find the board)' }));
  for (const p of ports) sel.append(el('option', { value: p.port, text: `${p.port}: ${p.description}${p.likely ? ' (looks like a board)' : ''}` }));
  if (hw.config.port !== 'auto' && !ports.some((p) => p.port === hw.config.port)) sel.append(el('option', { value: hw.config.port, text: hw.config.port }));
  sel.value = hw.config.port;
  const needsSerial = c === 'usb' && state.features && !state.features.hardware;
  $('#hwUsbNote').innerHTML = '';
  if (needsSerial) {
    $('#hwUsbNote').append('USB boards need the Hardware component. ',
      el('button', { type: 'button', class: 'link-btn', text: 'Install it', onclick: (e) => installComponent('hardware', e.target) }));
  } else {
    $('#hwUsbNote').textContent = 'Plug the board in with a data USB cable. Close the Arduino IDE\'s Serial Monitor first: it blocks the port.';
  }
  renderDevices();
  const n = hw.config.devices.length;
  const badge = $('#hwCount'); badge.hidden = !n; badge.textContent = n;
}

function deviceLine(d) {
  const st = state.hw?.status?.state?.[d.id] || {};
  const where = d.type === 'sensor' ? `${HW_SENSORS[d.sensor]} on pin ${d.pin}${d.pin2 ? ` and ${d.pin2}` : ''}` : `pin ${d.pin}`;
  let now = '';
  if (d.type === 'sensor' && st.reading) now = st.reading;
  else if (d.type === 'servo' && st.angle !== undefined) now = `at ${st.angle}°`;
  else if (st.on !== undefined) now = st.on ? (d.type === 'dimmer' && st.level < 100 ? `on, ${st.level}%` : 'on') : 'off';
  return [`${HW_TYPES[d.type]}, ${where}${now ? ' · ' : ''}${now}`, !!st.on];
}

function renderDevices() {
  const hw = state.hw; const box = $('#hwDevices'); box.innerHTML = '';
  const devices = hw.config.devices;
  if (!devices.length && hwEditing === null) {
    box.append(el('div', { class: 'dev-empty', text: 'No devices yet. Add the things wired to your board, like a lamp on pin 13 or a DHT11 sensor on pin 2.' }));
  }
  const off = hw.config.connection === 'off';
  for (const d of devices) {
    const [line, on] = deviceLine(d);
    const acts = el('div', { class: 'acts' });
    const doIt = (op, value) => async (e) => {
      e.target.disabled = true;
      try {
        const r = await sendJSON('/api/hardware/do', 'POST', { id: d.id, op, value });
        state.hw.status = r.status; toast(r.text, r.ok ? '' : 'error'); renderHardware();
      } catch (err) { toast(err.message, 'error'); }
      e.target.disabled = false;
    };
    const btn = (text, op, value) => el('button', { type: 'button', class: 'btn', text, disabled: off, onclick: doIt(op, value) });
    if (d.type === 'switch') acts.append(btn('On', 'on'), btn('Off', 'off'));
    if (d.type === 'dimmer') acts.append(btn('On', 'on'), btn('50%', 'level', 50), btn('Off', 'off'));
    if (d.type === 'servo') acts.append(btn('Open', 'open'), btn('Close', 'close'));
    if (d.type === 'sensor') acts.append(btn('Read', 'read'));
    acts.append(el('button', { type: 'button', class: 'icon-btn', title: `Edit ${d.name}`, 'aria-label': `Edit ${d.name}`, onclick: () => openDeviceForm(d) }, icon('edit')),
      el('button', { type: 'button', class: 'icon-btn', title: `Remove ${d.name}`, 'aria-label': `Remove ${d.name}`, onclick: () => removeDevice(d) }, icon('trash')));
    box.append(el('div', { class: 'dev-row' }, el('div', { class: 'who' }, el('b', { text: d.name.length <= 3 ? d.name.toUpperCase() : d.name }), el('small', { class: on ? 'on' : '', text: line })), acts));
  }
}

function openDeviceForm(d) {
  hwEditing = d ? d.id : '';
  const f = $('#hwForm'); f.hidden = false;
  $('#dfName').value = d?.name || '';
  $('#dfType').value = d?.type || 'switch';
  $('#dfPin').value = d?.pin || '';
  $('#dfPin2').value = d?.pin2 || '';
  $('#dfSensor').value = d?.sensor || 'dht11';
  $('#dfOpen').value = d?.open_angle ?? 90;
  $('#dfClose').value = d?.close_angle ?? 0;
  $('#dfLow').checked = !!d?.active_low;
  $('#dfAliases').value = d?.aliases || '';
  $('#dfSave').textContent = d ? 'Save changes' : 'Add device';
  deviceFormFields();
  renderDevices();
  $('#dfName').focus();
}

function deviceFormFields() {
  const t = $('#dfType').value, s = $('#dfSensor').value;
  $$('.df-sensor').forEach((x) => { x.hidden = t !== 'sensor'; });
  $$('.df-echo').forEach((x) => { x.hidden = !(t === 'sensor' && s === 'ultrasonic'); });
  $$('.df-servo').forEach((x) => { x.hidden = t !== 'servo'; });
  $$('.df-switch').forEach((x) => { x.hidden = !(t === 'switch' || t === 'dimmer'); });
  $('#dfPinLabel').textContent = t === 'sensor' && s === 'ultrasonic' ? 'Trig pin' : 'Pin';
}

function closeDeviceForm() {
  hwEditing = null; $('#hwForm').hidden = true; renderDevices();
}

async function removeDevice(d) {
  if (!window.confirm(`Remove ${d.name}?`)) return;
  await saveHardware({ devices: state.hw.config.devices.filter((x) => x.id !== d.id) });
}

function bindHardware() {
  $$('#hwConn button').forEach((b) => {
    b.onclick = async () => {
      if (await saveHardware({ connection: b.dataset.conn }) && b.dataset.conn === 'usb') scanPorts(true);
      $('#hwResult').textContent = '';
    };
  });
  $('#hwPort').onchange = () => saveHardware({ port: $('#hwPort').value });
  let triedHost = null;
  const saveHost = () => {
    const v = $('#hwHost').value.trim();
    if (v === (state.hw?.config.host || '') || v === triedHost) return;
    triedHost = v;
    saveHardware({ host: v });
  };
  $('#hwHost').addEventListener('change', saveHost);
  $('#hwHost').addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); saveHost(); } });
  $('#hwNewKey').onclick = async () => {
    if (!window.confirm('Make a new key? You\'ll need to save the board code again and upload it to the board.')) return;
    if (await saveHardware({ new_key: true })) toast('New key made. Save the board code and upload it again.');
  };
  $('#hwScan').onclick = () => scanPorts(false);
  $('#hwTest').onclick = async () => {
    const out = $('#hwResult'); out.className = 'fine'; out.textContent = 'Checking…';
    $('#hwTest').disabled = true;
    try {
      const r = await sendJSON('/api/hardware/test', 'POST', {});
      state.hw.status = r.status; out.textContent = r.message; out.className = `fine ${r.ok ? 'ok' : 'bad'}`;
    } catch (e) { out.textContent = e.message; out.className = 'fine bad'; }
    renderHardware();
  };
  $('#hwSketch').onclick = async () => {
    try {
      const r = await sendJSON('/api/hardware/save-sketch', 'POST', {});
      toast('Saved to Documents › Arduino › EDITH_Board. Open it in the Arduino IDE, pick your board and port, then click Upload.');
      $('#hwResult').className = 'fine'; $('#hwResult').textContent = `Board code saved: ${r.path}`;
    } catch (e) { toast(e.message, 'error'); }
  };
  $('#hwAdd').onclick = () => openDeviceForm(null);
  $('#dfType').onchange = deviceFormFields;
  $('#dfSensor').onchange = deviceFormFields;
  $('#dfCancel').onclick = closeDeviceForm;
  $('#hwForm').onsubmit = async (e) => {
    e.preventDefault();
    const t = $('#dfType').value;
    const dev = { id: hwEditing || undefined, name: $('#dfName').value.trim(), type: t, pin: $('#dfPin').value.trim(), aliases: $('#dfAliases').value.trim() };
    if (t === 'switch' || t === 'dimmer') dev.active_low = $('#dfLow').checked;
    if (t === 'servo') { dev.open_angle = Number($('#dfOpen').value) || 0; dev.close_angle = Number($('#dfClose').value) || 0; }
    if (t === 'sensor') { dev.sensor = $('#dfSensor').value; if (dev.sensor === 'ultrasonic') dev.pin2 = $('#dfPin2').value.trim(); }
    const list = state.hw.config.devices.filter((d) => d.id !== hwEditing);
    const at = state.hw.config.devices.findIndex((d) => d.id === hwEditing);
    if (at >= 0) list.splice(at, 0, dev); else list.push(dev);
    if (await saveHardware({ devices: list })) { toast(hwEditing ? 'Device saved.' : `Added ${dev.name}.`); closeDeviceForm(); }
  };
}

async function scanPorts(quiet) {
  try {
    const r = await getJSON('/api/hardware/ports');
    state.hwPorts = r.ports;
    if (!quiet) toast(r.ports.length ? `Found ${r.ports.length} port${r.ports.length > 1 ? 's' : ''}.` : r.installed ? 'No USB boards found. Check the cable is plugged in.' : 'Install the Hardware component first.');
  } catch (e) { if (!quiet) toast(e.message, 'error'); }
  renderHardware();
}

function hardwareItem() {
  const hw = state.hw;
  if (!hw || hw.config.connection === 'off') return null;
  const n = hw.config.devices.length;
  const [chipText] = hwChip();
  const how = { usb: 'USB', wifi: 'Wi-Fi', demo: 'Demo board' }[hw.config.connection];
  return ['bolt', chipText === 'Problem' ? 'amber' : 'green', 'Hardware', `${how}, ${n} device${n === 1 ? '' : 's'}${chipText === 'Problem' ? ', not reachable' : ''}`, chipText === 'Problem' ? 'warn' : 'ok'];
}

/* ================================================================ 2.4: to-dos, study sessions, briefing */

function sayToEdith(text) {
  if (state.streaming) return;
  showView('chat');
  els.input.value = text;
  send();
}

async function loadTodos() {
  if (isWeb()) return;
  try { state.todos = (await getJSON('/api/todos')).items; } catch (_) { return; }
  renderTodos();
  renderTaskMini();
}

function renderTodos() {
  const box = $('#todoList'); if (!box) return;
  box.innerHTML = '';
  const open = state.todos.filter((t) => !t.done);
  const done = state.todos.filter((t) => t.done).sort((a, b) => (b.done_at || 0) - (a.done_at || 0)).slice(0, 15);
  if (!open.length && !done.length) box.append(el('div', { class: 'todo-empty', text: 'Nothing on your list. Add the first thing above.' }));
  for (const t of open.concat(done)) {
    const id = `todo-${t.id}`;
    const cb = el('input', { type: 'checkbox', id });
    cb.checked = !!t.done;
    cb.onchange = () => setTodoDone(t, cb.checked);
    box.append(el('div', { class: 'todo' + (t.done ? ' done' : '') }, cb, el('label', { for: id, text: t.text }),
      el('button', { type: 'button', class: 'icon-btn', title: 'Delete', 'aria-label': `Delete “${t.text}”`, onclick: () => deleteTodo(t) }, icon('trash'))));
  }
  $('#todoClear').hidden = !state.todos.some((t) => t.done);
}

async function setTodoDone(t, done) {
  try { await sendJSON(`/api/todos/${encodeURIComponent(t.id)}`, 'PUT', { done }); if (done) toast(`Ticked off “${t.text}”.`); } catch (e) { toast(e.message, 'error'); }
  loadTodos();
}

async function deleteTodo(t) {
  try { await sendJSON(`/api/todos/${encodeURIComponent(t.id)}`, 'DELETE'); } catch (e) { toast(e.message, 'error'); }
  loadTodos();
}

function pad2(n) { return String(n).padStart(2, '0'); }

function studyLeftText(cur) {
  const left = Math.max(0, Math.round(cur.end - Date.now() / 1000));
  const h = Math.floor(left / 3600);
  const clock = h ? `${h}:${pad2(Math.floor((left % 3600) / 60))}:${pad2(left % 60)}` : `${pad2(Math.floor(left / 60))}:${pad2(left % 60)}`;
  return `${clock} left`;
}

async function loadStudy() {
  if (isWeb()) return;
  try { state.study = await getJSON('/api/study'); } catch (_) { return; }
  // the engine's clock and this window's clock are the same laptop, but keep them lined up anyway
  if (state.study.current && state.study.now) {
    const skew = Date.now() / 1000 - state.study.now;
    state.study.current = { ...state.study.current, end: state.study.current.end + skew };
  }
  renderStudy();
  renderTaskMini();
  tickStudy();
}

function renderStudy() {
  const now = $('#studyNow'); if (!now || !state.study) return;
  const cur = state.study.current;
  const st = state.study.stats;
  const mins = (m) => (m < 60 ? `${m} min` : `${Math.floor(m / 60)} h${m % 60 ? ' ' + (m % 60) + ' min' : ''}`);
  now.innerHTML = '';
  if (cur) {
    const brk = cur.phase === 'break';
    now.append(el('div', { class: 'what' }, el('small', { text: brk ? 'Break' : `Focus${cur.topic ? ' · ' + cur.topic : ''} · ${cur.minutes} min` }),
      el('div', { class: 'study-clock' + (brk ? ' break' : ''), id: 'studyClock', text: studyLeftText(cur).replace(' left', '') })),
    el('div', { class: 'row-btns' },
      brk ? null : el('button', { type: 'button', class: 'btn', text: 'Take a break', onclick: () => studyAction('break') }),
      el('button', { type: 'button', class: 'btn btn-ghost btn-danger', text: brk ? 'End break' : 'Stop', onclick: () => studyAction('stop') })));
  } else {
    const def = state.settings?.focus_minutes || 25;
    now.append(el('div', { class: 'what' }, el('small', { text: 'Ready when you are' }), el('div', { class: 'study-clock', text: `${pad2(def)}:00` })),
      el('div', { class: 'row-btns' },
        el('button', { type: 'button', class: 'btn btn-primary', text: `Start ${def} min`, onclick: () => studyAction('start', def) }),
        def !== 50 ? el('button', { type: 'button', class: 'btn', text: 'Start 50 min', onclick: () => studyAction('start', 50) }) : null));
  }
  const stats = $('#studyStats'); stats.innerHTML = '';
  for (const [label, val] of [['Today', mins(st.today)], ['This week', mins(st.week)], ['Streak', `${st.streak} day${st.streak === 1 ? '' : 's'}`]]) {
    stats.append(el('div', { class: 'study-stat' }, el('small', { text: label }), el('b', { text: val })));
  }
  const bars = $('#studyBars'); bars.innerHTML = '';
  const top = Math.max(30, ...st.days.map((d) => d.minutes));
  st.days.forEach((d, i) => {
    const bar = el('div', { class: 'study-bar' + (i === st.days.length - 1 ? ' today' : ''), title: `${d.label}: ${mins(d.minutes)}` },
      el('em', { text: d.minutes ? String(d.minutes) : '' }), el('i', { style: `height:${Math.round((d.minutes / top) * 62)}px` }), el('small', { text: d.label }));
    bars.append(bar);
  });
  $('#studyNote').textContent = st.today ? `${mins(st.today)} today` : '';
}

function tickStudy() {
  const pill = $('#focusPill'); if (!pill) return;
  const cur = state.study?.current;
  pill.hidden = !cur;
  const sq = $('#sqStudyText');
  if (sq) {
    sq.textContent = cur ? studyLeftText(cur).replace(' left', '') : `Study ${state.settings?.focus_minutes || 25}m`;
    $('#sqStudy').classList.toggle('on', !!cur);
    $('#sqStudy').title = cur ? 'Study session running: open Tasks' : 'Start a study session';
  }
  if (!cur) return;
  const brk = cur.phase === 'break';
  pill.classList.toggle('break', brk);
  $('#focusPhase').textContent = brk ? 'Break' : (cur.topic ? cur.topic : 'Focus');
  const left = studyLeftText(cur);
  $('#focusLeft').textContent = left.replace(' left', '');
  const clock = $('#studyClock'); if (clock) clock.textContent = left.replace(' left', '');
  const mini = $('.today-row .study-left'); if (mini) mini.textContent = left;
  if (Date.now() / 1000 > cur.end + 3 && !state.study.refreshing) {
    state.study.refreshing = true;
    setTimeout(loadStudy, 1500);
  }
}

async function studyAction(op, minutes) {
  try {
    await sendJSON(`/api/study/${op}`, 'POST', op === 'start' ? { minutes } : {});
    if (op === 'start') toast(`Study session started: ${minutes} minutes. Phone away!`);
  } catch (e) { toast(e.message, 'error'); }
  loadStudy();
}


function showBriefing(text, speak) {
  const card = $('#briefCard'); if (!card || !text) return;
  $('#briefText').textContent = text;
  card.hidden = false;
  if (speak && state.settings.voice_replies && state.voice?.can_speak) {
    sendJSON('/api/voice/say', 'POST', { text, interrupt: true }).catch(() => {});
  }
}

async function startBriefing() {
  const ask = async () => {
    if (document.visibilityState !== 'visible') return false;
    let text = '';
    try { text = (await sendJSON('/api/briefing/auto', 'POST', {})).text; } catch (_) { return true; }
    if (text) showBriefing(text, true);
    return true;
  };
  if (!(await ask())) {
    const onVisible = async () => { if (await ask()) document.removeEventListener('visibilitychange', onVisible); };
    document.addEventListener('visibilitychange', onVisible);
  }
}

function bindDaily() {
  $('#todoForm').addEventListener('submit', async (e) => {
    e.preventDefault();
    const text = $('#todoInput').value.trim();
    if (!text) return;
    try { await sendJSON('/api/todos', 'POST', { text }); $('#todoInput').value = ''; } catch (err) { toast(err.message, 'error'); }
    loadTodos();
  });
  $('#todoClear').onclick = async () => {
    try { const r = await sendJSON('/api/todos/clear-done', 'POST', {}); toast(`Cleared ${r.removed} finished.`); } catch (e) { toast(e.message, 'error'); }
    loadTodos();
  };
  $('#focusStop').onclick = () => studyAction('stop');
  $('#briefClose').onclick = () => { $('#briefCard').hidden = true; };
  $('#briefSpeak').onclick = () => {
    if (!state.voice?.can_speak) { toast('Install Voice in Voice & control → Components first.', 'error'); return; }
    sendJSON('/api/voice/say', 'POST', { text: $('#briefText').textContent, interrupt: true }).catch(() => {});
  };
  const save = (key, fn) => async () => { await saveSettings({ [key]: fn() }); };
  $('#briefingWhen').onchange = () => {
    const v = $('#briefingWhen').value;
    saveSettings(v === 'off' ? { daily_greeting: false } : { daily_greeting: true, briefing_when: v });
  };
  $('#batteryAlerts').onchange = save('battery_alerts', () => $('#batteryAlerts').checked);
  $('#focusMinutes').onchange = async () => { await saveSettings({ focus_minutes: parseInt($('#focusMinutes').value, 10) }); renderStudy(); };
}

/* ================================================================ Auto mode for the local brain */

async function renderJobs(models) {
  const box = $('#jobBox'); if (!box) return;
  box.hidden = models.length < 2;
  if (box.hidden) return;
  let info;
  try { info = await getJSON('/api/localpick'); } catch (_) { return; }
  const rows = $('#jobRows'); rows.innerHTML = '';
  $('#jobNote').textContent = info.auto ? 'Auto is on' : 'Choose “Auto” above (or in the chat\'s model menu) to use this';
  for (const [job, label] of Object.entries(JOBS)) {
    const r = info.roles[job] || {};
    const sel = el('select', { class: 'select', 'aria-label': `Model for ${label}` });
    sel.append(el('option', { value: '', text: r.guess ? `EDITH decides (${r.guess})` : job === 'vision' ? 'EDITH decides (none can see pictures yet)' : 'EDITH decides' }));
    for (const id of info.models) sel.append(el('option', { value: id, text: id }));
    sel.value = r.chosen || '';
    sel.onchange = async () => { await saveSettings({ local_roles: { [job]: sel.value } }); renderJobs(models); };
    rows.append(el('label', { class: 'job-row' }, el('span', { text: label }), sel));
  }
}

/* ================================================================ message times and the Speak button */

function msgTime(ts) {
  const d = new Date(ts);
  const time = d.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' }).toLowerCase();
  const today = new Date();
  if (d.toDateString() === today.toDateString()) return time;
  const yesterday = new Date(today); yesterday.setDate(today.getDate() - 1);
  if (d.toDateString() === yesterday.toDateString()) return `Yesterday, ${time}`;
  return `${d.getDate()} ${d.toLocaleDateString([], { month: 'short' })}${d.getFullYear() !== today.getFullYear() ? ' ' + d.getFullYear() : ''}, ${time}`;
}

function fullTime(ts) {
  return new Date(ts).toLocaleString([], { weekday: 'short', day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', second: '2-digit' });
}

function resetSpeakButton() {
  const b = state.speakBtn; if (!b) return;
  clearTimeout(state.speakTimer);
  state.speakHeard = false;
  b.classList.remove('on');
  b.replaceChildren(icon('speaker'));
  b.title = b.dataset.title; b.setAttribute('aria-label', b.dataset.title);
  state.speakBtn = null;
}

function speakButton(text, what) {
  const title = `Speak ${what}`;
  const btn = el('button', { type: 'button', class: 'speak-btn', title, 'aria-label': title }, icon('speaker'));
  btn.dataset.title = title;
  btn.onclick = async () => {
    if (state.speakBtn === btn) {            // speaking this one: stop
      sendJSON('/api/voice/stop', 'POST', {}).catch(() => {});
      resetSpeakButton();
      return;
    }
    if (isWeb()) { toast('Speaking works in the app on your laptop.'); return; }
    if (!state.voice?.can_speak) { toast('Install Voice in Voice & control → Components to hear EDITH.', 'error'); return; }
    resetSpeakButton();
    state.speakBtn = btn;
    state.speakHeard = false;
    state.speakTimer = setTimeout(() => { if (state.speakBtn === btn && !state.speakHeard) resetSpeakButton(); }, 20000);
    btn.classList.add('on');
    btn.replaceChildren(icon('stop'));
    btn.title = 'Stop speaking'; btn.setAttribute('aria-label', 'Stop speaking');
    try { await sendJSON('/api/voice/say', 'POST', { text, interrupt: true }); } catch (e) { toast(e.message, 'error'); resetSpeakButton(); }
  };
  return btn;
}

/* ================================================================ alarm sounds and the ringing banner */

async function loadTones() {
  if (isWeb()) return;
  let t;
  try { t = await getJSON('/api/tones'); } catch (_) { return; }
  state.tones = t;
  for (const which of ['alarm', 'reminder']) {
    const sel = $(which === 'alarm' ? '#alarmTone' : '#reminderTone');
    sel.innerHTML = '';
    for (const [id, name] of Object.entries(t.builtin)) sel.append(el('option', { value: id, text: name }));
    sel.append(el('option', { value: 'custom', text: t.custom[which] ? `Your sound: ${t.custom[which]}` : 'Your own sound (MP3 or WAV)…' }));
    if (t.custom[which]) sel.append(el('option', { value: 'pick', text: 'Choose a different sound…' }));
    sel.append(el('option', { value: 'none', text: 'No sound, just EDITH\u2019s voice' }));
    sel.value = t[which] || (which === 'alarm' ? 'classic' : 'chime');
    sel.dataset.saved = sel.value;
  }
  if (t.ringing && t.ringing.kind === 'alarm') showRinging(t.ringing);
}

function pickToneFile(which) {
  const input = $('#toneFile');
  input.value = '';
  input.onchange = async () => {
    const file = input.files[0];
    if (!file) { loadTones(); return; }
    if (file.size > 15 * 1024 * 1024) { toast('That file is too big. Pick one under 15 MB.', 'error'); loadTones(); return; }
    const data = await new Promise((resolve, reject) => {
      const r = new FileReader();
      r.onload = () => resolve(String(r.result).split(',')[1] || '');
      r.onerror = () => reject(r.error);
      r.readAsDataURL(file);
    });
    try {
      const res = await sendJSON('/api/tones/custom', 'POST', { which, name: file.name, data });
      toast(`${which === 'alarm' ? 'Alarms' : 'Timers and reminders'} will play ${res.name}.`);
      try { state.settings = await getJSON('/api/settings'); } catch (_) { /* keep the old copy */ }
    } catch (e) { toast(e.message, 'error'); }
    loadTones();
  };
  input.click();
}

function bindTones() {
  for (const which of ['alarm', 'reminder']) {
    const sel = $(which === 'alarm' ? '#alarmTone' : '#reminderTone');
    sel.onchange = async () => {
      if (sel.value === 'pick' || (sel.value === 'custom' && !state.tones?.custom[which])) { pickToneFile(which); return; }
      await saveSettings({ [`${which}_tone`]: sel.value });
      sel.dataset.saved = sel.value;
    };
    const test = $(which === 'alarm' ? '#alarmToneTest' : '#reminderToneTest');
    test.onclick = async () => {
      if (test.dataset.playing) {
        sendJSON('/api/tones/stop', 'POST', {}).catch(() => {});
        delete test.dataset.playing; test.lastChild.textContent = 'Test'; return;
      }
      try {
        const r = await sendJSON('/api/tones/test', 'POST', { which });
        if (!r.ok) { toast('That one is set to no sound: EDITH just speaks.'); return; }
        test.dataset.playing = '1'; test.lastChild.textContent = 'Stop';
        setTimeout(() => { if (test.dataset.playing) { delete test.dataset.playing; test.lastChild.textContent = 'Test'; } }, 6000);
      } catch (e) { toast(e.message, 'error'); }
    };
  }
  $('#ringStop').onclick = async () => { try { await sendJSON('/api/tones/stop', 'POST', {}); } catch (_) { /* already stopped */ } hideRinging(); };
  $('#ringSnooze').onclick = async () => {
    try {
      const r = await sendJSON('/api/tones/snooze', 'POST', { minutes: 5 });
      if (r.ok) toast(`Snoozed. I'll ring again ${r.when}.`);
    } catch (e) { toast(e.message, 'error'); }
    hideRinging();
  };
}

function showRinging(ev) {
  const b = $('#ringBanner'); if (!b) return;
  $('#ringTitle').textContent = ev.label && !['Alarm', 'Reminder', 'Timer'].includes(ev.label) ? ev.label : 'Alarm';
  $('#ringLine').textContent = ev.text || '';
  $('#ringSnooze').hidden = ev.snooze === false;
  b.hidden = false;
  $('#ringStop').focus();
  EdithCore.setState('busy');
}

function hideRinging() {
  const b = $('#ringBanner'); if (!b || b.hidden) return;
  b.hidden = true;
  renderChrome();
  loadAlarms();
}
