'use strict';
// Verse Study: static client. All data comes from local data/*.json and is inserted as text nodes only.

const DEFAULT = 'John.16.13';
const ALIASES = { jn: 'John', jhn: 'John', mk: 'Mark', mrk: 'Mark', lk: 'Luke', mt: 'Matt' };
// parallel rows after KJV/ASV: BSB comes from the Context data, the others from data/parallel/<book>.json
const VERSIONS = [['BSB', 'Berean Standard Bible'], ['NHEB', 'New Heart English Bible'], ['Webster', 'Webster’s Bible Translation'],
  ['YLT', 'Young’s Literal Translation'], ['Rotherham', 'Rotherham’s Emphasised Bible']];
const EDITIONS = 'TAGNT edition marks: N = Greek in Nestlé-Aland editions (most modern translations); K = Greek used by the KJV translators (Scrivener 1894 Textus Receptus); O = other editions. Brackets mark a variant; lower case marks a difference too minor to necessarily change the translation. Unmarked words are NKO (all editions).';

function findBook(name, books) {
  const k = name.toLowerCase().replace(/[\s.]/g, '');
  const keys = b => [b.id.toLowerCase(), b.name.toLowerCase().replace(/\s/g, '')];
  const exact = books.find(b => keys(b).includes(k) || ALIASES[k] === b.id);
  if (exact) return exact;
  const pre = books.filter(b => keys(b).some(x => x.startsWith(k)));
  return pre.length === 1 ? pre[0] : null;
}

// "John 16:13", "jn 16 13", "1 Cor 13", "John.16.13" -> {b, c, v} or {error}
function parseRef(input, books) {
  const m = /^\s*([1-3]?\s*[a-z][a-z .]*?)\.?\s*(\d+)(?:\s*[:.\s]\s*(\d+))?\s*$/i.exec(input || '');
  if (!m) return { error: 'Enter a reference like “John 16:13”.' };
  const b = findBook(m[1], books);
  if (!b) return { error: `Unknown or ambiguous book “${m[1].trim()}”.` };
  const c = +m[2], v = m[3] ? +m[3] : 1;
  if (c < 1 || c > b.v.length) return { error: `${b.name} has ${b.v.length} chapters.` };
  if (v < 1 || v > b.v[c - 1]) return { error: `${b.name} ${c} has ${b.v[c - 1]} verses.` };
  return { b, c, v };
}

const refId = (b, c, v) => `${b.id}.${c}.${v}`;
const label = (b, c, v) => `${b.name} ${c}:${v}`;

function neighbor(books, r, step) {
  let i = books.indexOf(r.b), c = r.c, v = r.v + step;
  if (v < 1) {
    if (--c < 1) { if (--i < 0) return null; c = books[i].v.length; }
    v = books[i].v[c - 1];
  } else if (v > books[i].v[c - 1]) {
    v = 1;
    if (++c > books[i].v.length) { if (++i >= books.length) return null; c = 1; }
  }
  return { b: books[i], c, v };
}

// "John.1.1-John.1.3" -> link label "John 1:1–3" plus start/end refs
function xrefLabel(s, books) {
  const [a, z] = s.split('-').map(x => parseRef(x, books));
  if (!a || a.error || (z && z.error)) return null;
  let text = label(a.b, a.c, a.v);
  if (z) text += '–' + (z.b !== a.b ? label(z.b, z.c, z.v) : z.c !== a.c ? `${z.c}:${z.v}` : z.v);
  return { a, z, text };
}

if (typeof module !== 'undefined') module.exports = { parseRef, findBook, neighbor, xrefLabel, VERSIONS };

