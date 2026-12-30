/* kontainy — the window.
 *
 * Every engine answer goes through call(); nothing here knows a command.
 * Text that came from an engine is escaped with esc() before it joins any
 * markup, and the page's policy refuses to run a script that is not this one.
 */
'use strict';
const $ = s => document.querySelector(s);
const esc = t => String(t ?? '').replace(/[&<>"']/g, c => '&#' + c.charCodeAt(0) + ';');
const same = (a, b) => JSON.stringify(a) === JSON.stringify(b);
const copy = x => JSON.parse(JSON.stringify(x));
const chev = '<svg viewBox="0 0 10 16" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true"><path d="M2 2l6 6-6 6"/></svg>';

// --- talking to the engines ------------------------------------------------
let bridge = null, turn = 0;
const waiting = new Map();
function call(method, ...args) {
  return new Promise((ok, no) => {
    const id = ++turn;
    let step = null;
    if (typeof args.at(-1) === 'function') step = args.pop();
    waiting.set(id, { ok, no, step });
    bridge.ask(id, method, JSON.stringify(args));
  });
}
function answered(id, kind, text) {
  const w = waiting.get(id);
  if (!w) return;
  const data = JSON.parse(text);
  if (kind === 'step') { w.step?.(data); return; }
  waiting.delete(id);
  kind === 'ok' ? w.ok(data) : w.no(new Error(data));
}

// --- what is on the screen --------------------------------------------------
let info = null, eng = 'all', kind = 0, sel = '', q = '';
let det = null, base = null, now = null;           // one container's values
let own = null, dirty = {};                        // an engine's own settings
let stores = {}, busy = {}, drawn = '', lf = '';
const got = {}, opened = new Set(['Ports']);
const E = id => info.engines.find(e => e.id === id);
const things = () => Object.entries(got).filter(([e]) => eng === 'all' || e === eng).flatMap(([, d]) => d.things);
const cur = () => Object.values(got).flatMap(d => d.things).find(t => t.id === sel);
const boxed = e => e === 'docker' || e === 'podman';
const engOf = id => id.split('|')[0];
const kinds = () => eng === 'all' || !E(eng).here ? [] :
  boxed(eng) ? [E(eng).word, 'Images', 'Volumes', 'Networks', 'Settings'] : [E(eng).word];
const on = () => kinds()[kind] || '';

// --- small things people see ------------------------------------------------
let timer;
function toast(text, code = '', label = '', does = null) {
  const t = $('#toast');
  t.innerHTML = `<div>${esc(text)}${code ? `<code>${esc(code)}</code>` : ''}</div>${label ? `<button>${esc(label)}</button>` : ''}`;
  t.hidden = false;
  t.style.bottom = $('#save').hidden ? '' : $('#save').offsetHeight + 16 + 'px';
  if (label) t.querySelector('button').onclick = () => { t.hidden = true; does(); };
  clearTimeout(timer);
  timer = setTimeout(() => { t.hidden = true; }, label ? 9000 : 6000);
}
const D = () => $('#dlg');
function box(title, body, buttons) {
  const d = D();
  d.innerHTML = `<div class="form"><h2>${esc(title)}</h2>${body}<div class="acts" style="justify-content:flex-end">${buttons.map((b, i) => `<button class="b ${b.main ? 'main' : ''}" data-i="${i}">${esc(b.text)}</button>`).join('')}</div></div>`;
  d.querySelectorAll('[data-i]').forEach(b => { b.onclick = () => { const x = buttons[b.dataset.i]; if (!x.stay) d.close(); x.does?.(); }; });
  if (!d.open) d.showModal();
}
function failed(what, error) {
  const text = error.message || String(error), lines = text.split('\n');
  if (text.length < 150 && lines.length === 1) toast(`${what}. ${text}`, '', 'Close', () => {});
  else box(what, `<p>${esc(lines[0])}</p>${lines.length > 1 ? `<pre class="said">${esc(lines.slice(1).join('\n'))}</pre>` : ''}`, [{ text: 'Close', main: true }]);
}
function sure(title, text, word, does) {
  box(title, `<p>${esc(text)}</p>`, [{ text: 'Cancel' }, { text: word, main: true, does }]);
}

// --- the list ----------------------------------------------------------------
async function read(e) {
  try { got[e] = await call('things', e); }
  catch (x) { got[e] = { engine: e, here: true, things: [], problems: [{ place: '', say: x.message, raw: x.message }], places: [] }; }
}
let reading = false;
async function refresh(force) {
  if (reading && !force) return;
  reading = true;
  const wanted = info.engines.filter(e => e.here && (eng === 'all' || e.id === eng));
  await Promise.all(wanted.map(e => read(e.id)));
  reading = false;
  if (!cur() && things().length && !on().match(/Images|Volumes|Networks|Settings/)) choose((things().find(t => t.state === 'bad') || things()[0]).id, true);
  list(); head();
}
const say = t => busy[t.id] || (t.say + (t.memory ? ', ' + t.memory + ' memory' : ''));
let lastList = '';
function list() {
  const bad = e => (got[e]?.things || []).filter(t => t.state === 'bad').length;
  $('#plat').innerHTML = [{ id: 'all', name: 'All', here: true }, ...info.engines].map(e =>
    `<button data-e="${e.id}" class="${e.id === eng ? 'on' : ''} ${e.here ? '' : 'no'}" ${e.id === eng ? 'aria-current="true"' : ''}>${esc(e.name)}${e.id !== 'all' && bad(e.id) ? `<i title="${bad(e.id)} needs you">${bad(e.id)}</i>` : ''}</button>`).join('');
  $('#kinds').innerHTML = kinds().map((k, i) => `<button data-k="${i}" class="${i === kind ? 'on' : ''}">${esc(k)}</button>`).join('');
  let h = '';
  const k = on();
  if (k === 'Settings') h = `<p class="off mute">These belong to ${esc(E(eng).name)} itself and reach everything it runs.</p>`;
  else if (/Images|Volumes|Networks/.test(k)) h = storeList(k.toLowerCase());
  else h = thingList();
  if (h === lastList) return;
  lastList = h;
  const l = $('#list'), y = l.scrollTop, held = document.activeElement?.closest?.('#list') && document.activeElement.dataset;
  l.innerHTML = h; l.scrollTop = y;
  if (held) { const key = held.c ? `[data-c="${CSS.escape(held.c)}"]` : held.s ? `[data-s="${CSS.escape(held.s)}"]` : ''; if (key) l.querySelector(key)?.focus(); }
}
function thingList() {
  let h = '';
  for (const e of info.engines.filter(x => eng === 'all' ? x.here : x.id === eng)) {
    const d = got[e.id];
    if (!e.here) { h += `<div class="off"><h2>${esc(e.name)} is not on this computer</h2><p>What it runs appears here once it is installed.</p><button class="b main" data-classic="${e.id}">Install it</button></div>`; continue; }
    if (!d) { h += `<p class="off mute">Reading ${esc(e.name)}…</p>`; continue; }
    for (const p of d.problems) h += `<div class="off"><h2>${esc(e.name)}${p.place && d.places.length > 1 ? ', ' + esc(p.place) : ''}</h2><p title="${esc(p.raw)}">${esc(p.say)}</p>${d.start ? `<button class="b main" data-startengine="${e.id}">Start ${esc(e.name)}</button>` : ''}</div>`;
    if (!d.things.length && !d.problems.length && eng !== 'all') h += `<div class="off"><h2>Nothing here yet</h2>${boxed(e.id) ? '<p>Choose a database, a web server or any image.</p><button class="b main" data-new="1">Run something</button>' : ''}</div>`;
    const many = d.places.length > 1, key = t => (many ? t.place + '|' : '|') + t.group;
    for (const g of [...new Set(d.things.map(key))].sort((a, b) => (a.endsWith('|') - b.endsWith('|')) || a.localeCompare(b))) {
      const rows = d.things.filter(t => key(t) === g), [place, name] = g.split('|'), up = rows.some(t => t.on), able = name && rows.length > 1 && rows.every(t => t.switch);
      const title = [name || (d.things.some(t => t.group) ? 'Others' : eng === 'all' ? '' : e.word), place].filter(Boolean).join(', ');
      h += `<div class="g"><span>${esc(title || e.name)}${eng === 'all' && title ? ` <span class="mute" style="font-weight:400">${esc(e.name)}</span>` : ''}</span>${able ? `<button data-many="${esc(rows.map(t => t.id).join('\n'))}" data-to="${up ? 0 : 1}">${up ? 'Stop all' : 'Start all'}</button>` : ''}</div><div class="box">`
        + rows.map(row).join('') + '</div>';
    }
  }
  return h;
}
function row(t) {
  const b = busy[t.id];
  return `<div class="row ${t.state === 'bad' && !b ? 'bad' : ''} ${t.id === sel ? 'on' : ''}"><button data-c="${esc(t.id)}" ${t.id === sel ? 'aria-current="true"' : ''}><b>${esc(t.name)}</b><small>${esc(say(t))}</small></button>${t.fix && !b ? `<button class="b" data-fix="${esc(t.id)}">Fix</button>` : t.switch ? `<input type="checkbox" class="sw" role="switch" data-s="${esc(t.id)}" aria-label="${esc(t.name)} on or off" ${(b ? /^Start/.test(b) : t.on) ? 'checked' : ''} ${b ? 'disabled' : ''}>` : ''}</div>`;
}
function storeList(k) {
  const s = stores[eng + k];
  if (!s) return `<p class="off mute">Reading…</p>`;
  const spare = s.rows.filter(r => !r.used.length && r.known && !r.fixed);
  let h = s.problems.map(p => `<p class="off">${esc(p)}</p>`).join('');
  h += `<div class="g"><button data-add="${k}">${{ images: 'Download an image', volumes: 'Make a volume', networks: 'Make a network' }[k]}</button>${spare.length ? `<button data-clean="${k}">Remove ${spare.length} unused</button>` : ''}</div>`;
  if (!s.rows.length) return h + `<p class="off mute">There are no ${k} yet.</p>`;
  return h + '<div class="box">' + s.rows.map((r, i) => `<div class="row"><button data-r="${i}" title="${esc(r.name)}"><b>${esc(short(r.name))}</b><small>${esc([r.about, r.fixed ? 'part of the engine' : r.used.length ? 'used by ' + r.used.slice(0, 3).join(', ') + (r.used.length > 3 ? '…' : '') : r.known ? 'not used' : 'use unknown'].filter(Boolean).join(', '))}</small></button>${k === 'images' ? `<button class="b" data-run="${i}">Run</button>` : ''}${r.used.length || r.fixed || !r.known ? '' : `<button class="b" data-rm="${i}">Remove</button>`}</div>`).join('') + '</div>';
}
const short = n => /^[0-9a-f]{64}$/.test(n) ? n.slice(0, 12) + ' (no name)' : n.replace(/^docker\.io\/(library\/)?/, '').replace(/^sha256:([0-9a-f]{12}).*/, '$1');
async function loadStore(k) {
  const e = eng;
  try { stores[e + k] = await call('store', e, k); } catch (x) { stores[e + k] = { rows: [], problems: [x.message] }; }
  if (eng === e) list();
}

// --- the page on the right ---------------------------------------------------
async function choose(id, quiet) {
  if (unsaved() && id !== sel) return leave(() => choose(id, quiet));
  sel = id; det = base = now = own = null; dirty = {}; q = '';
  if (eng !== 'all') eng = engOf(id);
  kind = 0;
  list(); page();
  if (!quiet) $('#app').classList.add('open');
  await loadDetail();
}
async function loadDetail() {
  const id = sel;
  try {
    const d = await call('detail', id);
    if (id !== sel) return;
    det = d;
    if (d.values) { base = d.values; now = copy(d.values); }
  } catch (x) { if (id === sel) det = { error: x.message }; }
  if (id === sel) page();
}
const unsaved = () => (now && !same(base, now)) || Object.keys(dirty).length > 0;
function leave(then) {
  box('Leave without saving?', '<p>What you changed here is not saved yet.</p>', [{ text: 'Stay' }, { text: 'Leave', main: true, does: () => { now = base ? copy(base) : null; dirty = {}; then(); } }]);
}
const when = n => { const m = n.match(/(\d{4})(\d\d)(\d\d)(\d\d)(\d\d)\d\d$/); return m ? new Date(+m[1], m[2] - 1, +m[3], +m[4], +m[5]).toLocaleString([], { day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' }) : n; };
function headHtml(t) {
  const run = t.on, b = busy[t.id], box_ = boxed(engOf(t.id));
  return `<div><h1>${esc(t.name)}</h1><p>${esc([b || (t.since || t.say).replace(/Less|About/g, x => x.toLowerCase()), t.image].filter(Boolean).join(', '))}</p></div><div class="acts">`
    + (box_ ? (run ? t.open.slice(0, 2).map((p, i) => `<button class="b ${i ? '' : 'main'}" data-a="open" data-p="${esc(p)}">Open localhost:${esc(p)}</button>`).join('') + '<button class="b" data-a="restart">Restart</button>' : t.fix ? '' : '<button class="b main" data-a="start">Start</button>')
      + `<button class="b" data-a="logs">Logs</button>${run ? '<button class="b" data-a="term">Terminal</button>' : ''}<div class="rel"><button class="b" data-a="more" aria-haspopup="true">More</button><div id="more" hidden></div></div>` : '') + '</div>';
}
let lastHead = '';
function head(force) {
  const t = cur(), h = $('#head');
  if (!t || !h || on() === 'Settings') return;
  const why = t.state === 'bad' && !busy[t.id] ? `<div id="why"><div><b>${esc(t.say)}</b><p>${t.fix ? 'Give it more room and it can start again.' : 'Its logs usually name the setting that is missing or wrong.'}</p></div>${t.fix ? `<button class="b main" data-a="fix">Give it ${esc(t.fix)} and start</button>` : '<button class="b main" data-a="logs">Show the logs</button>'}</div>` : '';
  const old = t.earlier.length ? `<div class="note old"><span>Kept from before your last change, ${esc(when(t.earlier[0]))}${t.earlier.length > 1 ? `, and ${t.earlier.length - 1} older` : ''}.</span><span class="acts"><button class="b" data-a="back">Go back to it</button><button class="b" data-a="forget">Delete ${t.earlier.length > 1 ? 'them' : 'it'}</button></span></div>` : '';
  const html = headHtml(t) + '\u0000' + why + old;
  if (html === lastHead && !force) return;
  if ($('#more') && !$('#more').hidden && !force) return;
  lastHead = html;
  h.innerHTML = headHtml(t); $('#under').innerHTML = why + old;
}
function page() {
  const P = $('#page');
  lastHead = '';
  if (on() === 'Settings') return enginePage();
  const t = cur();
  if (!t) { P.innerHTML = eng !== 'all' && E(eng) && !E(eng).here ? '' : '<p class="mute" style="padding-top:20px">Choose something on the left.</p>'; save(); return; }
  P.innerHTML = '<button id="back">Back to the list</button><div class="head" id="head"></div><div id="under"></div><div id="rest"></div>';
  head(true);
  const R = $('#rest');
  if (!det) { R.innerHTML = '<p class="mute" style="padding-top:20px">Reading its settings…</p>'; save(); return; }
  if (det.error) { R.innerHTML = `<p style="padding-top:20px">${esc(det.error)}</p>`; save(); return; }
  if (det.facts) {
    R.innerHTML = `<div class="acts" style="margin-top:16px">${det.actions.map(a => `<button class="b" data-do="${esc(a.verb)}" title="${esc(a.command)}">${esc(a.label)}</button>`).join('')}</div><dl class="box facts" style="margin:16px 0">${det.facts.map(f => `<div><dt>${esc(f[0])}</dt><dd>${esc(f[1])}</dd></div>`).join('')}</dl><button class="add" data-classic="${engOf(sel)}">More about ${esc(E(engOf(sel)).name)}</button>`;
    save(); return;
  }
  R.innerHTML = (det.refuse ? `<div class="note">${esc(det.refuse)}</div>` : '') + (det.note ? `<div class="note">${esc(det.note)}</div>` : '')
    + (det.lost.length ? `<div class="note">kontainy cannot carry these over, so saving would lose them: ${esc(det.lost.join(', '))}.</div>` : '')
    + `<input class="in" id="q" placeholder="Find a setting, like memory or port" aria-label="Find a setting" value="${esc(q)}"><div class="box" id="secs"></div><datalist id="mem">${['128m', '256m', '512m', '1g', '2g', '4g', '8g'].map(x => `<option value="${x}">`).join('')}</datalist><datalist id="cpu">${['0.5', '1', '2', '4'].map(x => `<option value="${x}">`).join('')}</datalist><datalist id="nets">${det.networks.map(x => `<option value="${esc(x)}">`).join('')}</datalist>`;
  $('#q').oninput = e => { q = e.target.value; secs(); };
  secs();
}

// --- one container's settings --------------------------------------------------
const knobs = () => info.knobs[engOf(sel)];
const knob = k => knobs().find(x => x.key === k);
const spelt = v => String(v).replace(/^(\d+(?:\.\d+)?)([kmgt])b?$/i, (_, n, u) => `${n} ${u.toUpperCase()}B`);
const RESTART = { no: 'Stays off when it stops', 'on-failure': 'Starts again after a failure', 'unless-stopped': 'Starts with the computer', always: 'Always starts again' };
const NONE = { Ports: 'Cannot be reached from outside', 'Saved data': 'Nothing is kept', 'Memory and CPU': 'No limit', Environment: 'None', Network: 'Standard', Health: 'Not checked', Security: 'As the image was made', Devices: 'None', Labels: 'None' };
function brief(k, v) {
  if (v === '' || v === false || (Array.isArray(v) && !v.length)) return '';
  switch (k.key) {
    case 'ports': return v.map(([a, b]) => `${a ? (a.includes(':') ? a : 'localhost:' + a) : 'any port'} → ${b}`).join(', ');
    case 'volumes': return v.map(p => short(p[0])).join(', ');
    case 'env': return `${v.length} ${v.length > 1 ? 'values' : 'value'}: ${v.map(p => p[0]).join(', ')}`;
    case 'memory': return 'up to ' + spelt(v);
    case 'cpus': return v + (v === '1' ? ' core' : ' cores');
    case 'restart': return RESTART[v] || v;
    case 'network': return v;
    case 'command': return v;
  }
  if (v === true) return k.title;
  if (Array.isArray(v)) return `${k.title}: ${v.map(x => Array.isArray(x) ? x[0] : x).join(', ')}`;
  return `${k.title}: ${spelt(v)}`;
}
const sum = g => knobs().filter(k => k.group === g).map(k => brief(k, now[k.key])).filter(Boolean).join(', ');
const moved = k => !same(base[k], now[k]);
const hush = n => /PASS|SECRET|TOKEN|KEY|PWD/i.test(n);
function field(k) {
  const v = now[k.key], id = `s-${k.key}`, c = moved(k.key) ? 'ch' : '';
  const hint = (k.hint ? `<p>${esc(k.hint)}</p>` : '') + (k.danger ? '<p class="warn">Be sure before you turn this on.</p>' : '');
  if (k.kind === 'pairs') return `<div class="f wide ${c}" data-f="${k.key}"><div class="l">${esc(k.title)}${hint}<div>${v.map((p, i) => pair(k, p, i)).join('')}</div><button class="add" data-more="${k.key}">+ Add</button></div></div>`;
  if (k.kind === 'list') return `<div class="f wide ${c}" data-f="${k.key}"><div class="l">${esc(k.title)}${hint}<div>${v.map((x, i) => item(k, x, i)).join('')}</div><button class="add" data-more="${k.key}">+ Add</button></div></div>`;
  let x;
  if (k.kind === 'switch') x = `<input type="checkbox" role="switch" class="sw" id="${id}" data-one="${k.key}" ${v ? 'checked' : ''}>`;
  else if (k.kind === 'choice') x = `<select class="in" id="${id}" data-one="${k.key}">${[...new Set([...k.choices, v])].map(o => `<option value="${esc(o)}" ${o === v ? 'selected' : ''}>${esc(RESTART[o] || o)}</option>`).join('')}</select>`;
  else x = `<input class="in" id="${id}" data-one="${k.key}" value="${esc(v)}" placeholder="${k.kind === 'memory' || k.kind === 'cpu' ? 'No limit' : 'Not set'}" ${{ memory: 'list="mem"', cpu: 'list="cpu"' }[k.kind] || (k.key === 'network' ? 'list="nets"' : '')} spellcheck="false">`;
  return `<div class="f ${c}" data-f="${k.key}"><div><label for="${id}">${esc(k.title)}</label>${hint}</div>${x}</div>`;
}
const pair = (k, p, i) => `<div class="pr"><input class="in mono" data-side="0" ${i ? '' : `id="s-${k.key}"`} aria-label="${esc(k.left)}" placeholder="${esc(k.left)}" value="${esc(p[0])}" spellcheck="false"><span>${{ ports: 'goes to', volumes: 'is kept as' }[k.key] || 'is'}</span><input class="in mono" data-side="1" aria-label="${esc(k.right)}" placeholder="${esc(k.right)}" value="${esc(p[1])}" spellcheck="false" ${k.key === 'env' && hush(p[0]) ? 'type="password" data-hush="1"' : ''}><button data-del="${k.key}" aria-label="Remove this line">✕</button></div>`;
const item = (k, x, i) => `<div class="li"><input class="in mono" ${i ? '' : `id="s-${k.key}"`} aria-label="${esc(k.title)}" value="${esc(x)}" spellcheck="false"><button data-del="${k.key}" aria-label="Remove this line">✕</button></div>`;
function secs() {
  const S = $('#secs');
  if (!S || !now) return;
  const n = q.trim().toLowerCase();
  if (n) {
    const hits = knobs().filter(k => n.split(/\s+/).every(w => (k.key + ' ' + k.title + ' ' + k.hint + ' ' + k.flag + ' ' + k.group).toLowerCase().includes(w)));
    S.innerHTML = hits.length ? `<div class="in-sec" style="padding-top:8px">${hits.map(field).join('')}</div>` : '<p class="mute" style="padding:16px">No setting has that word. Try a simpler one.</p>';
  } else S.innerHTML = [...new Set(knobs().map(k => k.group))].map(g => {
    const t = sum(g), o = opened.has(g), ch = knobs().some(k => k.group === g && moved(k.key));
    return `<div class="sec ${o ? 'op' : ''} ${ch ? 'ch' : ''}" data-g="${esc(g)}"><button aria-expanded="${o}"><b>${esc(g)}</b><span class="${t ? '' : 'none'}">${esc(t || NONE[g] || 'Standard')}</span>${chev}</button>${o ? `<div class="in-sec">${knobs().filter(k => k.group === g).map(field).join('')}</div>` : ''}</div>`;
  }).join('');
  save();
}
function take(el) {                                  // from the boxes into `now`
  const f = el.closest('[data-f]');
  if (!f) return;
  const k = knob(f.dataset.f);
  if (k.kind === 'pairs') now[k.key] = [...f.querySelectorAll('.pr')].map(r => [...r.querySelectorAll('input')].map((i, n) => k.key === 'env' && n || k.key === 'labels' && n ? i.value : i.value.trim())).filter(p => p[0] || p[1]);
  else if (k.kind === 'list') now[k.key] = [...f.querySelectorAll('.li input')].map(i => i.value.trim()).filter(Boolean);
  else now[k.key] = k.kind === 'switch' ? el.checked : el.value.trim();
  f.classList.toggle('ch', moved(k.key));
  const s = f.closest('.sec');
  if (s) {
    const g = s.dataset.g, t = sum(g), sp = s.querySelector('button>span');
    sp.textContent = t || NONE[g] || 'Standard'; sp.className = t ? '' : 'none';
    s.classList.toggle('ch', knobs().some(x => x.group === g && moved(x.key)));
  }
  save();
}
let ask = 0;
async function save() {
  const S = $('#save');
  if (own) return saveOwn();
  if (!now || busy[sel] || same(base, now)) { S.hidden = true; ask++; return; }
  const mine = ++ask;
  await new Promise(r => setTimeout(r, S.hidden ? 0 : 160));
  if (mine !== ask) return;
  let p;
  try { p = await call('preview', sel, base, now); } catch (x) { p = { count: 1, wrong: x.message, command: '' }; }
  if (mine !== ask) return;
  if (!p.count) { S.hidden = true; return; }
  const t = cur(), stop = p.wrong || (!p.live && det.refuse);
  const effect = stop || (p.live ? 'Works at once, nothing restarts.' : (t.on ? `${t.name} is made again and is away for a few seconds.` : `${t.name} is made again.`) + ' Its saved data stays; anything else it wrote stays only in the copy that is kept.');
  S.innerHTML = `<div><b>${p.count} ${p.count > 1 ? 'changes' : 'change'}.</b> <span class="${stop ? 'bad' : ''}">${esc(effect)}</span><code>${esc(p.command)}</code></div><div class="acts"><button class="b" id="drop">Discard</button><button class="b main" id="do" ${stop ? 'disabled style="opacity:.45"' : ''}>Save</button></div>`;
  S.hidden = false;
  $('#drop').onclick = () => { now = copy(base); secs(); };
  $('#do').onclick = () => commit(p);
}
async function commit(p) {
  if (busy[sel]) return;
  const id = sel, t = cur(), wanted = copy(now);
  if (det.lost.length && !p.live && !commit.sure) {
    return sure('Some settings would be lost', `kontainy cannot carry over ${det.lost.join(', ')}. The container is kept, so you can go back.`, 'Save anyway', () => { commit.sure = true; commit(p); commit.sure = false; });
  }
  $('#save').hidden = true; ask++;
  busy[id] = 'Saving'; list(); head(true); $('#page').setAttribute('aria-busy', 'true');
  try {
    const r = await call('save', id, wanted);
    if (id === sel) { base = copy(wanted); now = copy(wanted); }
    toast(`${t.name} is saved`, p.command, 'Undo', () => r.earlier ? goBack(id, r.earlier) : undoLive(id, p, wanted));
    undoLive.old = copy(det.values);
  } catch (x) { failed(`${t.name} was not changed, it is as it was`, x); }
  delete busy[id]; $('#page').removeAttribute('aria-busy');
  await refresh(true);
  if (id === sel) { const keep = now; await loadDetail(); if (keep && !same(keep, base) && det.values) { now = keep; secs(); } }
}
async function undoLive(id) {
  if (busy[id]) return;
  const old = undoLive.old;
  busy[id] = 'Saving'; list();
  try { await call('save', id, old); toast('Back to how it was'); } catch (x) { failed('It could not be undone', x); }
  delete busy[id]; await refresh(true); if (id === sel) loadDetail();
}
async function goBack(id, earlier) {
  if (busy[id]) return;
  busy[id] = 'Going back'; list(); head(true);
  try { await call('go_back', id, earlier); toast('Back to how it was'); } catch (x) { failed('It could not go back', x); }
  delete busy[id]; await refresh(true); if (id === sel) loadDetail();
}

// --- an engine's own settings --------------------------------------------------
async function openOwn() {
  sel = ''; det = base = now = null; own = []; dirty = {}; q = '';
  const e = eng;
  $('#page').innerHTML = '<p class="mute" style="padding-top:20px">Reading its files…</p>';
  try { const r = await call('engine_settings', e); if (e === eng && on() === 'Settings') { own = r.rows; page(); } }
  catch (x) { failed('The settings could not be read', x); }
}
function enginePage() {
  if (!own?.length) return;
  $('#page').innerHTML = `<button id="back">Back to the list</button><div class="head"><div><h1>${esc(E(eng).name)} settings</h1><p>${own.length} settings, ${own.filter(s => s.value !== null).length} set on this computer</p></div></div><input class="in" id="q" placeholder="Find a setting, like mirror or log" aria-label="Find a setting" value="${esc(q)}"><div class="box" id="secs"></div>`;
  $('#q').oninput = e => { q = e.target.value; ownSecs(); };
  ownSecs();
}
const ownNow = s => s.key in dirty ? dirty[s.key] : s.value;
function ownField(s) {
  const v = ownNow(s), id = 'o-' + s.key, d = s.default === '' ? 'Not set' : `${s.default}`;
  const opts = s.kind === 'switch3' ? ['true', 'false'] : s.kind === 'choice' ? s.choices : null;
  const name = o => s.kind === 'switch3' ? (o === 'true' ? 'On' : 'Off') : o;
  const x = opts ? `<select class="in" id="${esc(id)}" data-own="${esc(s.key)}"><option value="" ${v === null ? 'selected' : ''}>Standard${s.default !== '' ? ` (${esc(name(s.default))})` : ''}</option>${opts.map(o => `<option value="${esc(o)}" ${o === v ? 'selected' : ''}>${esc(name(o))}</option>`).join('')}</select>`
    : `<input class="in" id="${esc(id)}" data-own="${esc(s.key)}" value="${esc(v ?? '')}" placeholder="${esc(d)}" spellcheck="false">`;
  return `<div class="f ${s.key in dirty ? 'ch' : ''}"><div><label for="${esc(id)}">${esc(s.title)}</label><p>${esc(s.hint)}</p>${s.warn ? `<p class="${s.danger ? 'warn' : ''}">${esc(s.warn)}</p>` : ''}</div>${x}</div>`;
}
function ownSecs() {
  const n = q.trim().toLowerCase(), S = $('#secs');
  if (n) {
    const hits = own.filter(s => (s.key + ' ' + s.title + ' ' + s.hint).toLowerCase().includes(n));
    S.innerHTML = hits.length ? `<div class="in-sec" style="padding-top:8px">${hits.map(ownField).join('')}</div>` : '<p class="mute" style="padding:16px">No setting has that word. Try a simpler one.</p>';
  } else S.innerHTML = [...new Set(own.map(s => s.group))].map(g => {
    const all = own.filter(s => s.group === g), set = all.filter(s => ownNow(s) !== null), o = opened.has('@' + g);
    return `<div class="sec ${o ? 'op' : ''} ${all.some(s => s.key in dirty) ? 'ch' : ''}" data-g="@${esc(g)}"><button aria-expanded="${o}"><b>${esc(g)}</b><span class="${set.length ? '' : 'none'}">${esc(set.map(s => `${s.title}: ${ownNow(s)}`).join(', ') || 'Standard')}</span>${chev}</button>${o ? `<div class="in-sec">${all.map(ownField).join('')}</div>` : ''}</div>`;
  }).join('');
  saveOwn();
}
function saveOwn() {
  const S = $('#save'), k = Object.keys(dirty);
  S.hidden = !k.length;
  if (!k.length) return;
  const mine = own.filter(s => k.includes(s.key)), root = mine.some(s => s.root), re = eng === 'docker' && root && mine.some(s => s.restart);
  S.innerHTML = `<div><b>${k.length} ${k.length > 1 ? 'changes' : 'change'}.</b> ${re ? 'Docker has to restart before it takes effect.' : 'Takes effect the next time something starts.'}${root ? ' Your password is asked for.' : ''}<code>${esc([...new Set(mine.map(s => s.file))].join(', '))}</code></div><div class="acts"><button class="b" id="drop">Discard</button><button class="b ${re ? '' : 'main'}" id="do">Save</button>${re ? '<button class="b main" id="dore">Save and restart Docker</button>' : ''}</div>`;
  $('#drop').onclick = () => { dirty = {}; ownSecs(); };
  const go = async again => {
    S.hidden = true;
    try { await call('engine_save', eng, dirty, again); toast(again ? 'Saved, and Docker is running with it' : 'Saved'); dirty = {}; await openOwn(); if (again) refresh(true); }
    catch (x) { failed('It was not saved', x); saveOwn(); }
  };
  $('#do').onclick = () => go(false);
  if (re) $('#dore').onclick = () => sure('Restart Docker?', 'Every container stops for a moment, unless “live restore” is on. If Docker does not start with the new settings, the old ones are put back.', 'Restart', () => go(true));
}

// --- doing things ----------------------------------------------------------------
async function act(id, word, work, done) {
  if (busy[id]) return;
  busy[id] = word; list(); head(true);
  const t = Object.values(got).flatMap(d => d.things).find(x => x.id === id);
  try { const r = await work(); done?.(r, t); } catch (x) { failed(`${t?.name || 'It'}: ${word.toLowerCase()} did not work`, x); }
  delete busy[id];
  await refresh(true);
}
const flip = (id, to) => act(id, to ? 'Starting' : 'Stopping', () => call('switch', id, to), (r, t) => toast(`${t.name} ${to ? 'is running' : 'has stopped'}`, r.command, 'Undo', () => flip(id, !to)));
async function flipAll(ids, to) {
  ids.forEach(i => { busy[i] = to ? 'Starting' : 'Stopping'; }); list(); head(true);
  try {
    const r = await call('many', ids, to);
    r.failed.length ? box('Not all of them', `<pre class="said">${esc(r.failed.join('\n'))}</pre>`, [{ text: 'Close', main: true }])
      : toast(`${r.done.length} ${to ? 'started' : 'stopped'}`, '', 'Undo', () => flipAll(r.done, !to));
  } catch (x) { failed('It did not work', x); }
  ids.forEach(i => { delete busy[i]; });
  await refresh(true);
}
function press(a, el) {
  const t = cur(), id = sel;
  if (!t) return;
  if (a === 'open') call('_open', el.dataset.p);
  if (a === 'start') flip(id, true);
  if (a === 'restart') act(id, 'Restarting', () => call('restart', id), r => toast(`${t.name} was restarted`, r.command));
  if (a === 'fix') mend(id);
  if (a === 'logs') logs(id);
  if (a === 'term') call('terminal', id).catch(x => failed('The terminal did not open', x));
  if (a === 'back') sure('Go back?', `${t.name} becomes what it was on ${when(t.earlier[0])}. What it wrote since then outside its saved data is lost.`, 'Go back', () => goBack(id, t.earlier[0]));
  if (a === 'forget') sure('Delete what was kept?', 'You can no longer go back to it. Named data stays.', 'Delete', async () => { try { await call('forget', id, t.earlier); } catch (x) { failed('It was not deleted', x); } refresh(true); });
  if (a === 'more') {
    const m = $('#more');
    m.innerHTML = '<button data-m="copy">Duplicate<small>The same settings, with its own ports and data</small></button><button data-m="name">Rename</button><button data-m="json">Copy its settings</button><button data-m="gone" class="red">Remove</button>';
    m.hidden = !m.hidden; m.style.right = '0'; m.style.top = '44px';
  }
}
const mend = id => act(id, 'Starting', () => call('fix_memory', id), (r, t) => { toast(`${t.name} is running with ${r.memory}`); if (id === sel) loadDetail(); });
async function menuPress(m) {
  const t = cur(), id = sel;
  if (!t) return;
  $('#more').hidden = true;
  if (m === 'copy') try { const r = await call('duplicate', id); await refresh(true); await choose(r.id); toast(`Made ${r.name}. Change what you like, then start it.`); } catch (x) { failed('It was not duplicated', x); }
  if (m === 'json') { call('_copy', JSON.stringify(det.values, null, 2)); toast('Copied'); }
  if (m === 'name') {
    box(`Rename ${t.name}`, `<label>New name<input class="in" id="nn" value="${esc(t.name)}"></label>`, [{ text: 'Cancel' }, { text: 'Rename', main: true, does: async () => { const n = $('#nn')?.value.trim() || menuPress.n; try { const r = await call('rename', id, n); sel = r.id; await refresh(true); choose(r.id); } catch (x) { failed('It was not renamed', x); } } }]);
    const i = $('#nn'); i.select(); menuPress.n = i.value; i.oninput = () => { menuPress.n = i.value.trim(); };
  }
  if (m === 'gone') sure(`Remove ${t.name}?`, 'Its named data stays. Files it wrote anywhere else are lost, and this cannot be undone.', 'Remove', () => act(id, 'Removing', () => call('remove', id), (r) => { toast(`${t.name} was removed`, r.command); sel = ''; det = now = base = null; page(); }));
}
let logsTimer;
async function logs(id) {
  drawn = id; clearInterval(logsTimer);
  const d = $('#draw'), name = id.split('|')[2];
  d.hidden = false;
  d.innerHTML = `<header><b>Logs of ${esc(name)}</b><input class="in" id="lf" placeholder="Search" aria-label="Search the logs" value="${esc(lf)}"><span style="flex:1"></span><button class="b" id="lc">Copy</button><button class="b" id="cl">Close</button></header><div id="log" tabindex="0"></div>`;
  let lines = [];
  const draw = () => {
    const l = $('#log'), low = l.scrollHeight - l.scrollTop - l.clientHeight < 40 || !l.childElementCount;
    l.innerHTML = lines.filter(x => x.toLowerCase().includes(lf.toLowerCase())).map(x => {
      const m = x.match(/^(\d{4}-\d\d-\d\dT[\d:.]+\S*)\s(.*)$/), text = m ? m[2] : x, time = m ? new Date(m[1]) : null;
      return `<div class="${/\b(error|fatal|panic|exception|failed)\b/i.test(text) ? 'e' : ''}">${time && !isNaN(time) ? `<time>${time.toLocaleTimeString()}</time>` : ''}${esc(text.replace(/\x1b\[[\d;]*m/g, ''))}</div>`;
    }).join('') || '<p class="mute">It has not said anything.</p>';
    if (low) l.scrollTop = 1e9;
  };
  const load = async () => { try { const r = await call('logs', id); if (drawn === id && !same(r.lines, lines)) { lines = r.lines; draw(); } else if (drawn === id && !lines.length) draw(); } catch (x) { if (drawn === id) $('#log').textContent = x.message; clearInterval(logsTimer); } };
  $('#cl').onclick = shut; $('#lf').oninput = e => { lf = e.target.value; draw(); };
  $('#lc').onclick = () => { call('_copy', lines.join('\n')); toast('Copied'); };
  await load(); logsTimer = setInterval(load, 2000);
}
function shut() { drawn = ''; clearInterval(logsTimer); $('#draw').hidden = true; }

// --- clicks --------------------------------------------------------------------
function go(e, k) {
  if (unsaved()) return leave(() => go(e, k));
  const same_ = e === eng;
  eng = e; kind = k; own = null; dirty = {}; lastList = '';
  if (!same_) { sel = ''; det = now = base = null; $('#list').scrollTop = 0; $('#app').classList.remove('open'); }
  const what = on();
  if (what === 'Settings') { list(); $('#app').classList.add('open'); openOwn(); return; }
  if (/Images|Volumes|Networks/.test(what)) { list(); page(); loadStore(what.toLowerCase()); return; }
  const t = things().find(x => x.id === sel) || things().find(x => x.state === 'bad') || things()[0];
  if (t && t.id !== sel) choose(t.id, true); else { list(); page(); }
  refresh(true);
}
document.addEventListener('click', e => {
  const t = e.target.closest('button,input,a');
  if (!e.target.closest('.rel')) { $('#menu').hidden = true; if ($('#more')) $('#more').hidden = true; }
  if (!t) return;
  const d = t.dataset;
  if (d.e) go(d.e, 0);
  else if (d.k) go(eng, +d.k);
  else if (d.c) choose(d.c);
  else if (d.s) { e.preventDefault(); flip(d.s, !Object.values(got).flatMap(x => x.things).find(x => x.id === d.s).on); }
  else if (d.fix) mend(d.fix);
  else if (d.many) flipAll(d.many.split('\n'), d.to === '1');
  else if (d.classic) call('_classic', d.classic);
  else if (d.startengine) act('x', 'Starting', () => call('start_engine', d.startengine));
  else if (d.new) make();
  else if (d.a) press(d.a, t);
  else if (d.m) menuPress(d.m);
  else if (d.do) {
    const a = det.actions.find(x => x.verb === d.do), id = sel, run = () => act(id, a.label, () => call('do', id, a.verb), r => (r.output || '').trim().length > 90 ? box(a.label, `<pre class="said" style="max-height:420px">${esc(r.output)}</pre>`, [{ text: 'Close', main: true }]) : toast('Done', r.command));
    a.danger ? sure(`${a.label}?`, a.why, a.label, run) : run();
  } else if (d.run) form({ kind: 'image', value: stores[eng + 'images'].rows[d.run].name, place: stores[eng + 'images'].rows[d.run].place });
  else if (d.rm || d.clean) {
    const k = d.clean || on().toLowerCase(), all = stores[eng + k].rows, gone = d.clean ? all.filter(r => !r.used.length && r.known && !r.fixed) : [all[d.rm]];
    sure(gone.length > 1 ? `Remove ${gone.length} ${k}?` : `Remove ${short(gone[0].name)}?`, (k === 'volumes' ? 'The data in them is deleted for good: ' : k === 'images' ? 'They are downloaded again when something needs them: ' : '') + gone.map(g => short(g.name)).join(', '), 'Remove', async () => {
      try { const r = await call('store_remove', eng, k, gone); r.failed.length ? box('Not all of them', `<pre class="said">${esc(r.failed.join('\n'))}</pre>`, [{ text: 'Close', main: true }]) : toast(`${r.done.length} removed`); } catch (x) { failed('It was not removed', x); }
      loadStore(k);
    });
  } else if (d.add) {
    const k = d.add, places = got[eng]?.places || [''];
    box({ images: 'Download an image', volumes: 'Make a volume', networks: 'Make a network' }[k], `<label>Name<input class="in" id="an" placeholder="${{ images: 'nginx:1.27', volumes: 'my-data', networks: 'my-network' }[k]}"></label>`, [{ text: 'Cancel' }, { text: k === 'images' ? 'Download' : 'Make it', main: true, does: async () => { toast(k === 'images' ? 'Downloading. You can go on working.' : 'Making it'); try { const r = await call('store_add', eng, places[0], k, form.n.trim()); toast(`${short(r.name)} is here`); } catch (x) { failed('It did not work', x); } loadStore(k); } }]);
    form.n = ''; $('#an').oninput = x => { form.n = x.target.value; }; $('#an').focus();
  } else if (d.more) {
    const k = knob(d.more), holder = t.previousElementSibling;
    holder.insertAdjacentHTML('beforeend', k.kind === 'pairs' ? pair(k, ['', ''], 1) : item(k, '', 1));
    holder.lastElementChild.querySelector('input').focus();
  } else if (d.del) { const f = t.closest('[data-f]'); t.parentNode.remove(); take(f.querySelector('.add')); }
  else if (t.parentNode.classList?.contains('sec')) {
    const g = t.parentNode.dataset.g;
    opened.has(g) ? opened.delete(g) : opened.add(g);
    own ? ownSecs() : secs();
    document.querySelector(`[data-g="${CSS.escape(g)}"]>button`)?.focus();
  } else if (t.id === 'back') $('#app').classList.remove('open');
  else if (t.id === 'find') find();
  else if (t.id === 'new') make();
  else if (t.id === 'menubtn') menu();
  else if (d.go) { $('#menu').hidden = true; d.go === 'pages' ? call('_classic', '') : d.go === 'about' ? box('kontainy ' + info.version, '<p>Everything that runs in a box on this computer, in one window.</p>', [{ text: 'Project page', does: () => call('_open', 'project') }, { text: 'Close', main: true }]) : d.go === 'update' ? update() : call('_theme', d.go).then(theme); }
});
function menu() {
  const m = $('#menu'), t = info.theme;
  m.innerHTML = `${[['auto', 'Follow the system'], ['light', 'Light'], ['dark', 'Dark']].map(([k, n]) => `<button data-go="${k}">${n}${t === k ? ' ✓' : ''}</button>`).join('')}<hr><button data-go="pages">All pages<small>Checks, lessons and every other tool, in the earlier window</small></button><button data-go="update">Check for a new version</button><button data-go="about">About kontainy ${esc(info.version)}</button>`;
  m.hidden = !m.hidden; m.style.right = '0'; m.style.top = '46px';
}
async function update() {
  toast('Asking PyPI');
  try { const r = await call('_update'); r.available ? box(`Version ${r.latest} is out`, `<p>You have ${esc(r.current)}. Close kontainy and run this:</p><pre class="said">${esc(r.command)}</pre>`, [{ text: 'Copy', stay: true, does: () => call('_copy', r.command) }, { text: 'Close', main: true }]) : toast(r.error || 'This is the newest version'); } catch (x) { failed('It could not look', x); }
}
function theme(r) { info.theme = r.theme; document.documentElement.dataset.theme = r.shown; }
document.addEventListener('input', e => {
  const t = e.target, o = t.dataset.own;
  if (o) {
    const s = own.find(x => x.key === o), v = t.value.trim() === '' ? null : t.value.trim();
    if (v === s.value) delete dirty[o]; else dirty[o] = v;
    t.closest('.f').classList.toggle('ch', o in dirty); t.closest('.sec')?.classList.toggle('ch', own.some(x => x.group === s.group && x.key in dirty)); saveOwn();
  } else if (t.closest('[data-f]') && now) take(t);
});
document.addEventListener('focusin', e => { if (e.target.dataset?.hush) e.target.type = 'text'; });
document.addEventListener('focusout', e => { if (e.target.dataset?.hush) e.target.type = 'password'; });
document.addEventListener('keydown', e => {
  const c = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
  if (c && k === 'k') { e.preventDefault(); find(); }
  if (c && k === 'n') { e.preventDefault(); make(); }
  if (c && k === 's' && !$('#save').hidden) { e.preventDefault(); $('#do')?.click(); }
  if (e.key === 'F5') { e.preventDefault(); refresh(true); }
  if (e.key === 'Escape' && !D().open) shut();
});

// --- finding and making -----------------------------------------------------------
function chooser(ph, get) {
  const d = D();
  let at = 0, o = [];
  d.innerHTML = `<input class="big" id="dq" placeholder="${esc(ph)}" aria-label="${esc(ph)}" autocomplete="off" spellcheck="false"><div class="opts"></div>`;
  const holder = d.querySelector('.opts'), i = $('#dq');
  const draw = () => { o = get(i.value.trim()); at = Math.min(at, Math.max(0, o.length - 1)); holder.innerHTML = o.map((x, n) => `<button class="opt ${n === at ? 'on' : ''}" data-n="${n}"><span><b>${esc(x[0])}</b><small>${esc(x[1])}</small></span></button>`).join('') || '<p class="opt mute">Nothing matches.</p>'; };
  i.oninput = () => { at = 0; draw(); };
  i.onkeydown = e => {
    const s = { ArrowDown: 1, ArrowUp: -1 }[e.key];
    if (s && o.length) { e.preventDefault(); at = (at + s + o.length) % o.length; draw(); holder.querySelector('.on')?.scrollIntoView({ block: 'nearest' }); }
    if (e.key === 'Enter' && o[at]) { e.preventDefault(); o[at][2](); }
  };
  holder.onclick = e => { const b = e.target.closest('[data-n]'); if (b) o[b.dataset.n][2](); };
  draw(); if (!d.open) d.showModal(); i.focus();
}
function find() {
  const all = Object.values(got).flatMap(d => d.things), out = f => () => { D().close(); f(); };
  chooser('Find or do anything', t => {
    const o = [];
    for (const c of all) {
      const e = engOf(c.id);
      o.push([c.name, `${E(e).name}, ${c.say.toLowerCase()}`, out(() => jump(c.id))]);
      if (!t) continue;
      if (c.switch) o.push([(c.on ? 'Stop ' : 'Start ') + c.name, 'Do it now', out(() => flip(c.id, !c.on))]);
      if (boxed(e)) { o.push(['Logs of ' + c.name, 'Open', out(() => logs(c.id))]); for (const k of info.knobs[e]) o.push([`${k.title} of ${c.name}`, `${E(e).name}, change this setting`, out(() => jump(c.id, k))]); }
    }
    if (t) o.push(['Run something new', 'A database, a web server or any image', make]);
    const w = t.toLowerCase().split(/\s+/);
    return o.filter(x => w.every(k => (x[0] + ' ' + x[1]).toLowerCase().includes(k))).sort((a, b) => a[0].length - b[0].length).slice(0, 40);
  });
}
async function jump(id, k) {
  if (eng !== 'all' && eng !== engOf(id)) eng = engOf(id);
  await choose(id);
  if (k && det?.values) { opened.add(k.group); q = ''; $('#q').value = ''; secs(); const x = $('#s-' + k.key) || document.querySelector(`[data-f="${k.key}"]`); x?.scrollIntoView({ block: 'center' }); x?.focus(); }
}
let shop = null;
async function make() {
  chooser('What do you want to run?', () => [['Looking…', '', () => {}]]);
  try { shop = await call('shop'); } catch (x) { return failed('It could not look', x); }
  if (!shop.places.length) return box('No engine is running', '<p>Start Docker or Podman first. Its page on the left has the button.</p>', [{ text: 'Close', main: true }]);
  if (!D().open) return;
  chooser('What do you want to run? Type any image too', t => {
    const n = t.toLowerCase(), o = shop.ready.filter(x => `${x.name} ${x.about} ${x.image}`.toLowerCase().includes(n)).sort((a, b) => b.name.toLowerCase().startsWith(n) - a.name.toLowerCase().startsWith(n)).map(x => [x.name, x.about, () => form({ kind: 'ready', value: x.id })]);
    if (t && !/\s/.test(t) && !shop.ready.some(x => x.image === t)) o.push([t, 'Download this image and use it', () => form({ kind: 'image', value: t })]);
    return o;
  });
}
async function form(w) {
  const d = D();
  if (!shop) { try { shop = await call('shop'); } catch (x) { return failed('It could not look', x); } }
  const mine = shop.places.filter(p => p.engine === eng && (!w.place || p.place === w.place));
  let at = w.at || mine[0] || shop.places[0];
  if (!at) return;
  d.innerHTML = '<div class="form"><h2>One moment</h2><p class="mute">Finding a free name and port.</p></div>';
  if (!d.open) d.showModal();
  let r;
  try { r = await call('form', at.engine, at.place, w.kind, w.value); } catch (x) { d.close(); return failed('It could not be prepared', x); }
  const f = r.form, f0 = f.volumes.some(v => v.found), port = (p, i) => `<span class="two"><span>${r.local ? 'localhost:' : 'port'}</span><input class="in" data-host="${i}" inputmode="numeric" value="${esc(p.host)}" style="width:110px" aria-label="Port on this computer"><small>${p.inside ? `goes to ${esc(p.inside)}${p.proto === 'udp' ? ' (UDP)' : ''} inside` : ''}</small>${p.inside ? '' : `<input class="in" data-inside="${i}" inputmode="numeric" placeholder="inside" style="width:110px" aria-label="Port inside">`}</span>`;
  if (!f.known) f.ports.push({ host: '', inside: '', proto: 'tcp', why: '' });
  const why = [...new Set(f.ports.map(p => p.why).filter(Boolean))].join('; ');
  d.innerHTML = `<form class="form"><div><h2>${esc(f.title)}</h2><small>${esc(f.about)}</small></div>
${shop.places.length > 1 ? `<label>Where<select class="in" id="fg">${shop.places.map((p, i) => `<option value="${i}" ${p === at ? 'selected' : ''}>${esc(p.name)}</option>`).join('')}</select></label>` : ''}
<label>Name<input class="in" id="fn" value="${esc(f.name)}" spellcheck="false"></label>
${f.ports.length ? `<label>Reach it at${f.ports.map(port).join('')}<small>${esc(why ? why + ', so the next free one is used.' : f.known ? '' : 'This image is not here yet, so its port is not known. Its page on the registry says it. Leave this empty if it has none.')}</small></label>` : ''}
${Object.entries(f.secrets).map(([k, v]) => `<label>${esc(r.words[k] || k)}<span class="two"><input class="in mono" data-secret="${esc(k)}" value="${esc(v)}" spellcheck="false"><button type="button" class="b" data-cp="${esc(k)}">Copy</button></span><small>${f0 ? 'Its earlier data is used, and that keeps the password it was set up with.' : 'Made up for you. Copy it now, or write your own.'}</small></label>`).join('')}
${f.folders.map((x, i) => `<label>Folder to share with it<span class="two"><input class="in" data-folder="${i}" placeholder="None"><button type="button" class="b" data-pick="${i}">Choose</button></span><small>Appears inside as ${esc(x.inside)}. You can leave this empty.</small></label>`).join('')}
${f.template ? '' : '<label>Settings the image asks for<textarea class="in mono" id="fe" rows="3" placeholder="NAME=value, one on each line" spellcheck="false" style="padding:9px 11px"></textarea></label>'}
${f.volumes.length ? `<label class="ck"><input type="checkbox" class="sw" id="fk" checked><span>Keep its data when it is replaced<br><small>${f0 ? 'Uses the data already in ' : 'Saved in '}${esc(f.volumes.map(v => v.name).join(', '))}</small></span></label>` : ''}
<label class="ck"><input type="checkbox" class="sw" id="fr" ${f.reboot ? 'checked' : ''}>Start again when the computer restarts</label>
<p id="fw" class="warn" style="color:var(--bad)" role="alert" hidden></p>
<div class="acts" style="justify-content:space-between"><button type="button" class="b" id="bk">Back</button><button class="b main">Start it</button></div></form>`;
  const F = d.querySelector('form');
  $('#bk').onclick = make;
  if ($('#fg')) $('#fg').onchange = e => form({ ...w, place: '', at: shop.places[e.target.value] });
  F.querySelectorAll('[data-cp]').forEach(b => { b.onclick = () => { call('_copy', F.querySelector(`[data-secret="${CSS.escape(b.dataset.cp)}"]`).value); b.textContent = 'Copied'; }; });
  F.querySelectorAll('[data-pick]').forEach(b => { b.onclick = async () => { const p = await call('_folder'); if (p) F.querySelector(`[data-folder="${b.dataset.pick}"]`).value = p; }; });
  F.onsubmit = async e => {
    e.preventDefault();
    f.name = $('#fn').value.trim();
    F.querySelectorAll('[data-host]').forEach(i => { f.ports[i.dataset.host].host = i.value.trim(); });
    F.querySelectorAll('[data-inside]').forEach(i => { f.ports[i.dataset.inside].inside = i.value.trim(); });
    F.querySelectorAll('[data-secret]').forEach(i => { f.secrets[i.dataset.secret] = i.value; });
    F.querySelectorAll('[data-folder]').forEach(i => { f.folders[i.dataset.folder].path = i.value.trim(); });
    if ($('#fe')) f.env = $('#fe').value.split('\n').map(x => x.trim()).filter(Boolean);
    f.keep = $('#fk') ? $('#fk').checked : true; f.reboot = $('#fr').checked;
    const out = { ...f, ports: f.ports.filter(p => p.host || p.inside && !f.known) };
    const c = await call('form_check', at.engine, at.place, out);
    if (c.wrong) { $('#fw').textContent = c.wrong; $('#fw').hidden = false; return; }
    const keep = d.innerHTML && [...F.elements].map(x => x.value);
    d.innerHTML = `<div class="form"><h2>Starting ${esc(f.name)}</h2><p class="mute" id="pt">Starting</p><div class="prog"><i style="width:3%"></i></div></div>`;
    try {
      const x = await call('form_start', at.engine, at.place, out, s => { if ($('#pt')) { $('#pt').textContent = s.say; d.querySelector('.prog i').style.width = Math.max(3, s.share * 100) + '%'; } });
      await refresh(true);
      if (!x.up) { box(`${f.name} started and stopped again`, `<p>The last thing it said usually names what is missing or wrong.</p><pre class="said">${esc(x.said)}</pre>`, [{ text: 'Look at its settings', main: true, does: () => jump(x.id) }]); return; }
      const rows = [...x.reach.map(p => ['Connect to it at', `localhost:${p}`]), ...(f0 ? [] : Object.entries(f.secrets).map(([k, v]) => [r.words[k] || k, v]))];
      box(`${f.name} is running`, rows.map((y, i) => `<div><small>${esc(y[0])}</small><span class="two"><span class="mono" style="flex:1;overflow-wrap:anywhere">${esc(y[1])}</span><button class="b" data-cr="${i}">Copy</button></span></div>`).join(''), [...(x.local ? x.open.slice(0, 1).map(p => ({ text: `Open localhost:${p}`, stay: true, does: () => call('_open', p) })) : []), { text: 'Done', main: true, does: () => jump(x.id) }]);
      d.querySelectorAll('[data-cr]').forEach(b => { b.onclick = () => { call('_copy', rows[b.dataset.cr][1]); b.textContent = 'Copied'; }; });
    } catch (x) { box(`${f.name} did not start`, `<p>${esc(x.message)}</p>`, [{ text: 'Close' }, { text: 'Change it', main: true, stay: true, does: () => form(w) }]); }
  };
  $('#fn').select();
}
document.addEventListener('mousedown', e => { if (e.target === D()) D().close(); });

// --- start -----------------------------------------------------------------------
async function boot() {
  info = await call('start');
  theme(info);
  const here = info.engines.filter(e => e.here);
  eng = here.length ? here[0].id : info.engines[0].id;
  list(); page();
  call('_ready');
  await refresh(true);
  const rest = info.engines.filter(e => e.here && e.id !== eng);
  await Promise.all(rest.map(e => read(e.id)));
  // An engine that is running beats one that is only installed.
  if (!things().length) { const x = here.find(e => got[e.id]?.things.length); if (x) go(x.id, 0); }
  list();
  setInterval(() => { if (!document.hidden && !Object.keys(busy).length) refresh(); }, 4000);
  setInterval(() => { if (!document.hidden) info.engines.filter(e => e.here && e.id !== eng && eng !== 'all').forEach(e => read(e.id).then(list)); }, 20000);
}
if (typeof QWebChannel !== 'undefined') new QWebChannel(qt.webChannelTransport, c => { bridge = c.objects.bridge; bridge.answer.connect(answered); boot(); });
