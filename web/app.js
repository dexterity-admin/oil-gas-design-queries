// Thin client: search and page rendering happen on the office server. The answer is written
// either by the server's model, or (inside the desktop app) by the small model on this PC.
const $ = (id) => document.getElementById(id);
// How many earlier question/answer pairs travel with a follow-up. It is a rolling window, not a
// limit: people can keep asking for as long as they like, older turns simply stop being sent.
const CONTEXT_TURNS = 6;
const store = {
  get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); return true; } catch { return false; } },
};
function esc(s) { return String(s).replace(/[&<>"]/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c])); }
const pad = (n) => String(n).padStart(2, '0');
// Redraw only what changed: an unchanged part costs nothing and keeps its place, focus and handlers.
const put = (el, html) => { if (el._html === html) return false; el._html = html; el.innerHTML = html; return true; };
const X = '<svg viewBox="0 0 20 20"><path d="M5.5 5.5l9 9M14.5 5.5l-9 9"/></svg>';
// The thread is redrawn often while an answer is written. An entrance plays once: an element that
// started appearing t ms ago gets a negative delay, so a redraw continues its animation instead of
// restarting it, and after two seconds it is drawn still. Use it as the end of a class attribute:
// class="turn${enter(u.at)}" gives class="turn in" style="--t:-300ms".
function enter(t, cls = 'in', d = 0) {
  const ago = Date.now() - (t || 0);
  return ago < 1800 ? ` ${cls}" style="--t:${d - ago}ms` : '';
}

// ---------- theme + answer language ----------
const setTheme = (t) => { document.documentElement.dataset.theme = t; store.set('theme', t); if (window.dxReady && !messages.length) render(); };
setTheme(store.get('theme', matchMedia('(prefers-color-scheme: light)').matches ? 'light' : 'dark'));
$('themeBtn').onclick = () => setTheme(document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark');
let style = store.get('style', 'english');
const paintStyle = () => document.querySelectorAll('#style button').forEach((b) => { b.classList.toggle('on', b.dataset.v === style); b.setAttribute('role', 'radio'); b.setAttribute('aria-checked', b.dataset.v === style); });
$('style').onclick = (e) => { const b = e.target.closest('button'); if (b) { style = b.dataset.v; store.set('style', style); paintStyle(); } };
paintStyle();

// ---------- logbook of saved chats ----------
// In the desktop apps the chats are kept on disk by the app (local/chats), in this Windows user's own folder,
// written safely so a restart or a power cut cannot lose them. The browser's storage is only the fallback for
// a plain browser, where there is no app to keep them.
let chats = [], current = null, messages = [], disk = false;
let busy = false, ref = null, local = null, tick = null, lib = null, activeSrc = null, serverLLM = false, heroAt = Date.now();

// An answer that was still being written when the app or the PC stopped is kept, marked as interrupted.
function settle(list) {
  for (const c of list) for (const m of c.messages || []) {
    if (m.role === 'assistant' && m.stages) {
      ['stages', 'stage', 'secs', 'found', 'shown', 'wrote'].forEach((k) => delete m[k]);
      m.cut = true; m.error = 'This answer was interrupted (the app or the PC was closed). Ask again.' + (m.content ? ' The text above is incomplete.' : '');
    }
  }
  return list;
}
async function loadChats() {
  let saved = null;
  try { const r = await fetch('local/chats'); if (r.ok) { saved = await r.json(); disk = true; } } catch {}
  const old = store.get('chats', []);
  if (!disk) saved = { chats: old, current: store.get('current') };
  else if (old.length) { // chats this window kept in the browser before: move them to the disk once
    const have = new Set(saved.chats.map((c) => c.id));
    saved.chats.push(...old.filter((c) => !have.has(c.id))); saved.chats.sort((a, b) => b.updated - a.updated);
  }
  const early = chats.filter((c) => !(saved.chats || []).some((s) => s.id === c.id)); // asked before the history arrived
  chats = [...early, ...settle(saved.chats || [])];
  if (!early.length) {
    current = chats.find((c) => c.id === saved.current) || chats[0] || null; // the last chat is open again
    messages = current ? current.messages : [];
  }
  if (disk && old.length) { await writeDisk(); localStorage.removeItem('chats'); }
}
let writing = null, again = false;
function writeDisk() { // one save at a time, always the newest state
  if (writing) { again = true; return writing; }
  const body = JSON.stringify({ chats: chats.slice(0, 500), current: current?.id || null });
  writing = fetch('local/chats', { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body, keepalive: body.length < 60000 })
    .then((r) => { if (!r.ok) throw 0; $('chatErr').hidden = true; })
    .catch(() => { $('chatErr').hidden = false; setTimeout(writeDisk, 5000); })
    .finally(() => { writing = null; if (again) { again = false; writeDisk(); } });
  return writing;
}

function save() {
  if (messages.length && !current) {
    current = { id: 'c' + Date.now(), title: messages[0].content.slice(0, 60), updated: Date.now(), messages };
    chats.unshift(current);
  }
  if (current) { current.updated = Date.now(); chats.sort((a, b) => b.updated - a.updated); }
  persist();
}
function persist() {
  if (disk) writeDisk();
  else {
    let keep = 200; while (!store.set('chats', chats.slice(0, keep)) && keep > 5) keep = Math.floor(keep / 2); // full storage: let the oldest go
    store.set('current', current?.id || null);
  }
  renderChats();
}
function renderChats() {
  const day = 864e5, now = Date.now(); let last = '';
  put($('chatList'), chats.map((c) => {
    const age = now - c.updated, g = age < day ? 'Today' : age < 7 * day ? 'This week' : 'Earlier';
    const head = g !== last ? `<div class="grp">${last = g}</div>` : '';
    return `${head}<div class="chat${c === current ? ' active' : ''}" data-id="${c.id}"><button class="t" title="${esc(c.title)} (double-click to rename)">${esc(c.title)}</button>` +
      '<button class="e" title="Rename this chat" aria-label="Rename this chat"><svg viewBox="0 0 20 20"><path d="M12.5 4.5l3 3L7 16H4v-3z"/></svg></button>' +
      '<button class="x" title="Delete this chat" aria-label="Delete this chat">' + X + '</button></div>';
  }).join('') || '<div class="grp">No saved chats yet</div>');
}
// Rename in place: Enter or leaving the box saves, Esc puts the old name back.
function renameChat(row, c) {
  const box = document.createElement('input');
  box.className = 'rename'; box.value = c.title; box.maxLength = 80; box.setAttribute('aria-label', 'Chat name');
  $('chatList')._html = null; row.querySelector('.t').replaceWith(box); row.classList.add('editing');
  box.focus(); box.select();
  let done = false;
  const finish = (keep) => {
    if (done) return; done = true;
    const v = box.value.replace(/\s+/g, ' ').trim();
    if (keep && v && v !== c.title) { c.title = v; persist(); } else renderChats();
  };
  box.onkeydown = (e) => {
    if (e.key === 'Enter') { e.preventDefault(); finish(true); }
    else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finish(false); }
  };
  box.onblur = () => finish(true);
}
function openChat(c) {
  if (busy) return;
  current = c; messages = c ? c.messages : []; closeRef(); if (disk) writeDisk(); else store.set('current', c?.id || null);
  if (!messages.length) heroAt = Date.now();
  renderChats(); render(); if (innerWidth <= 860) $('side').classList.add('closed'); $('input').focus();
}
$('chatList').addEventListener('click', (e) => {
  const row = e.target.closest('.chat'); if (!row || row.classList.contains('editing')) return;
  const c = chats.find((x) => x.id === row.dataset.id), b = e.target.closest('button');
  if (b?.classList.contains('x')) {
    if (busy || !confirm(`Delete "${c.title}"?`)) return;
    chats = chats.filter((x) => x !== c); if (c === current) openChat(null); save();
  } else if (b?.classList.contains('e')) renameChat(row, c);
  else if (e.detail < 2) openChat(c); // the second click of a double-click renames instead
});
$('chatList').addEventListener('dblclick', (e) => {
  const row = e.target.closest('.chat'); if (!row || row.classList.contains('editing') || !e.target.closest('.t')) return;
  renameChat(row, chats.find((x) => x.id === row.dataset.id));
});
$('newBtn').onclick = $('topicBtn').onclick = () => openChat(null);
$('clearAll').onclick = () => { if (busy || !chats.length || !confirm('Delete every saved chat on this PC? This cannot be undone.')) return; chats = []; openChat(null); save(); };
$('menuBtn').onclick = () => $('side').classList.toggle('closed');
if (innerWidth <= 860) $('side').classList.add('closed');

// ---------- tiny safe markdown ----------
function inline(s, cite) {
  s = esc(s).replace(/`([^`]+)`/g, '<code>$1</code>').replace(/\*\*([^*]+)\*\*/g, '<b>$1</b>')
    .replace(/(^|[\s(])\*([^*\s][^*]*)\*/g, '$1<i>$2</i>');
  return cite ? s.replace(/\[(\d{1,2})\]/g, '<button class="cite" data-n="$1" title="Show source $1" aria-label="Source $1">$1</button>') : s;
}
function md(text, cite = true) {
  const lines = text.replace(/\r/g, '').split('\n');
  let html = '', i = 0;
  const cells = (l) => l.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
  while (i < lines.length) {
    const l = lines[i];
    if (/^\s*\|.*\|\s*$/.test(l) && /^\s*\|[\s:|-]+\|\s*$/.test(lines[i + 1] || '')) {
      html += '<div class="tblWrap"><table><tr>' + cells(l).map((c) => `<th>${inline(c, cite)}</th>`).join('') + '</tr>';
      i += 2;
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) {
        html += '<tr>' + cells(lines[i]).map((c) => `<td>${inline(c, cite)}</td>`).join('') + '</tr>'; i++;
      }
      html += '</table></div>';
    } else if (/^#{1,6}\s/.test(l)) { html += `<h4>${inline(l.replace(/^#+\s/, ''), cite)}</h4>`; i++; }
    else if (/^\s*([-*•]|\d+[.)])\s+/.test(l)) {
      const ordered = /^\s*\d+[.)]\s/.test(l); html += ordered ? '<ol>' : '<ul>';
      while (i < lines.length && /^\s*([-*•]|\d+[.)])\s+/.test(lines[i])) {
        html += `<li>${inline(lines[i].replace(/^\s*([-*•]|\d+[.)])\s+/, ''), cite)}</li>`; i++;
      }
      html += ordered ? '</ol>' : '</ul>';
    } else if (!l.trim()) { i++; }
    else {
      const para = [];
      while (i < lines.length && lines[i].trim() && !/^\s*(\||#{1,6}\s|[-*•]\s|\d+[.)]\s)/.test(lines[i])) para.push(lines[i++]);
      if (!para.length) para.push(lines[i++]);
      html += `<p>${inline(para.join('\n'), cite).replace(/\n/g, '<br>')}</p>`;
    }
  }
  return html;
}
const MARK_RE = /\n[ \t*#]*(?:<{2,}\s*FOLLOW-?UPS\s*>{2,}|next questions:?)[ \t*]*(?:\n|$)/i;
function split(content) {
  // Small local models sometimes leak reasoning tags; never show them.
  content = '\n' + content.replace(/<think>[\s\S]*?<\/think>/g, '').replace(/<\/?think>/g, '');
  const m = MARK_RE.exec(content);
  let text = m ? content.slice(0, m.index) : content;
  const lastLine = text.slice(text.lastIndexOf('\n') + 1).replace(/[*#\s]/g, '').toLowerCase();
  if (!m && lastLine && 'nextquestions:'.startsWith(lastLine)) text = text.slice(0, text.lastIndexOf('\n')); // half-streamed marker
  const tail = m ? content.slice(m.index + m[0].length) : '';
  const follow = tail.split('\n').map((s) => s.replace(/^\s*(?:[-*•]|\d{1,2}[.)]|\[\d\])\s+/, '').trim()).filter((s) => s.length > 3).slice(0, 3);
  return { text: text.trim(), follow };
}

// ---------- the thread ----------
// Progress: a glass line with a valve after each step. The liquid runs up to the step being worked on, and through the long
// "Read" stretch it follows the usual answer time of this PC. It moves once a second, in a few small steps: an endless
// animation here once took a third of a processor core away from the model.
const MARKS = [0, .17, .36, .80, 1];
function pipeHtml(stages, stage, clock, fill = 0) {
  const at = (MARKS[stage] + (MARKS[stage + 1] - MARKS[stage]) * (fill || .5)).toFixed(3);
  return `<div class="pipe" style="--p:${at}"><div class="glass"><i></i></div><div class="steps">` +
    stages.map((s, i) => `<span class="${i < stage ? 'done' : i === stage ? 'now' : ''}" style="--x:${(MARKS[i] + MARKS[i + 1]) / 2}">${s}</span>`).join('') + `</div><div class="clock">${clock}</div></div>`;
}
const usual = () => { const t = store.get('took', []).slice().sort((a, b) => a - b); return t[t.length >> 1] || 10; };
const clockText = (secs) => `<svg class="dial" viewBox="0 0 48 48"><circle cx="24" cy="24" r="22"/><path class="arc" d="M10.6 37.4A19 19 0 1 1 37.4 37.4"/><path class="ticks" d="M10.6 37.4l3-3M5 24h4M10.6 10.6l3 3M24 5v4M37.4 10.6l-3 3M43 24h-4M37.4 37.4l-3-3"/><g style="transform:rotate(${Math.round(Math.min(1.15, secs / usual()) * 235 - 135)}deg)"><path class="hand" d="M24 27l-1.6-2L24 8l1.6 17z"/></g><circle class="hub" cx="24" cy="24" r="2.6"/></svg><b>${secs} s</b><small>usually ${usual()} s</small>`;
const filled = (secs) => Math.min(.97, secs / (usual() + 1)).toFixed(2);
// "NPS: 4; DN: 100; OD (mm): 114.3" drawn as what it is: a row of a table under its headings.
const fields = (row) => row.split(/; (?=[^;:]+: )/).map((c) => { const k = c.indexOf(': '); return k < 0 ? ['', c] : [c.slice(0, k), c.slice(k + 2)]; });
function rowHtml(e, i, skip) { // skip: the column already shown as the answer
  return `<button class="ev" data-i="${i}" data-n="${e.n}" title="Open the page this row is on"><span class="n">${e.n}</span>${fields(e.row).filter(([h]) => !skip || h !== skip).map(([h, v]) => `<span class="f"><small>${esc(h)}</small>${esc(v)}</span>`).join('')}<span class="go">See the page</span></button>`;
}
// Sources take one line: the page the answer rests on, the rest behind "+3 more".
const openRefs = new WeakSet();
function refsHtml(bot, i, text, doubt) {
  const used = new Set([...(bot.evidence || []).map((e) => +e.n), ...[...text.matchAll(/\[(\d+(?:\s*,\s*\d+)*)\]/g)].flatMap((m) => m[1].split(',').map(Number))]);
  let lead = doubt ? [] : bot.sources.filter((s) => used.has(+s.n)).slice(0, 1);
  if (!lead.length) lead = bot.sources.slice(0, 1);
  const rest = bot.sources.filter((s) => !lead.includes(s)), all = openRefs.has(bot);
  const slip = (s) => `<button class="slip${s === activeSrc ? ' on' : ''}" data-i="${i}" data-n="${s.n}" title="${esc(s.doc)}, ${esc(s.loc)}"><span class="n">${s.n}</span><b>${esc(s.doc.replace(/\.[a-z]+$/i, ''))}</b><span>${esc(all ? s.loc : s.loc.replace(/^Page /, 'p. ').replace(/ \(table\)$|, rows .*$/, ''))}</span></button>`;
  return `<div class="refs${all ? ' all' : ''}" role="group" aria-label="${doubt ? 'Closest pages' : 'Sources'}">${doubt ? '<small>Closest</small>' : ''}${(all ? bot.sources : lead).map(slip).join('')}${rest.length ? `<button class="more" data-refs="${i}" aria-expanded="${all}">${all ? 'Show less' : `+${rest.length} more`}</button>` : ''}</div>`;
}
// An answer read straight from one table cell: the value itself leads the panel.
function answerHtml(bot, text) {
  const m = bot.direct && /^(.+?): \*\*(.+?)\*\* \[(\d+)\]/.exec(text);
  return m ? `<div class="val"><span>${esc(m[1])}</span><strong${m[2].length > 9 ? ' class="long"' : ''}>${esc(m[2])}</strong></div>` : md(text);
}
// The picture on the first page: the same render dry and with liquid; the liquid is let in along the line once.
const RUN = 'M59 699L346 557L378 551L413 553L436 561L595 640L609 643L622 640L632 632L638 618L640 602L642 458L649 432L667 403L686 387L921 270L954 264L988 266L1011 274L1236 387L1255 403L1270 426L1279 452L1281 471L1282 585L1290 611L1304 635L1322 653L1332 660L1412 700';
function hero() {
  const docs = lib?.docs || [], name = (d) => esc(d.name.replace(/\.[a-z]+$/i, '')), t = document.documentElement.dataset.theme;
  const sheets = docs.slice(0, 4).map((d) => `<button class="sheetlet" data-q="What does ${name(d)} cover?" title="Ask what ${name(d)} covers"><span class="pg ${d.kind}">${d.kind === 'pdf' ? `<img alt="" loading="lazy" src="api/docs/${d.id}/page/1.png?small=1">` : ''}</span><b>${name(d)}</b><small>${esc(d.kind.toUpperCase())}, ${d.pages} page${d.pages === 1 ? '' : 's'}</small></button>`).join('');
  const now = enter(heroAt), run = now && !matchMedia('(prefers-reduced-motion:reduce)').matches;
  return `<div class="hero${now}"><div class="scene" aria-hidden="true">${run ? `<img src="img/home-${t}-off.webp" alt=""><svg viewBox="0 0 1720 1180"><defs><mask id="run" maskUnits="userSpaceOnUse" x="0" y="0" width="1720" height="1180"><path pathLength="1" d="${RUN}"/><rect x="1330" y="330" width="390" height="520"/></mask></defs><image href="img/home-${t}-on.webp" width="1720" height="1180" mask="url(#run)"/></svg>` : `<img src="img/home-${t}-on.webp" alt="">`}</div>
    <div class="pitch"><h1>Ask the standards.<br><em>Check the source.</em></h1>
    <p>Every answer comes from your own documents, and the page it came from opens beside it.</p></div>
    ${sheets ? `<div class="shelf"><h2>${lib.documents} document${lib.documents === 1 ? '' : 's'} on the shelf</h2><div class="row4">${sheets}</div></div>` : ''}</div>`;
}
function render(move = true) {
  const t = $('thread');
  $('input').placeholder = messages.length ? 'Ask a follow-up…' : 'Ask about your standards…';
  $('topicBtn').hidden = !messages.length;
  if (!messages.length) { put(t, hero()); return; }
  if (t.querySelector('.hero')) { t.innerHTML = ''; } t._html = null;
  let k = 0;
  for (let idx = 0; idx < messages.length; idx += 2, k++) { // only a turn whose content changed is drawn again
    let el = t.children[k]; if (!el) { el = document.createElement('div'); t.append(el); }
    const cls = 'turn' + (Date.now() - (messages[idx].at || 0) < 900 ? ' in' : ''); if (el.className !== cls) el.className = cls;
    put(el, turnHtml(idx, k + 1));
  }
  while (t.children.length > k) t.lastElementChild.remove();
  if (!move) return;
  // Show the newest question with its answer. A long answer is shown from its beginning, not from its end.
  const last = t.lastElementChild, top = last.getBoundingClientRect().top - t.getBoundingClientRect().top + t.scrollTop - 14;
  t.scrollTop = Math.min(top, t.scrollHeight);
}
function turnHtml(idx, qn) {
  const u = messages[idx], bot = messages[idx + 1] || {}, last = idx + 2 >= messages.length, i = idx + 1;
  const { text, follow } = split(bot.content || ''), live = bot.stages && last && busy, doubt = bot.none || bot.held;
  const shown = bot.direct ? text.replace(/\n+Table row:[\s\S]*$/, '') : text;
  let a = '';
  if (live) a += pipeHtml(bot.stages, bot.stage, clockText(bot.secs || 0), bot.stage === 2 ? +filled(bot.secs || 0) : 0) + `<div class="doing" id="doing">${esc(bot.trace?.at(-1)?.t || '')}</div>`;
  else if (text) {
    const open = bot.held && (bot.evidence?.[0]?.n || bot.sources?.[0]?.n);
    a += `<div class="card${bot.held ? ' hold' : bot.none ? ' none' : bot.choice ? ' plain' : ' plate'}${enter(bot.at)}" data-i="${i}">${bot.held ? '<h3><b>Hold</b>Not certain, so no value is given</h3>' : bot.none ? '<h3>Not in the library</h3>' : ''}${answerHtml(bot, bot.held ? shown.replace(/^I am not certain[^.]*\. |Please read the page:[^.]*\.$/g, '') : shown)}${open ? `<button class="cta" data-i="${i}" data-n="${open}">Open the page</button>` : ''}${bot.direct && bot.evidence?.length ? rowHtml(bot.evidence[0], i, shown.split(': **')[0]) : ''}</div>`;
  }
  if (text && !live && bot.unverified && !bot.cut) {
    const many = (l) => l.length > 1, these = (l) => (many(l) ? 'these values' : 'this value');
    if (bot.unverified.length) a += `<div class="chk"><b>Check the source.</b> ${bot.unverified.map(esc).join(', ')} ${many(bot.unverified) ? 'are' : 'is'} not found in the cited documents. Do not use ${these(bot.unverified)} without checking.</div>`;
    else if (bot.otherRow?.length) a += `<div class="chk"><b>Check the row.</b> ${bot.otherRow.map(esc).join(', ')} ${many(bot.otherRow) ? 'come' : 'comes'} from a row of the table that does not match your question. Do not use ${these(bot.otherRow)} without checking the page.</div>`;
    else if (!doubt) {
      const n = (shown.replace(/\[\d+\]/g, '').match(/\d+(?:\.\d+)?/g) || []).length;
      if (n) a += `<div class="okline${enter(bot.at, 'in', 120)}" title="Every number in this answer appears in the cited sources. It does not prove the right row was used: check the highlighted page."><svg viewBox="0 0 20 20"><path pathLength="1" d="M4 10.5l4 4 8-9"/></svg>${n > 1 ? `${n} numbers` : 'Number'} checked. Confirm on the page.</div>`;
    }
  }
  if (bot.error) a += `<div class="err">${esc(bot.error)}</div>`;
  if (bot.evidence?.length && !bot.none && (live || !bot.direct)) a += bot.evidence.map((e) => rowHtml(e, i)).join('');
  if (bot.sources?.length) a += refsHtml(bot, i, text, doubt);
  if (text && !live && bot.english) a += `<details class="meta"><summary>English original</summary><div class="card">${md(bot.english)}</div></details>`;
  if (text && !live && bot.took) a += `<details class="meta"><summary>${bot.none ? 'No answer' : 'Answered'} in ${bot.took} s${bot.by ? ', ' + esc(bot.by === 'this PC' ? 'on this PC' : bot.by) : ''}${bot.trace?.length ? '. How it was worked out' : ''}</summary><ol class="trace">${(bot.trace || []).map((l) => `<li>${esc(l.t)}</li>`).join('')}</ol></details>`;
  if (text && last && !busy && bot.by === 'this PC' && serverLLM) a += '<button class="ghost again" data-again="1">Get a deeper answer from the office model</button>';
  if (follow.length && last && !busy) a += `<div class="next"><h3>${bot.choice ? 'Choose one' : 'Ask next'}</h3>` + follow.map((f) => `<button>${esc(f)}</button>`).join('') + '</div>';
  const q = bot.query, reread = idx && q && q.toLowerCase().replace(/\W/g, '') !== u.content.toLowerCase().replace(/\W/g, '');
  return `<div class="node">${qn}</div><div><div class="q">${esc(u.content)}</div>${reread ? `<div class="fuTag">Read as: “${esc(q)}”</div>` : ''}</div><div class="a">${a}</div>`;
}

// ---------- what is happening now ----------
// Every step is kept for "How it was worked out"; while working, only the newest one is shown.
function trace(bot, t, k = '', same = false) {
  bot.trace = bot.trace || [];
  const prev = bot.trace[bot.trace.length - 1];
  if (same && prev && prev.k === k) prev.t = t; else bot.trace.push({ t, k });
  const el = $('doing'); if (el) el.textContent = t;
}
// The line has filled: one picture is enough from here, so the dry one and the mask give their memory back.
$('thread').addEventListener('animationend', async (e) => {
  if (e.animationName !== 'dx-show') return;
  const scene = e.target.closest('.scene'), full = new Image();
  full.alt = ''; full.src = scene.querySelector('image').getAttribute('href');
  try { await full.decode(); scene.replaceChildren(full); } catch { /* keep the two pictures */ }
});
$('thread').addEventListener('click', (e) => {
  const b = e.target.closest('button'); if (!b) return;
  if (b.dataset.refs) {
    const bot = messages[b.dataset.refs]; openRefs.has(bot) ? openRefs.delete(bot) : openRefs.add(bot);
    render(false); document.querySelector(`[data-refs="${b.dataset.refs}"]`)?.focus({ preventScroll: true });
  } else if (b.dataset.n) {
    const idx = b.dataset.i ?? b.closest('.card')?.dataset.i;
    const s = messages[idx]?.sources?.find((x) => x.n == b.dataset.n);
    if (s) openSource(s);
  } else if (b.dataset.again) { const q = messages[messages.length - 2].content; messages.splice(-2); ask(q, true); }
  else if (b.closest('.next') || b.closest('.starts')) ask(b.dataset.q || b.textContent);
});

// ---------- asking ----------
const post = async (url, body) => {
  const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
  if (!r.ok) { const e = (await r.json().catch(() => ({}))).error; throw new Error(e?.message || e || 'Server error ' + r.status); }
  return r;
};
async function readLines(res, onLine) {
  const reader = res.body.getReader(), dec = new TextDecoder(); let buf = '';
  for (;;) {
    const { done, value } = await reader.read(); if (done) break;
    buf += dec.decode(value, { stream: true });
    let nl; while ((nl = buf.indexOf('\n')) > -1) { const line = buf.slice(0, nl).trim(); buf = buf.slice(nl + 1); if (line) onLine(line); }
  }
}
const stage = (bot, name) => { const i = bot.stages.indexOf(name); if (i > bot.stage) { bot.stage = i; render(); } };
function showSources(bot, sources, query) {
  bot.sources = sources; bot.query = query; bot.found = Date.now();
  trace(bot, sources.length ? `Found ${sources.length} matching passage${sources.length > 1 ? 's' : ''} in ${new Set(sources.map((s) => s.doc)).size} document(s)` : 'Nothing in the library matches', 'hit');
  const n = bot.evidence?.[0]?.n, s = sources.find((x) => x.n === n) || sources[0]; // the page with the matching row, not just the first
  if (s && innerWidth > 1100) openSource(s, true); else render();
}
// An older Library sends every source in full. Too much for this PC's model: the end of the sources goes, never the question.
const tokens = (t) => (t.match(/[^\sA-Za-z]/g) || []).length + 1.4 * (t.match(/[A-Za-z]+/g) || []).length;
function shorten(req, room = 2250) {
  let msgs = req.messages; const size = () => tokens(req.system) + msgs.reduce((n, m) => n + tokens(m.content), 0);
  while (msgs.length > 1 && size() > room) msgs = msgs.slice(1);
  const last = msgs.at(-1), at = last.content.lastIndexOf('\n\nQUESTION: ');
  if (at < 0) return msgs;
  const ask = last.content.slice(at); let src = last.content.slice(0, at).split('\n');
  while (src.length > 3 && size() > room) { src = src.slice(0, -Math.ceil(src.length / 20)); msgs = [...msgs.slice(0, -1), { role: 'user', content: src.join('\n') + ask }]; }
  if (size() > room + 200) throw new Error('This question is too long for the model on this PC. Please ask it in fewer words.');
  return msgs;
}
// The model on this PC, reached through the desktop launcher.
async function localLLM(req, onText, onNote) {
  let finished = '';
  const res = await post('llm/v1/chat/completions', { stream: true, temperature: 0, max_tokens: req.max_tokens,
    messages: [{ role: 'system', content: req.system + (local?.system_suffix || '') }, ...shorten(req)] });
  await readLines(res, (line) => {
    if (!line.startsWith('data:')) return;
    if (line.includes('[DONE]')) { finished = finished || 'stop'; return; }
    const j = JSON.parse(line.slice(5)); if (j.error) throw new Error('The answer was cut off. Ask again.');
    const ch = j.choices?.[0] || {}, d = ch.delta || {};
    if (ch.finish_reason) finished = ch.finish_reason;
    if (d.reasoning_content && onNote) onNote(d.reasoning_content);
    if (d.content) onText(d.content);
  });
  if (!finished) throw new Error('The model stopped before finishing. Ask again.');
  return finished;
}
const noteTaker = (bot) => { let n = ''; return (t) => { n += t; trace(bot, 'Model notes: ' + n.replace(/\s+/g, ' ').slice(-220), 'note', true); }; };
const wrote = (bot) => { if (!bot.wrote) { bot.wrote = true; trace(bot, 'Writing the answer', 'write'); } };
async function askLocal(bot, history) {
  bot.by = 'this PC'; let query = null;
  const rw = await (await post('api/prepare', { messages: history, style, stage: 'rewrite' })).json();
  if (rw.needed) {
    query = ''; await localLLM(rw, (t) => { query += t; trace(bot, 'Reading it as: “' + query.replace(/<\/?think>/g, '').trim() + '”', 'rw', true); });
    query = query.replace(/<\/?think>/g, '').trim();
  } else if (rw.choices?.length) { // it could mean two things: ask, never guess
    trace(bot, 'This could mean more than one thing', 'hit'); bot.choice = true;
    bot.content = 'Which one do you mean?\n\nNext questions:\n' + rw.choices.map((c) => '- ' + c).join('\n'); stage(bot, 'Write'); return;
  } else if (rw.query) { query = rw.query; if (history.length > 1) trace(bot, 'Reading it as: “' + query + '”', 'rw'); }
  stage(bot, 'Search'); trace(bot, `Searching ${lib ? lib.documents + ' documents, ' + lib.chunks + ' passages' : 'the library'}`, 'search');
  const prep = await (await post('api/prepare', { messages: history, style, query, direct: true })).json();
  bot.evidence = prep.evidence || [];
  showSources(bot, prep.sources, prep.query);
  if (prep.direct) { bot.direct = true; // one table cell answers it and every word of the question is accounted for: no model needed
    trace(bot, 'Read straight from the table', 'hit'); bot.by = 'read from the table itself, no AI model'; bot.content = prep.message; bot.unverified = []; bot.otherRow = []; stage(bot, 'Write'); return;
  }
  if (!prep.sources.length || prep.skip_model) { trace(bot, 'The library does not cover this question', 'hit'); bot.none = true; bot.content = prep.message; stage(bot, 'Write'); closeRef(); return; }
  stage(bot, 'Read'); trace(bot, `Reading ${prep.sources.length} passage${prep.sources.length > 1 ? 's' : ''}: ${[...new Set(prep.sources.map((s) => s.doc.replace(/\.[a-z]+$/i, '')))].join(', ')}`, 'read');
  let draft = ''; // held until every value is checked: a wrong number must never be on screen, not even while writing
  const end = await localLLM(prep, (t) => { wrote(bot); draft += t; stage(bot, 'Write'); }, noteTaker(bot));
  draft = tidy(draft); trace(bot, 'Checking every value against the page', 'hit');
  const chk = await (await post('api/verify', { answer: draft, grounding: prep.grounding, query: prep.query || '' })).json();
  if (!release(bot, draft, chk)) return;
  if (end === 'length') bot.error = 'This answer reached its length limit and may be incomplete.';
  if (prep.tanglish_step) { // the PC's small model cannot write Tanglish reliably: the office model rewords, code checks it
    const english = split(bot.content).text;
    trace(bot, 'Asking the office model to reword in Tanglish', 'rw');
    const r = await (await post('api/tanglish', { answer: english })).json();
    if (r.ok) { bot.english = english; bot.content = r.text; } else trace(bot, r.reason, 'hit');
  }
  if (end !== 'stop') { delete bot.unverified; delete bot.otherRow; } // an unfinished answer gets no check mark
}
// Shows a checked answer, or sends the engineer to the page instead. Returns true when the answer may be shown.
function release(bot, draft, chk) {
  const doubt = chk.withheld || chk.unverified?.length || chk.other_row?.length;
  if (doubt) {
    bot.held = true; bot.content = chk.message || 'I am not certain about this one, so I am not giving a value. Please read the page: the closest pages are listed with this answer.';
    trace(bot, 'Draft held back: ' + (chk.reason || 'a value did not match the page'), 'hit');
    return false;
  }
  if (chk.refused) { bot.none = true; bot.content = chk.message; return false; }
  bot.content = draft; bot.unverified = chk.unverified; bot.otherRow = chk.other_row || [];
  const n = +/\[(\d+)\]/.exec(draft)?.[1], s = bot.sources.find((x) => x.n === n); // the page the answer cites is the page shown
  if (s && s !== activeSrc && !bot.evidence?.length && innerWidth > 1100) openSource(s, true);
  return true;
}
// The model is loaded, and reads the fixed part of its instructions, while the question is still being typed.
let warmed = 0;
async function warm() {
  if (busy || !local || !['ready', 'running'].includes(local.state) || Date.now() - warmed < 240000) return;
  warmed = Date.now();
  try {
    const w = await (await post('api/prepare', { messages: [{ role: 'user', content: '-' }], style, stage: 'warm' })).json();
    if (w.system) await post('llm/v1/chat/completions', { temperature: 0, max_tokens: 1, messages: [{ role: 'system', content: w.system + (local?.system_suffix || '') }, { role: 'user', content: 'SOURCES:' }] });
  } catch { warmed = 0; } // only a head start: the question itself reports any real problem
}
// Small models sometimes tack the refusal sentence onto a real answer; a real answer wins.
function tidy(a) {
  const s = a.replace(/\n+\s*Sources?\s*:\s*(?=\[)/g, ' ').replace(/\s*The documents do not cover this( question)?( directly)?\.?\s*$/i, '').trim();
  return s.length > 25 ? s : a.trim();
}
async function askServer(bot, history) {
  let ended = false, draft = '', checked = false;
  const res = await post('api/chat', { style, messages: history });
  await readLines(res, (line) => {
    const ev = JSON.parse(line);
    if (ev.type === 'status' && /search/i.test(ev.message)) { stage(bot, 'Search'); trace(bot, `Searching ${lib ? lib.documents + ' documents, ' + lib.chunks + ' passages' : 'the library'}`, 'search'); }
    else if (ev.type === 'sources') {
      if (ev.query && ev.query.toLowerCase() !== history[history.length - 1].content.toLowerCase()) trace(bot, 'Reading it as: “' + ev.query + '”', 'rw');
      showSources(bot, ev.sources, ev.query); stage(bot, 'Read');
    } else if (ev.type === 'thinking') noteTaker(bot)(ev.text);
    else if (ev.type === 'check') { checked = true; const text = bot.content; bot.content = ''; if (release(bot, bot.english || tidy(draft), ev) && bot.english) bot.content = text; }
    else if (ev.type === 'status' && /tanglish/i.test(ev.message)) trace(bot, 'Rewording in Tanglish, then checking every number', 'rw');
    else if (ev.type === 'replace') { bot.english = ev.english; bot.content = ev.text; }
    else if (ev.type === 'delta') { wrote(bot); draft += ev.text; stage(bot, 'Write'); }
    else if (ev.type === 'done') { ended = true; if (!checked && draft) { bot.content = draft; bot.none = /^(The documents do not cover this|I could not find anything)/.test(draft); } }
    else if (ev.type === 'error') { bot.error = ev.message; render(); }
  });
  if (!ended && !bot.error) throw new Error('The answer was cut off. Ask again.');
}
async function ask(q, forceServer = false) {
  q = q.trim(); if (!q || busy) return;
  busy = true; $('send').disabled = true; closeRef();
  if (!current) messages = [];
  messages.push({ role: 'user', content: q, at: Date.now() });
  const history = messages.slice(-(CONTEXT_TURNS * 2 + 1)).map((m) => ({ role: m.role, content: m.content }));
  const bot = { role: 'assistant', content: '', sources: [], stages: ['Understand', 'Search', 'Read', 'Write'], stage: 0, secs: 0 };
  bot.trace = [{ t: messages.length > 1 ? 'Follow-up received · reading it together with the questions before it' : 'Question received', k: 'in' }];
  messages.push(bot); save(); render();
  const started = Date.now();
  tick = setInterval(() => {
    bot.secs = Math.round((Date.now() - started) / 1000); const c = document.querySelector('.turn:last-child .clock'); if (!c || document.hidden) return;
    const f = +filled(bot.secs), k = bot.stage; c.querySelector('b').textContent = bot.secs + ' s'; c.querySelector('g').style.transform = `rotate(${Math.round(Math.min(1.15, bot.secs / usual()) * 235 - 135)}deg)`;
    c.parentElement.style.setProperty('--p', MARKS[k] + (MARKS[k + 1] - MARKS[k]) * (k === 2 ? f : .5));
  }, 1000);
  try {
    const useLocal = !forceServer && local && ['ready', 'running', 'starting'].includes(local.state);
    if (!useLocal && serverLLM) bot.by = 'office model';
    if (useLocal) setTimeout(refreshLocal, 1500);
    await (useLocal ? askLocal : askServer)(bot, history);
    if (useLocal) refreshLocal();
  } catch (err) {
    const offline = /fetch|network|reach/i.test(err.message);
    bot.error = offline ? 'Cannot reach the Library PC. Check the network, then ask again: your question is back in the box.' : err.message;
    if (offline) { $('input').value = q; grow(); refresh(); }
    if (bot.content) bot.error += ' The text above is incomplete.'; bot.cut = true;
  }
  $('sr').textContent = bot.error || (bot.none ? 'The library does not cover this.' : `Answer ready, ${bot.sources.length} sources.`);
  clearInterval(tick); delete bot.wrote; bot.took = Math.max(1, Math.round((Date.now() - started) / 1000));
  delete bot.stages; delete bot.stage; delete bot.secs; delete bot.found; bot.at = Date.now(); busy = false;
  if (bot.by === 'this PC' && !bot.error && !bot.none) store.set('took', [...store.get('took', []), bot.took].slice(-7)); $('send').disabled = false;
  save(); render();
}
$('composer').addEventListener('submit', (e) => { e.preventDefault(); const v = $('input').value; $('input').value = ''; grow(); ask(v); });
$('input').addEventListener('keydown', (e) => { if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); $('composer').requestSubmit(); } });
function grow() { const i = $('input'); i.style.height = 'auto'; i.style.height = Math.min(i.scrollHeight, 150) + 'px'; }
$('input').addEventListener('input', () => { grow(); warm(); });

// ---------- source sheet: the cited page, highlighted, with a title block ----------
async function openSource(s, move = false) {
  const same = activeSrc === s && !$('ref').hidden; activeSrc = s; render(move); if (same && ref?.page === ref?.home) return;
  document.querySelectorAll('.cite').forEach((b) => b.classList.toggle('on', b.dataset.n == s.n && messages[b.closest('.card').dataset.i]?.sources?.includes(s)));
  $('ref').hidden = false;
  $('refDoc').textContent = s.doc; $('refLoc').textContent = s.loc; $('refSec').textContent = s.heading || '–';
  const isPdf = s.doc_kind === 'pdf';
  $('prevPg').hidden = $('nextPg').hidden = $('pgLabel').hidden = $('zoomBtn').hidden = !isPdf;
  $('openOrig').href = `api/docs/${s.doc_id}/file` + (isPdf ? `#page=${s.page}` : '');
  $('openOrig').querySelector('b').textContent = isPdf ? 'Open original' : 'Download original';
  if (isPdf) { ref = { docId: s.doc_id, page: s.page, pages: 0, chunkId: s.chunk_id, home: s.page }; showPage(); }
  else { ref = null; $('refBody').innerHTML = '<div class="textRef">Loading…</div>'; }
  try {
    const r = await fetch(`api/chunks/${s.chunk_id}`); const c = await r.json();
    if (!r.ok) throw new Error(c.detail);
    if (c.name !== s.doc) throw new Error('The library has changed since this answer was written. Ask the question again.');
    if (isPdf && ref) { ref.pages = c.pages; label(); }
    else {
      $('refBody').innerHTML = `<div class="textRef">${md(c.text, false)}</div>`;
      // Word, Excel and PowerPoint have no page picture: mark the row that was used in the text itself.
      const row = messages.flatMap((m) => (m.sources?.includes(s) && m.evidence) || []).find((e) => e.n === s.n)?.row;
      const want = row?.split(/; (?=[^;:]+: )/).map((c) => c.slice(c.indexOf(': ') + 2).trim());
      const hit = want && [...$('refBody').querySelectorAll('tr')].filter((tr) => { const have = [...tr.cells].map((c) => c.textContent.trim()); return want.every((v) => have.includes(v)); });
      if (hit?.length === 1) { hit[0].classList.add('hit'); hit[0].scrollIntoView({ block: 'nearest' }); }
    }
  } catch (e) { $('refBody').innerHTML = `<div class="textRef">This source is no longer available. ${esc(e.message || '')}</div>`; }
}
function label() { $('pgLabel').textContent = `${pad(ref.page)} / ${ref.pages ? pad(ref.pages) : '--'}`; $('prevPg').disabled = ref.page <= 1; $('nextPg').disabled = !!ref.pages && ref.page >= ref.pages; }
function showPage() {
  const hl = ref.page === ref.home ? `?chunk=${ref.chunkId}` : '';
  $('refBody').innerHTML = `<img alt="Page ${ref.page}" onload="this.className='in'" src="api/docs/${ref.docId}/page/${ref.page}.png${hl}">`;
  $('refBody').scrollTop = 0; label();
}
$('prevPg').onclick = () => { if (ref && ref.page > 1) { ref.page--; showPage(); } };
$('nextPg').onclick = () => { if (ref && (!ref.pages || ref.page < ref.pages)) { ref.page++; showPage(); } };
$('zoomBtn').onclick = () => $('zoomBtn').classList.toggle('on', $('refBody').classList.toggle('zoomed'));
function closeRef() { $('ref').hidden = true; ref = null; activeSrc = null; }
addEventListener('keydown', (e) => { if (e.key !== 'Escape') return; if (!$('ref').hidden) { closeRef(); render(false); } else if (!$('desk').hidden) $('desk').hidden = true; });
$('refClose').onclick = () => { closeRef(); render(false); };

// ---------- dictation (where the browser supports it) ----------
const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
if (SR) {
  const rec = new SR(); rec.interimResults = true; rec.lang = 'en-IN'; let base = '';
  $('mic').hidden = false;
  $('mic').onclick = () => { if ($('mic').classList.contains('on')) rec.stop(); else { base = $('input').value; rec.start(); } };
  rec.onstart = () => $('mic').classList.add('on');
  rec.onend = () => $('mic').classList.remove('on');
  rec.onresult = (e) => { $('input').value = (base + ' ' + [...e.results].map((r) => r[0].transcript).join('')).trim(); grow(); };
}

// ---------- the model on this PC (only inside the desktop app) ----------
async function refreshLocal() {
  try {
    const r = await fetch('local/status'); if (!r.ok) throw 0; local = await r.json();
  } catch { local = null; $('modelCard').hidden = true; return false; }
  const c = $('modelCard'); c.hidden = false;
  const mb = (n) => (n / 1048576).toFixed(0);
  document.title = local.app; $('appName').textContent = local.app;
  // The graphics card is only ever tried when the engineer asks: an old card's driver can hang under full load.
  const acc = local.accel, tested = acc && acc.gpu_s !== undefined;
  const accLine = !acc ? '' : acc.mode === 'gpu' ? ` Using graphics card: ${esc(acc.gpu)} (${acc.gpu_s} s vs ${acc.cpu_s ?? '–'} s on the processor).`
    : acc.note ? ` ${esc(acc.note)}` : acc.gpu && tested ? ` ${esc(acc.gpu)} was tested: the processor is faster here${acc.gpu_s ? ` (${acc.cpu_s} s vs ${acc.gpu_s} s)` : ''}.`
    : acc.gpu ? ` Graphics card found: ${esc(acc.gpu)}. Not used yet.` : '';
  const gpuBtn = acc?.gpu && acc.mode !== 'gpu' && !tested ? '<button class="ghost" id="gpuBtn" title="Times the processor and the graphics card and keeps the faster. On an old card the screen may pause for a moment.">Test the graphics card</button>' : '';
  const ver = `<div class="ver">${esc(local.app || '')} ${esc(local.version || '')}${status && local.version && status.version && local.version !== status.version && status.version !== 'dev' && local.version !== 'dev' && !shell ? ` · <a href="https://github.com/dexterity-admin/oil-gas-design-queries/releases/latest" rel="noopener">update to ${esc(status.version)}</a>` : ''}${updLine()}</div>`;
  if (local.state === 'tuning') {
    put(c, `<b><i class="led busy"></i>Checking this PC's speed</b>${esc(local.step || '')}…` + ver);
  } else if (local.state === 'downloading') {
    const pct = local.total ? Math.round(local.done / local.total * 100) : 0;
    put(c, `<b><i class="led busy"></i>${esc(local.step || 'Preparing')}</b>${mb(local.done)} of ${local.total ? mb(local.total) : '?'} MB · ${pct}%<div class="bar"><i style="width:${pct}%"></i></div>` + ver);
  } else if (local.state === 'missing') {
    put(c, `<b><i class="led"></i>Answer on this PC</b>One-time download of ${esc(local.model)}, about ${local.size_mb} MB.` +
      (local.error ? `<div class="err">${esc(local.error)}</div>` : '') + '<button class="cta" id="dlBtn">Download model</button>' + ver);
    $('dlBtn').onclick = async () => { await fetch('local/download', { method: 'POST' }); refreshLocal(); pollLocal(); };
  } else {
    const on = local.state === 'running';
    put(c, `<b><i class="led ${on ? 'ok' : local.state === 'starting' ? 'busy' : ''}"></i>${on ? 'Model loaded' : local.state === 'starting' ? 'Loading model' : 'Model standing by'}</b>${esc(local.model)}. ` +
      accLine + (on ? ' Unloads by itself when idle.<button class="ghost" id="unBtn">Stop the model now</button>' : 'Loads when you ask.') + gpuBtn +
      (local.error ? `<div class="err">${esc(local.error)}</div>` : '') + ver);
    if (on) $('unBtn').onclick = async () => { await fetch('local/unload', { method: 'POST' }); refreshLocal(); };
    if (gpuBtn) $('gpuBtn').onclick = async () => {
      if (!confirm('Test the graphics card now? It takes a minute or two. Save your work in other programs first: on some old graphics cards the screen may pause or the driver may restart.')) return;
      await fetch('local/retune', { method: 'POST' }); refreshLocal(); pollLocal();
    };
  }
  return ['downloading', 'starting', 'tuning'].includes(local.state);
}
let localTimer = null;
async function pollLocal() { clearTimeout(localTimer); const fast = await refreshLocal(); if (local && !document.hidden) localTimer = setTimeout(pollLocal, fast ? 1000 : 15000); }

// ---------- status ----------
async function refresh() {
  try {
    const r = await fetch('api/status'); if (!r.ok) throw 0; const s = await r.json();
    document.title = local?.app || s.app; $('appName').textContent = document.title;
    const working = s.index.state !== 'idle'; serverLLM = !!s.llm_available; status = s;
    // English is the default. Simple English and Tanglish need the office model, so they appear only when it is connected.
    $('style').hidden = !serverLLM; if (!serverLLM && style !== 'english') { style = 'english'; paintStyle(); }
    $('dot').className = 'led ' + (working ? 'busy' : 'ok');
    $('libText').textContent = working ? (s.index.state === 'checking' ? 'checking for changes' : `indexing ${s.index.done}/${s.index.total}`) : `${s.documents} docs`;
    const changed = !lib || lib.documents !== s.documents || lib.chunks !== s.chunks;
    if (changed) { lib = { documents: s.documents, chunks: s.chunks, docs: await (await fetch('api/documents')).json() }; if (!messages.length) render(); }
    if (!$('desk').hidden) paintDesk();
    if ($('connectDlg').open) $('connectDlg').close();
    return working;
  } catch {
    $('dot').className = 'led bad'; $('libText').textContent = 'offline';
    if (local && !$('connectDlg').open) { $('serverUrl').value = local.server_url || ''; $('connectDlg').showModal(); findLibrary(); }
    return false;
  }
}
let status = null, pollTimer = null;
async function poll() { clearTimeout(pollTimer); const working = await refresh(); if (!document.hidden) pollTimer = setTimeout(poll, working ? 1500 : $('desk').hidden ? 30000 : 6000); }
// Nothing is asked for while the window is out of sight; it catches up the moment it is looked at again.
document.addEventListener('visibilitychange', () => { if (!document.hidden) { poll(); pollLocal(); } });
// The engineer app looks for the Library on the office network by itself; typing an address is the fallback.
async function findLibrary() {
  $('connectMsg').textContent = 'Searching the office network for DexMentor Library…';
  try {
    const r = await (await fetch('local/discover', { method: 'POST' })).json();
    if (r.connected) { $('connectMsg').textContent = 'Found it at ' + r.server_url + '. Connecting…'; return refresh(); }
  } catch {}
  $('connectMsg').textContent = 'No Library answered on this network. Check that the Library PC is on and the DexMentor Library program is running, or enter its address (it is shown at the top of the Library desk).';
}
$('connectBtn').onclick = async () => {
  const r = await fetch('local/settings', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ server_url: $('serverUrl').value }) });
  if (!r.ok) { $('connectErr').textContent = (await r.json()).error; return; }
  $('connectErr').textContent = 'Trying…'; await refreshLocal(); if (!(await refresh()) && $('connectDlg').open) $('connectErr').textContent = 'Still no answer from that address. Check it and that the server PC is on.';
};

// ---------- library desk: add documents, watch them being read, check what was read ----------
let admin = false, pin = sessionStorage.getItem('pin') || '', inspecting = null, jobs = [];
const adminHeaders = () => (pin ? { 'X-Admin-Pin': pin } : {});
async function openDesk() {
  $('desk').hidden = false;
  const c = await (await fetch('api/admin/check', { headers: adminHeaders() })).json();
  admin = c.admin; $('drop').hidden = !admin; $('pinBar').hidden = admin;
  paintOffice(); paintPack(); paintFolders(); paintAdmin(c); poll();
}
// Admin PIN and stopping the Library: the Library has no window of its own to close.
function paintAdmin(c) {
  const el = $('adminCard'); el.hidden = !admin; if (!admin) return;
  el.innerHTML = `<b><i class="led ${c.pin_set ? 'ok' : ''}"></i>Managing from other PCs · ${c.pin_set ? 'PIN set' : 'off'}</b>Without a PIN the library can only be changed on this PC. Set one to manage it from any PC on the network.
    <div class="row"><input id="newPin" type="password" placeholder="New PIN, 8 characters or more" autocomplete="new-password"><button class="ghost" id="setPin">${c.pin_set ? 'Change PIN' : 'Set PIN'}</button><button class="ghost" id="quitLib">Stop the Library</button></div><div id="adminErr" class="err" role="alert"></div>${updLine()}`;
  $('setPin').onclick = async () => { const v = $('newPin').value; const r = await fetch('api/admin/pin', { method: 'POST', headers: { 'Content-Type': 'application/json', ...adminHeaders() }, body: JSON.stringify({ pin: v }) }); const j = await r.json(); if (!r.ok) { $('adminErr').textContent = j.detail; return; } pin = v; sessionStorage.setItem('pin', v); openDesk(); };
  $('quitLib').onclick = async () => { if (!confirm('Stop DexMentor Library? Engineers will not get answers until it is started again.')) return; await fetch('api/admin/quit', { method: 'POST', headers: adminHeaders() }); $('adminErr').textContent = 'The Library is stopping. Start it again from the Start menu.'; };
}
async function paintFolders(list) {
  list = list || await (await fetch('api/admin/folders')).json(); const c = $('folderCard'); c.hidden = !admin && !list.length;
  c.innerHTML = '<b><i class="led ' + (list.length ? (list.every((f) => f.reachable) ? 'ok' : 'bad') : '') + '"></i>Linked folders</b>' +
    'Read a folder where it already is, such as a mapped network drive, including all its sub-folders. Files there are never copied, changed or deleted. New files are picked up every 30 minutes.' +
    list.map((f) => `<div class="job${f.reachable ? '' : ' err'}"><span>${esc(f.path)}</span><span class="grow"></span><span>${f.reachable ? f.documents + ' documents' + (f.skipped ? ' · ' + f.skipped + ' old-format files skipped' : '') : 'cannot be reached right now (its documents are kept)'}</span>${admin ? `<button class="rm" data-p="${esc(f.path)}" title="Unlink this folder" aria-label="Unlink this folder">${X}</button>` : ''}</div>`).join('') +
    (admin ? `<div class="row"><input id="folderPath" placeholder="Z:\\Standards   or   \\\\fileserver\\Standards"><button class="ghost" id="folderAdd">Link folder</button><button class="ghost" id="rescan">Re-scan now</button></div><div id="folderErr" class="err"></div>` : '');
  if (!admin) return;
  const call = async (url, path) => { const r = await fetch(url, { method: 'POST', headers: { 'Content-Type': 'application/json', ...adminHeaders() }, body: JSON.stringify({ path }) }); const j = await r.json(); if (!r.ok) { $('folderErr').textContent = j.detail; return; } lib = null; paintFolders(j); poll(); setTimeout(() => paintFolders(), 4000); };
  $('folderAdd').onclick = () => call('api/admin/folders', $('folderPath').value);
  $('rescan').onclick = async () => { await fetch('api/reindex', { method: 'POST' }); poll(); setTimeout(() => paintFolders(), 4000); };
  c.querySelectorAll('.rm').forEach((b) => { b.onclick = () => confirm(`Unlink "${b.dataset.p}"? Its documents leave the index; the files themselves are not touched.`) && call('api/admin/folders/unlink', b.dataset.p); });
}
function paintDesk() {
  const s = status, docs = lib?.docs || [];
  $('deskSummary').textContent = `${s.documents} documents · ${s.chunks} sections read · version ${s.version} · engineers' PCs connect to ${s.address}`;
  const log = Object.fromEntries((s.index.log || []).map((e) => [e.name, e]));
  let prog = jobs.map((j) => `<div class="job ${j.state}"><span>${esc(j.name)}</span><div class="bar"><i style="width:${j.pct}%"></i></div><span>${j.state === 'err' ? esc(j.msg) : j.pct < 100 ? j.pct + '%' : 'received'}</span></div>`).join('');
  if (s.index.state !== 'idle') prog += pipeHtml(['Receive', 'Read', 'Index', 'Ready'], s.index.state === 'embedding' ? 2 : 1, `<b>${s.index.done} of ${s.index.total}</b>`, s.index.total ? (s.index.done / s.index.total).toFixed(2) : 0) +
    `<div class="job"><span>${esc(s.index.current ? (s.index.state === 'checking' ? 'checking ' : '') + s.index.current : s.index.state === 'checking' ? 'checking for new and changed files' : 'building the meaning index')}</span></div>`;
  put($('register'), docs.length ? `<table><thead><tr><th>No.</th><th></th><th>Document</th><th>Type</th><th>Pages</th><th>Passages</th><th>Tables</th><th></th></tr></thead><tbody>` +
    docs.map((d, i) => `<tr data-id="${d.id}" class="${inspecting === d.id ? 'sel' : ''}"><td class="mono">${pad(i + 1)}</td><td><i class="led ${log[d.name]?.error ? 'bad' : d.note || !d.chunks ? 'busy' : 'ok'}" title="${log[d.name]?.error ? 'Could not be read' : d.note || !d.chunks ? 'Check: ' + esc(d.note || 'no text found') : 'Read'}"></i></td><td class="nm">${esc(d.name)}${d.folder ? `<small style="color:var(--mute)">${d.linked ? 'linked: ' : ''}${esc(d.folder)}</small>` : ''}${d.note ? `<small>${esc(d.note)}</small>` : ''}${log[d.name]?.error ? `<small>${esc(log[d.name].error)}</small>` : ''}</td><td class="mono">${esc(d.kind.toUpperCase())}</td><td class="mono">${d.pages}</td><td class="mono">${d.chunks}</td><td class="mono">${d.tables}</td><td>${admin && !d.linked ? '<button class="rm" title="Remove from the library">Remove</button>' : ''}</td></tr>`).join('') + '</tbody></table>'
    : '<p class="hint">The library is empty. Add your standards, design bases and reference documents to begin.</p>');
  const failed = (s.index.errors || []).length; if (failed) prog += `<div class="job err">${failed} file(s) could not be read: ${esc(s.index.errors.join('; '))}</div>`;
  const copies = s.index.duplicate_count || 0; if (copies) prog += `<div class="job"><span>${copies} ${copies === 1 ? 'copy' : 'copies'} of documents already in the library not read again: ${esc((s.index.duplicates || []).map((d) => `${d.name} (same as ${d.of})`).join('; '))}${copies > (s.index.duplicates || []).length ? '; …' : ''}</span></div>`;
  put($('deskProgress'), prog);
}
$('register').addEventListener('click', async (e) => {
  const tr = e.target.closest('tr[data-id]'); if (!tr) return; const id = +tr.dataset.id, d = lib.docs.find((x) => x.id === id);
  if (e.target.classList.contains('rm')) {
    if (!confirm(`Remove "${d.name}" from the library? The file is deleted from the server's library folder.`)) return;
    await fetch(`api/admin/docs/${id}`, { method: 'DELETE', headers: adminHeaders() }); if (inspecting === id) { inspecting = null; $('inspect').innerHTML = ''; } lib = null; return poll();
  }
  inspecting = id; paintDesk();
  const ps = await (await fetch(`api/admin/docs/${id}/passages`)).json();
  $('inspect').innerHTML = `<p class="hint"><b>${esc(d.name)}</b>: passages ${ps.length}, tables ${ps.filter((p) => p.kind === 'table').length}. Compare a few against the original.</p>` +
    ps.map((p) => `<div class="psg ${p.kind}"><div class="cap"><b>${esc(p.kind)}</b><span>${esc(p.loc)}</span><span>${esc(p.heading || '')}</span></div>${md(p.text, false)}</div>`).join('');
});
function sendFiles(files) {
  [...files].forEach((f) => {
    const j = { name: f.name, pct: 0, state: '' }; jobs.unshift(j); jobs = jobs.slice(0, 12);
    const x = new XMLHttpRequest(); x.open('PUT', 'api/admin/files/' + encodeURIComponent(f.name));
    if (pin) x.setRequestHeader('X-Admin-Pin', pin);
    x.upload.onprogress = (e) => { j.pct = Math.round(e.loaded / e.total * 100); paintDesk(); };
    x.onload = () => { if (x.status === 200) { j.pct = 100; j.state = 'done'; } else { j.state = 'err'; try { j.msg = JSON.parse(x.responseText).detail; } catch { j.msg = 'failed'; } } lib = null; poll(); };
    x.onerror = () => { j.state = 'err'; j.msg = 'connection lost'; paintDesk(); };
    x.send(f);
  });
  paintDesk();
}
$('fileInput').onchange = (e) => { sendFiles(e.target.files); e.target.value = ''; };
['dragover', 'dragleave', 'drop'].forEach((t) => $('drop').addEventListener(t, (e) => { e.preventDefault(); $('drop').classList.toggle('over', t === 'dragover'); if (t === 'drop') sendFiles(e.dataTransfer.files); }));
$('pinBtn').onclick = async () => { pin = $('pinInput').value; sessionStorage.setItem('pin', pin); await openDesk(); if (!admin) { pin = ''; $('pinInput').value = ''; $('pinErr').textContent = 'That PIN is not right.'; } else $('pinErr').textContent = ''; };
async function paintOffice(o) {
  o = o || await (await fetch('api/admin/office', { headers: adminHeaders() })).json(); const c = $('officeCard'); c.hidden = false;
  const state = !o.enabled ? 'Not connected' : !o.reachable ? 'Cannot reach that PC' : !o.model_present ? 'Reached, but the model is not installed there' : 'Connected';
  c.innerHTML = `<b><i class="led ${o.enabled && o.reachable && o.model_present ? 'ok' : o.enabled ? 'bad' : ''}"></i>Office model · ${state}</b>
    A larger model on the office PC (through Ollama) adds deeper answers, Simple English and Tanglish for everyone. Without it the app works in English.` +
    (admin ? `<div class="row"><input id="offUrl" placeholder="http://gaming-pc:11434" value="${o.enabled ? esc(o.url) : ''}"><input id="offModel" placeholder="model name" value="${esc(o.model || '')}"></div>
      <div class="row"><button class="ghost" id="offSave">Connect and test</button>${o.enabled ? '<button class="ghost" id="offOff">Disconnect</button>' : ''}</div>` +
      (o.reachable && o.models.length ? `<div class="mono" style="margin-top:8px">Installed there: ${o.models.map(esc).join(', ')}</div>` : '') : '');
  const set = async (url) => { const r = await fetch('api/admin/office', { method: 'POST', headers: { 'Content-Type': 'application/json', ...adminHeaders() }, body: JSON.stringify({ url, model: $('offModel').value.trim() }) }); paintOffice(await r.json()); refresh(); };
  if (admin) { $('offSave').onclick = () => set($('offUrl').value.trim() || 'http://127.0.0.1:11434'); if ($('offOff')) $('offOff').onclick = () => set(''); }
}
async function paintPack(p) {
  p = p || await (await fetch('api/admin/pack', { headers: adminHeaders() })).json(); const c = $('packCard');
  c.hidden = !(admin || p.connected); if (c.hidden) return;
  const state = !p.connected ? 'Not connected' : p.error ? 'Needs attention' : `${p.documents} document${p.documents === 1 ? '' : 's'} on the shelf`;
  c.innerHTML = `<b><i class="led ${p.connected && !p.error ? 'ok' : p.connected ? 'bad' : ''}"></i>Starter pack · ${state}</b>
    The company's own reference documents, kept in a private GitHub repository. The Library downloads them by itself and picks up new ones you add there.` +
    (p.error ? `<div class="err">${esc(p.error)}</div>` : '') +
    (admin ? `<div class="row"><input id="packRepo" placeholder="owner/private-repository" value="${esc(p.repo || '')}"><input id="packKey" type="password" autocomplete="off" placeholder="${p.connected ? 'access key saved' : 'read-only access key'}"></div>
      <div class="row"><button class="ghost" id="packSave">${p.connected ? 'Check for new documents' : 'Connect'}</button>${p.connected ? '<button class="ghost" id="packOff">Disconnect</button>' : ''}</div>` : '');
  if (!admin) return;
  const set = async (repo) => {
    $('packSave').disabled = true; $('packSave').textContent = 'Working…';
    const r = await fetch('api/admin/pack', { method: 'POST', headers: { 'Content-Type': 'application/json', ...adminHeaders() }, body: JSON.stringify({ repo, token: $('packKey').value.trim() }) });
    const j = await r.json(); paintPack(r.ok ? j : { connected: p.connected, documents: p.documents, repo, error: j.detail || 'That did not work.' }); poll();
  };
  $('packSave').onclick = () => set($('packRepo').value.trim() || ' '); if ($('packOff')) $('packOff').onclick = () => set('');
}
$('libBtn').onclick = openDesk;
$('deskClose').onclick = () => { $('desk').hidden = true; };

// ---------- in-app updates (only inside the DexMentor Ask and DexMentor Library apps) ----------
// The app checks GitHub every hour, downloads a newer version in the background and checks its fingerprint.
// Here the person decides when: "Restart and update" stops the app's background work, installs and reopens.
const shell = window.__TAURI_INTERNALS__;
let upd = null, updLater = null;
const isDesk = () => location.hash === '#desk' || !local;
async function paintUpdate() {
  if (!shell) return;
  try { upd = await shell.invoke('update_status'); } catch { return; }
  const bar = $('updBar'), name = document.title, mb = (n) => (n / 1048576).toFixed(0);
  let html = '';
  if (upd.state === 'installing') html = `<b>Installing ${esc(name)} ${esc(upd.version || '')}…</b>It opens again by itself in a moment.`;
  else if (upd.state === 'ready' && updLater !== upd.version) {
    html = `<b>${esc(name)} ${esc(upd.version)} is ready to install.</b>` +
      (isDesk() ? 'The Library restarts for about a minute; engineers reconnect by themselves. Documents and the index are kept.'
        : 'The app closes for a few seconds, installs it and opens again. Your saved chats and settings are kept. If the new version has a newer model, it is downloaded by itself.') +
      '<div class="row"><button class="cta" id="updGo">Restart and update</button><button class="ghost" id="updLater">Later</button></div>';
  } else if (upd.updated && !sessionStorage.getItem('updSeen')) {
    html = `<b>Updated to ${esc(upd.updated)}.</b>`; sessionStorage.setItem('updSeen', '1'); setTimeout(() => { $('updBar').hidden = true; }, 8000);
  } else if (upd.failed && upd.state !== 'ready' && !sessionStorage.getItem('updFailSeen')) {
    html = `<b>The update to ${esc(upd.failed)} did not finish.</b>Nothing was changed. It is offered again after the next check. <div class="row"><button class="ghost" id="updLater">OK</button></div>`;
    sessionStorage.setItem('updFailSeen', '1');
  }
  bar.innerHTML = html; bar.hidden = !html;
  if ($('updGo')) $('updGo').onclick = () => installUpdate(false);
  if ($('updLater')) $('updLater').onclick = () => { updLater = upd.version; bar.hidden = true; };
}
async function installUpdate(back) {
  const working = busy ? 'An answer is still being written and will be lost. ' : status?.index?.state && status.index.state !== 'idle' && isDesk() ? 'Documents are being read; that continues after the update. ' : '';
  if (back && !confirm(`Go back to version ${upd.previous}? ${document.title} closes, installs it and opens again. Your data is kept.`)) return;
  if (!back && working && !confirm(working + 'Restart and update now?')) return;
  $('updBar').hidden = false; $('updBar').innerHTML = `<b>Closing ${esc(document.title)} to install…</b>`;
  try { await shell.invoke('update_install', { back }); } catch (e) { $('updBar').innerHTML = `<b>The update could not start.</b>${esc(String(e))}<div class="row"><button class="ghost" id="updLater">OK</button></div>`; $('updLater').onclick = () => { $('updBar').hidden = true; }; }
}
// One line under the version: when it was checked, check now, and the way back to the version before.
function updLine() {
  if (!shell || !upd) return '';
  const t = upd.checked ? new Date(upd.checked * 1000).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }) : '';
  const st = upd.state === 'downloading' ? `Downloading ${upd.version} · ${upd.total ? Math.round(upd.done / upd.total * 100) : 0}%`
    : upd.state === 'checking' ? 'Checking for updates…' : upd.state === 'error' ? esc(upd.error) : upd.state === 'current' ? `Up to date${t ? ' (checked ' + t + ')' : ''}` : upd.state === 'ready' ? `${esc(upd.version)} is ready` : 'Checks for updates every hour';
  return `<div class="updline">${st} · <a href="#" data-upd="check">Check now</a>${upd.previous ? ` · <a href="#" data-upd="back">Go back to ${esc(upd.previous)}</a>` : ''}</div>`;
}
document.addEventListener('click', async (e) => {
  const a = e.target.closest('[data-upd]'); if (!a) return; e.preventDefault();
  if (a.dataset.upd === 'back') return installUpdate(true);
  a.textContent = 'Checking…'; updLater = null; upd = await shell.invoke('update_check'); paintUpdate(); refreshLocal(); if (!$('desk').hidden) openDesk();
});
if (shell) { paintUpdate(); setInterval(paintUpdate, 60000); }

window.dxReady = true; renderChats(); render(); poll(); pollLocal();
loadChats().then(() => { renderChats(); render(); });
if (location.hash === '#desk') openDesk();