if (typeof document !== 'undefined') {
  const $ = id => document.getElementById(id);
  const main = $('main'), pop = $('pop');
  const cache = new Map();
  let books, progress, seq = 0;

  const getJSON = path => {
    if (!cache.has(path)) {
      cache.set(path, fetch(path).then(r => {
        if (!r.ok) throw new Error(`${r.status} ${path}`);
        return r.json();
      }).catch(e => { cache.delete(path); throw e; }));
    }
    return cache.get(path);
  };

  function el(tag, attrs, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) if (v != null && v !== false) n.setAttribute(k, v);
    for (const k of kids.flat()) if (k != null && k !== false) n.append(k.nodeType ? k : document.createTextNode(String(k)));
    return n;
  }
  const section = (title, ...kids) => el('section', null, el('h2', null, title), ...kids);
  const lexChunk = key => /^[GH]\d{4}[A-Za-z]?$/.test(key) && progress.lexicon.chunks.includes(key.slice(0, 3))
    ? getJSON(`data/lex/${key.slice(0, 3)}.json`) : Promise.resolve({});
  const tokensReady = (b, c) => Object.hasOwn(progress.tokens.chapters, `${b.id}.${c}`);

  function show(nodes, title) {
    main.replaceChildren(...nodes);
    document.title = `${title} — Verse Study`;
    hidePop();
    window.scrollTo(0, 0);
    if (document.activeElement === document.body || !document.activeElement) main.querySelector('h1')?.focus();
  }

  function syncPicker(r) {
    const fill = (sel, items, cur) => {
      sel.replaceChildren(...items.map(([val, txt]) => el('option', { value: val }, txt)));
      sel.value = cur;
    };
    fill($('book'), books.map(b => [b.id, b.name]), r.b.id);
    fill($('chap'), r.b.v.map((_, i) => [i + 1, i + 1]), r.c);
    fill($('verse'), Array.from({ length: r.b.v[r.c - 1] }, (_, i) => [i + 1, i + 1]), r.v);
  }

  async function verseView(r) {
    const my = ++seq;
    const [text, xref, toks] = await Promise.all([
      getJSON(`data/text/${r.b.id}.json`), getJSON(`data/xref/${r.b.id}.json`),
      tokensReady(r.b, r.c) ? getJSON(`data/tokens/${r.b.id}/${r.c}.json`) : null,
    ]);
    if (my !== seq) return;
    sessionStorage.setItem('lastVerse', refId(r.b, r.c, r.v));
    syncPicker(r);
    const verse = (tr, c, v) => (text[tr][c - 1] || [])[v - 1] || '';
    const prev = neighbor(books, r, -1), next = neighbor(books, r, 1);
    const navLink = (n, rel, txt) => n ? el('a', { href: `#/${refId(n.b, n.c, n.v)}`, rel }, txt) : el('span');

    const nt = r.b.nt;
    const sec = (id, ...a) => Object.assign(section(...a), { id, tabIndex: -1 });
    const jump = el('nav', { class: 'jump', 'aria-label': 'On this page' },
      el('p', { class: 'tnav' }, el('a', { href: '#kjv' }, 'KJV'), el('a', { href: '#asv' }, 'ASV')),
      el('p', { class: 'snav' }, el('a', { href: '#parallel' }, 'Parallel'), el('a', { href: '#context' }, 'Context'),
        el('a', { href: '#crossrefs' }, 'Cross References'), el('a', { href: '#original' }, nt ? 'Greek' : 'Hebrew'),
        el('a', { href: '#/about' }, 'Sources')));

    const head = el('nav', { class: 'pn', 'aria-label': 'Previous and next verse' },
      navLink(prev, 'prev', prev && `◄ ${label(prev.b, prev.c, prev.v)}`),
      el('h1', { tabindex: '-1' }, label(r.b, r.c, r.v)),
      navLink(next, 'next', next && `${label(next.b, next.c, next.v)} ►`));

    const parallel = sec('parallel', 'Parallel Verses',
      ...[['KJV', 'King James Version'], ['ASV', 'American Standard Version']].map(([tr, name]) =>
        el('div', { class: 'tr', id: tr.toLowerCase(), tabindex: '-1' }, el('h3', null, name), verse(tr, r.c, r.v) ? el('p', null, verse(tr, r.c, r.v)) : el('p', { class: 'note' }, `This verse is not in the ${name} source text.`))),
      ...VERSIONS.map(([tr, name]) => el('div', { class: 'tr', id: tr.toLowerCase(), tabindex: '-1' }, el('h3', null, name), el('p', { class: 'note' }, 'Loading…'))));

    const context = sec('context', 'Context', el('p', { class: 'note' }, 'Loading the Berean Standard Bible passage…'));

    const refs = (xref[`${r.c}:${r.v}`] || []).map(([s]) => xrefLabel(s, books)).filter(Boolean);
    const xItem = x => el('li', null, el('a', { href: `#/${refId(x.a.b, x.a.c, x.a.v)}` }, x.text));
    const top = refs.slice(0, 8).map(x => {
      const li = xItem(x), p = el('p', { class: 'prev' }, '…');
      li.append(p);
      getJSON(`data/text/${x.a.b.id}.json`).then(t => {
        const end = x.z && x.z.b === x.a.b && x.z.c === x.a.c ? Math.min(x.z.v, x.a.v + 2) : x.a.v;
        p.textContent = t.KJV[x.a.c - 1].slice(x.a.v - 1, end).join(' ') + (x.z && end < x.z.v || x.z && x.z.c !== x.a.c ? ' …' : '');
      }).catch(() => { p.textContent = ''; });
      return li;
    });
    const cross = sec('crossrefs', 'Cross References',
      refs.length ? el('ul', { class: 'xr' }, top) : el('p', { class: 'note' }, 'No cross references for this verse.'),
      refs.length > 8 ? el('details', null, el('summary', null, `All ${refs.length} cross references`),
        el('ul', { class: 'xr all' }, refs.slice(8).map(xItem))) : null,
      el('p', { class: 'note' }, 'From OpenBible.info, ranked by votes.'));

    let orig;
    if (!toks) {
      orig = el('p', { class: 'pending' }, `Original-language words for ${r.b.name} ${r.c} are pending: the scheduled import has covered ${Object.keys(progress.tokens.chapters).length} of ${progress.tokens.queue_total} chapters so far.`);
    } else {
      const words = toks[r.v] || [];
      const title = r.v === 1 && toks['0'] ? tokList(toks['0'], nt, 'Psalm title') : null;
      orig = el('div', null, title,
        words.length ? tokList(words, nt, null) : el('p', { class: 'pending' }, 'No source words are recorded at this verse number (the source uses NRSV versification, which can differ from the KJV).'),
        el('p', { class: 'note' }, nt
          ? 'Text: STEP Bible TAGNT (Translators Amalgamated Greek NT, all words from NA27/28, TR, SBL, Byz and other editions). English word glosses are STEPBible’s per-word translations, not an alignment to the KJV or ASV wording above.'
          : 'Text: STEP Bible TAHOT (Translators Amalgamated Hebrew OT, based on the Leningrad Codex via WLC). English word glosses are STEPBible’s per-word translations, not an alignment to the KJV or ASV wording above.'),
        nt ? el('p', { class: 'note' }, EDITIONS) : null);
    }
    const original = sec('original', nt ?'Greek Text Analysis' : 'Hebrew Text Analysis', orig);

    const cov = el('p', { class: 'cov' }, `Coverage — base text: KJV + ASV (all ${progress.base.chapters} chapters) · cross references: ${refs.length} for this verse · original words: ${toks ? 'imported' : 'pending'} for this chapter · lexicon: ${progress.lexicon.greek} Greek / ${progress.lexicon.hebrew} Hebrew entries. `, el('a', { href: '#/about' }, 'Details'));

    show([jump, head, el('div', { class: 'cols' }, el('div', null, parallel), el('aside', null, context, cross)), original, cov], label(r.b, r.c, r.v));
    contextPassage(r, my, context);
    parallelRows(r, my, VERSIONS.map(([tr]) => parallel.querySelector(`#${tr.toLowerCase()} p`)));
  }

  // fills each added translation row; a failed or stale load only touches its own rows of the current page
  function parallelRows(r, my, rows) {
    const put = (i, text, cls) => { if (my === seq) rows[i].replaceWith(el('p', cls ? { class: cls } : null, text)); };
    const absent = i => put(i, `This verse is not in the ${VERSIONS[i][1]} source text.`, 'note');
    const failed = (from, to) => e => { for (let i = from; i < to; i++) put(i, `This translation could not be loaded (${e.message}). Reload to try again.`, 'pending'); };
    getJSON(`data/context/${r.b.id}/${r.c}.json`).then(ch => {
      const text = segs => segs.map(s => typeof s === 'string' ? s : s.e).join('');
      if (!ch[r.v]) return absent(0);
      put(0, (r.v === 1 && ch['0'] ? text(ch['0'].s) + ' ' : '') + text(ch[r.v].s));
    }).catch(failed(0, 1));
    getJSON(`data/parallel/${r.b.id}.json`).then(d => VERSIONS.forEach(([tr], i) => {
      if (!i) return;
      const e = d[tr], t = e?.v[r.c - 1]?.[r.v - 1];
      if (!e) return put(i, 'This translation is missing from the local data.', 'pending');
      if (!t) return absent(i);
      put(i, (r.v === 1 && e.t?.[r.c] ? e.t[r.c] + ' ' : '') + t);
    })).catch(failed(1, VERSIONS.length));
  }

  // previous/current/next verse as flowing BSB prose; each English span previews its aligned Hebrew/Greek word
  async function contextPassage(r, my, box) {
    const refs = [neighbor(books, r, -1), r, neighbor(books, r, 1)].filter(Boolean);
    const key = x => `${x.b.id}/${x.c}`;
    const keys = [...new Set(refs.map(key))];
    let chaps;
    try {
      const data = await Promise.all(keys.map(k => getJSON(`data/context/${k}.json`)));
      chaps = Object.fromEntries(keys.map((k, i) => [k, data[i]]));
    } catch (e) {
      if (my === seq) box.replaceChildren(box.firstChild, el('p', { class: 'pending' }, `The Berean Standard Bible passage could not be loaded (${e.message}). Reload to try again.`));
      return;
    }
    if (my !== seq) return;
    const items = [];
    refs.forEach((x, i) => {
      const ch = chaps[key(x)], verse = ch[x.v];
      let heads = verse?.h;
      for (let v = x.v - 1; i === 0 && !heads && v > 0; v--) heads = ch[v]?.h?.slice(-1);  // the section the passage starts in
      for (const h of heads || []) items.push(el('li', { class: 'sh' }, el('h3', null, h)));
      const num = x.b !== r.b ? label(x.b, x.c, x.v) : x.c !== r.c ? `${x.c}:${x.v}` : x.v;
      const segs = [...(x.v === 1 && ch['0'] ? [...ch['0'].s, ' '] : []), ...(verse?.s || [])];
      items.push(el('li', x === r ? { class: 'cur', 'aria-current': 'true' } : null,
        el('a', { class: 'vn', href: `#/${refId(x.b, x.c, x.v)}`, 'aria-label': label(x.b, x.c, x.v) }, el('sup', null, num)), ' ',
        verse ? segs.map(s => typeof s === 'string' ? s : word(s, x.b.nt, verse.x)) : el('span', { class: 'note' }, '(not in the Berean Standard Bible text)'), ' '));
    });
    box.replaceChildren(box.firstChild, el('ol', { class: 'ctx', lang: 'en' }, items),
      el('p', { class: 'note' }, 'Hover, focus or tap a word to see the Hebrew or Greek behind it.'),
      el('p', { class: 'credit' }, el('a', { href: 'https://bereanbible.com' }, 'Berean Standard Bible')));
  }

  function word(s, nt, x) {
    const w = el('span', { class: s.a ? 'cw add' : s.o ? 'cw' : 'cw un', tabindex: '0', role: 'button' }, s.e);
    w._seg = s;
    w._nt = nt;
    w._x = x;
    return w;
  }

  function tokList(words, nt, caption) {
    const list = el('ol', { class: 'toks', lang: nt ? 'grc' : 'he', dir: nt ? 'ltr' : 'rtl', 'aria-label': caption || (nt ? 'Greek words' : 'Hebrew words') },
      words.map((t, i) => {
        const inner = [
          el('span', { class: 'w' }, t.w),
          el('span', { class: 'tl', lang: 'en', dir: 'ltr' }, t.t),
          el('span', { class: 'gl', lang: 'en', dir: 'ltr' }, t.g),
          el('span', { class: 'mo', lang: 'en', dir: 'ltr' }, t.m),
          el('span', { class: 'sn', lang: 'en', dir: 'ltr' }, t.s || '—'),
          t.e && t.e !== 'NKO' ? el('span', { class: 'ed', lang: 'en', dir: 'ltr', title: 'Edition mark' }, t.e) : null,
        ];
        const attrs = { class: 'tok', 'data-i': i };
        const node = t.s && !t.x ? el('a', { ...attrs, href: `#/lex/${t.s}` }, inner)
          : el('span', { ...attrs, class: 'tok nolex', tabindex: '0' }, inner);
        node._tok = t;
        node._nt = nt;
        return el('li', null, node);
      }));
    return caption ? el('div', null, el('h3', null, caption), list) : list;
  }

  async function lexView(key) {
    const my = ++seq;
    const back = sessionStorage.getItem('lastVerse') || DEFAULT;
    const backLink = el('p', null, el('a', { href: `#/${back}` }, `← Back to ${back.replace(/\.(\d+)\.(\d+)$/, ' $1:$2')}`));
    if (!/^[GH]\d{4}[A-Za-z]?$/.test(key)) {
      return show([el('h1', { tabindex: '-1' }, 'Unknown word ID'), el('p', null, `“${key}” is not a Strong’s-style ID (e.g. G3752 or H7225G).`), backLink], 'Unknown word');
    }
    const e = (await lexChunk(key))[key];
    if (my !== seq) return;
    if (!e) {
      return show([el('h1', { tabindex: '-1' }, key), el('p', { class: 'pending' }, `No entry for ${key} in the local lexicon yet (pending).`), backLink], key);
    }
    const greek = key[0] === 'G';
    show([
      el('h1', { tabindex: '-1' }, `${key} · `, e.l ? el('span', { lang: greek ? 'grc' : 'he', dir: greek ? 'ltr' : 'rtl' }, e.l) : '(no lemma in source)'),
      el('p', { class: 'lexhead' }, el('span', { class: 'tl' }, e.t), ' — ', el('strong', null, e.g), e.m ? ` (${e.m})` : ''),
      section('Definition', el('p', { class: 'def' }, e.d || 'No definition text in the source.')),
      el('p', { class: 'note' }, greek
        ? 'Source: STEP Bible TBESG (Translators Brief lexicon of Extended Strongs for Greek; based on Abbott-Smith), Tyndale House / STEPBible.org, CC BY 4.0.'
        : 'Source: STEP Bible TBESH (Translators Brief lexicon of Extended Strongs for Hebrew), Tyndale House / STEPBible.org, CC BY 4.0.'),
      backLink,
    ], `${key} ${e.l}`);
  }

  function aboutView() {
    ++seq;
    const t = progress.tokens;
    const bsb = el('li', null, 'Context passage (Berean Standard Bible): loading…');
    getJSON('data/context/index.json').then(x => {
      bsb.textContent = `Context passage (Berean Standard Bible): ${x.books} books, ${x.chapters} chapters, ${x.verses} verses — complete. ${x.aligned} English words/phrases are aligned to a Hebrew or Greek word by the publisher (${x.supplied} more are marked as supplied by the translators); ${x.strong} carry a Strong’s number and ${x.lex} link to a local definition. ${x.unpaired.length + x.partial.length} verses have spans without a Strong’s number because the publisher’s two files differ there. Source: ${x.source}, ${x.license}. `;
      bsb.append(el('a', { href: x.repo }, x.repo));
    }).catch(e => { bsb.textContent = `Context passage coverage could not be loaded (${e.message}).`; });
    const par = el('li', null, 'Parallel translations: loading…');
    getJSON('data/parallel/index.json').then(x => {
      par.replaceChildren('Parallel translations: the Berean Standard Bible row uses the Context passage data above; the others are shown at the KJV verse numbering this site uses:',
        el('ul', null, x.editions.map(e => el('li', null,
          el('strong', null, `${e.name} (${e.code})`), ` — ${e.verses} verses. ${e.missing.length} KJV-numbered verses are not in this edition’s source text and say so; ${e.outside.length} source verses numbered outside the KJV grid are not shown${e.titles ? `; ${e.titles} chapter titles (verse 0) are shown before verse 1` : ''}. License: ${e.license}, per the edition’s `,
          el('a', { href: e.readme }, 'README'), ` (scrollmapper/bible_databases revision ${x.rev.slice(0, 10)}, MIT-licensed packaging).`))));
    }).catch(e => { par.textContent = `Parallel translation coverage could not be loaded (${e.message}).`; });
    show([
      el('h1', { tabindex: '-1' }, 'Sources, licenses & coverage'),
      section('Coverage',
        el('ul', null,
          el('li', null, `Base text (KJV, ASV): ${progress.base.books} books, ${progress.base.chapters} chapters, ${progress.base.verses} verses — complete.`),
          el('li', null, `Cross references: ${progress.xref.kept} links (${progress.xref.nonpositive} with non-positive votes and ${progress.xref.invalid} unresolvable omitted).`),
          el('li', null, `Original-language words: ${Object.keys(t.chapters).length} of ${t.queue_total} chapters imported${t.complete ? ' — complete' : '; more are added by a scheduled daily batch'}.`),
          el('li', null, `Lexicon: ${progress.lexicon.greek} Greek and ${progress.lexicon.hebrew} Hebrew entries.`), bsb, par)),
      section('Sources', el('ul', { class: 'src' }, progress.sources.map(s => el('li', null,
        el('strong', null, s.name), ` — ${s.use}. ${s.license}. `,
        el('a', { href: s.repo }, s.repo), ` (revision ${s.rev.slice(0, 10)})`)))),
      section('Notes', el('p', null, EDITIONS),
        el('p', null, 'Word glosses come from the original-language sources and are not aligned to the KJV/ASV wording. Where a word has no local lexicon entry it is marked rather than guessed.')),
    ], 'Sources');
  }

  function notFound(msg) {
    ++seq;
    show([el('h1', { tabindex: '-1' }, 'Reference not found'), el('p', null, msg), el('p', null, el('a', { href: `#/${DEFAULT}` }, 'Go to John 16:13'))], 'Not found');
  }

  function route() {
    const h = decodeURIComponent(location.hash.slice(1));
    if (h && !h.startsWith('/') && seq) return; // in-page anchors such as the skip link, once a page is shown
    const path = (h.startsWith('/') && h.slice(1)) || DEFAULT;
    let p;
    if (path === 'about') p = aboutView();
    else if (path.startsWith('lex/')) p = lexView(path.slice(4));
    else {
      const r = parseRef(path, books);
      p = r.error ? notFound(r.error) : verseView(r);
    }
    Promise.resolve(p).catch(e => {
      show([el('h1', { tabindex: '-1' }, 'Could not load data'), el('p', null, String(e.message || e))], 'Error');
    });
  }

  // ---- word popover: hover or keyboard focus previews; click/tap opens the definition page ----
  let hideTimer, popFor;
  function hidePop() {
    clearTimeout(hideTimer);
    pop.hidden = true;
    popFor?.removeAttribute('aria-describedby');
    popFor = null;
  }
  const hideSoon = () => { clearTimeout(hideTimer); hideTimer = setTimeout(hidePop, 250); };
  function place(a) {
    const r = a.getBoundingClientRect(), w = pop.offsetWidth;
    pop.style.left = `${Math.max(8, Math.min(r.left, document.documentElement.clientWidth - w - 8)) + scrollX}px`;
    pop.style.top = `${r.bottom + scrollY + 6}px`;
  }
  function showPop(a) {
    clearTimeout(hideTimer);
    if (popFor === a) return;
    hidePop();
    const t = a._tok;
    popFor = a;
    a.setAttribute('aria-describedby', 'pop');
    const lexLine = el('p', { class: 'pd' }, t.x ? 'Definition pending: no local lexicon entry for this tag yet.' : 'Loading definition…');
    pop.replaceChildren(
      el('p', { class: 'pw', lang: a._nt ? 'grc' : 'he', dir: a._nt ? 'ltr' : 'rtl' }, t.w),
      el('p', null, `${t.t} — “${t.g}”`),
      el('p', { class: 'pm' }, `${t.s || 'no tag'} · ${t.m}${t.o ? ` · also ${t.o.join(', ')}` : ''}`),
      lexLine,
      t.x || !t.s ? null : el('a', { href: `#/lex/${t.s}` }, 'Open full definition →'));
    pop.hidden = false;
    place(a);
    if (!t.x && t.s) lexChunk(t.s).then(c => {
      const e = c[t.s];
      if (popFor !== a) return;
      lexLine.textContent = e ? `${e.l || t.s} (${e.t}): ${e.g}. ${e.d.length > 220 ? e.d.slice(0, 220) + '…' : e.d}` : 'Definition pending.';
      place(a);
    }).catch(() => { lexLine.textContent = 'Definition could not be loaded.'; });
  }
  main.addEventListener('mouseover', e => { const a = e.target.closest('.tok'); if (a) showPop(a); });
  main.addEventListener('mouseout', e => { if (e.target.closest('.tok') && !e.relatedTarget?.closest?.('.tok, #pop')) hideSoon(); });
  main.addEventListener('focusin', e => { const a = e.target.closest('.tok'); if (a) showPop(a); else hidePop(); });
  main.addEventListener('focusout', e => { if (!e.relatedTarget?.closest?.('#pop')) hideSoon(); });
  pop.addEventListener('mouseover', () => clearTimeout(hideTimer));
  pop.addEventListener('mouseout', e => { if (!e.relatedTarget?.closest?.('#pop, .tok')) hideSoon(); });
  document.addEventListener('keydown', e => { if (e.key === 'Escape' && !pop.hidden) { const a = popFor; a?.focus(); hidePop(); } });  // focus first: focusin's showPop(a) is then a no-op, so the popover can't reopen

  // ---- context word preview (.cw): hover, focus or tap shows it; Enter/Space moves into its definition link ----
  function showWord(a) {
    clearTimeout(hideTimer);
    if (popFor === a) return;
    hidePop();
    const s = a._seg, he = !a._nt;
    popFor = a;
    a.setAttribute('aria-describedby', 'pop');
    const lexLine = el('div', { class: 'pd' });
    const kids = [el('p', { class: 'pe' }, `“${s.e.trim()}” (BSB)`)];
    if (s.a) kids.push(el('p', null, 'Supplied by the translators for English sense; no Hebrew or Greek word stands behind it.'));
    else if (!s.o) kids.push(el('p', null, 'The source gives no Hebrew or Greek alignment for this English text.'));
    else kids.push(el('p', { class: 'pw', lang: he ? 'he' : 'grc', dir: he ? 'rtl' : 'ltr' }, s.o),
      el('p', { class: 'pm' }, s.s ? `Strong’s ${s.s}` : 'No Strong’s number: the publisher’s Strong’s file differs from its alignment here, so none is guessed.'),
      lexLine, s.k ? el('a', { href: `#/lex/${s.k}` }, 'Open full definition →') : null);
    if (a._x) kids.push(el('p', { class: 'pm' }, `Also in this verse, ${he ? 'Hebrew' : 'Greek'} words the BSB gives no English of their own (the source does not say which phrase carries them): ${a._x.join(', ')}.`));
    pop.replaceChildren(...kids.filter(Boolean));
    pop.hidden = false;
    place(a);
    if (!s.o || !s.s) return;
    lexLine.textContent = 'Loading definition…';
    lexChunk(s.s).then(c => {
      if (popFor !== a) return;
      const e = c[s.k], alts = s.k ? [] : Object.keys(c).filter(k => k.slice(0, 5) === s.s);
      if (e) lexLine.textContent = `${e.l || s.k} (${e.t}): ${e.g}. ${e.d.length > 220 ? e.d.slice(0, 220) + '…' : e.d}`;
      else if (alts.length) lexLine.replaceChildren(`${s.s} has ${alts.length} local entries:`,
        ...alts.map(k => el('a', { href: `#/lex/${k}` }, `${k} ${c[k].l} — ${c[k].g}`)));
      else lexLine.textContent = `No local definition for ${s.s} yet.`;
      place(a);
    }).catch(() => { if (popFor === a) lexLine.textContent = 'Definition could not be loaded.'; });
  }
  main.addEventListener('mouseover', e => { const a = e.target.closest('.cw'); if (a) showWord(a); });
  main.addEventListener('mouseout', e => { if (e.target.closest('.cw') && !e.relatedTarget?.closest?.('.cw, #pop')) hideSoon(); });
  main.addEventListener('focusin', e => { const a = e.target.closest('.cw'); if (a) showWord(a); });
  main.addEventListener('click', e => { const a = e.target.closest('.cw'); if (a) showWord(a); });
  main.addEventListener('keydown', e => {
    const a = e.target.closest?.('.cw');
    if (a && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); showWord(a); pop.querySelector('a')?.focus(); }
  });
  pop.addEventListener('focusout', e => { if (popFor?.matches('.cw') && !e.relatedTarget?.closest?.('#pop')) hideSoon(); });

  // in-page section jumps scroll without touching the hash, so the #/ref deep link and history stay put
  main.addEventListener('click', e => {
    const a = e.target.closest('a[href^="#"]:not([href^="#/"])'), t = a && $(a.hash.slice(1));
    if (t) { e.preventDefault(); t.scrollIntoView(); t.focus({ preventScroll: true }); }
  });

  // ---- reference form and pickers ----
  const err = $('qerr');
  $('go').addEventListener('submit', e => {
    e.preventDefault();
    const r = parseRef($('q').value, books);
    err.hidden = !r.error;
    err.textContent = r.error || '';
    $('q').setAttribute('aria-invalid', r.error ? 'true' : 'false');
    if (!r.error) { $('q').value = ''; location.hash = `#/${refId(r.b, r.c, r.v)}`; }
  });
  $('q').addEventListener('input', () => { err.hidden = true; $('q').removeAttribute('aria-invalid'); });
  const pick = (c, v) => { location.hash = `#/${$('book').value}.${c ?? 1}.${v ?? 1}`; };
  $('book').addEventListener('change', () => pick());
  $('chap').addEventListener('change', () => pick($('chap').value));
  $('verse').addEventListener('change', () => pick($('chap').value, $('verse').value));

  Promise.all([getJSON('data/books.json'), getJSON('data/progress.json')]).then(([b, p]) => {
    books = b; progress = p;
    window.addEventListener('hashchange', route);
    route();
  }).catch(e => { main.replaceChildren(el('p', { class: 'err' }, `Could not load data: ${e.message}`)); });
}
