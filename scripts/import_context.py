#!/usr/bin/env python3
"""Context passage importer: Berean Standard Bible prose with English-to-original alignment. Python stdlib only.

  python3 scripts/import_context.py

Reads the pinned BSB-publishing/bsb2usfm release assets (cached in .cache/bsb-v5.24/, downloaded and
SHA-256 verified when missing) and writes data/context/<Book>/<chapter>.json plus data/context/index.json.

Alignment comes only from the publisher's data:
  * BSB_int_usj: each `rb` span is an English word/phrase whose `gloss` is the Hebrew/Greek word it translates.
  * BSB_full_strongs_usj: the same English spans in the same order with Strong's numbers, plus `-` spans for
    untranslated words. A verse takes Strong's numbers only when both files give exactly the same English
    span sequence and the same verse prose; otherwise the verse is listed in index.json `unpaired`.
  * Local definition key: the single local lexicon entry for that Strong's number; where there are several,
    the key of the same-verse STEP TAGNT/TAHOT word (pinned, see sources.lock.json) with the identical original
    form and Strong's base, only if all such STEP words resolve to one key.
No English text is ever matched against a dictionary. The output directory is replaced in one rename.
"""
import hashlib, io, json, os, re, shutil, sys, unicodedata, zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from import_data import (DATA, OSIS, ROOT, download, fetch, load_json, parse_step_words, resolver,  # noqa: E402
                         token_source, write_atomic)

RELEASE = 'v5.24'
BASE_URL = f'https://github.com/BSB-publishing/bsb2usfm/releases/download/{RELEASE}/'
ASSETS = {
    'int': ('BSB_int_usj.zip', 'e3e7874eb831fec5fd088937381d6f841e43f03a390eef6fe379f279c7a36592'),
    'strongs': ('BSB_full_strongs_usj.zip', '864cdd9c9fed91162d411790197ad705bf0918f304e0ae72680acfda84a62094'),
}
CACHE = ROOT / '.cache' / f'bsb-{RELEASE}'
OUT = DATA / 'context'
USFM = ('GEN EXO LEV NUM DEU JOS JDG RUT 1SA 2SA 1KI 2KI 1CH 2CH EZR NEH EST JOB PSA PRO ECC SNG ISA JER LAM EZK DAN '
        'HOS JOL AMO OBA JON MIC NAM HAB ZEP HAG ZEC MAL MAT MRK LUK JHN ACT ROM 1CO 2CO GAL EPH PHP COL 1TH 2TH 1TI '
        '2TI TIT PHM HEB JAS 1PE 2PE 1JN 2JN 3JN JUD REV').split()
assert len(USFM) == len(OSIS) == 66

HEADINGS = {'s', 's1', 's2', 's3', 's4', 'ms', 'ms1', 'ms2', 'ms3', 'qa', 'sp'}
SKIP_PARAS = {'id', 'h', 'toc1', 'toc2', 'toc3', 'mt', 'mt1', 'mt2', 'mt3', 'r', 'mr', 'sr', 'rem', 'ide', 'cl'}
WS = re.compile(r'\s+')
LETTER = re.compile(r'[^\W\d_]')


def asset(key):
    """Cached release asset bytes, downloaded on first use; refuses anything not matching the pinned SHA-256."""
    name, sha = ASSETS[key]
    path = CACHE / name
    if not path.exists():
        print(f'download {BASE_URL + name}', flush=True)
        data = download(BASE_URL + name)
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(name + '.tmp')
        tmp.write_bytes(data)
        os.replace(tmp, path)
    data = path.read_bytes()
    got = hashlib.sha256(data).hexdigest()
    if got != sha:
        raise SystemExit(f'{path}: sha256 {got} does not match pinned {sha}; refusing to import')
    return data


def text_of(node):
    """Plain text of a heading, ignoring notes."""
    if isinstance(node, str):
        return node
    if node.get('type') == 'note':
        return ''
    return ''.join(text_of(k) for k in node.get('content', []))


def parse_book(usj, word_marker):
    """USJ book -> {chapter: {verse: {'h': [headings], 's': [segments]}}}.

    Segments are plain strings (unaligned prose/punctuation) or ('w', english, attrs) / ('add', english).
    Verse '0' holds text before verse 1 (psalm titles)."""
    out, ch, verse, pending, brk = {}, None, None, [], False

    def put(seg):
        nonlocal brk
        if ch is None:
            raise ValueError(f'text before first chapter: {seg!r}')
        text = seg if isinstance(seg, str) else seg[1]
        if verse is None and not text.strip():
            return
        v = out[ch].setdefault(verse or 0, {'h': [], 's': []})
        if pending and text.strip():
            v['h'] += pending
            pending.clear()
        if brk and v['s']:
            last = v['s'][-1]
            last = last if isinstance(last, str) else last[1]
            if not last[-1:].isspace() and not text[:1].isspace():
                v['s'].append(' ')
        brk = False
        v['s'].append(seg)

    def walk(nodes):
        nonlocal ch, verse, brk
        for n in nodes:
            if isinstance(n, str):
                if n and ch is not None:
                    put(n)
                continue
            t, m = n.get('type'), n.get('marker')
            if t == 'chapter':
                ch, verse = int(n['number']), None
                out[ch] = {}
            elif t == 'verse':
                if not n['number'].isdigit():
                    raise ValueError(f'unsupported verse number {n["number"]!r} at {n.get("sid")}')
                verse = int(n['number'])
                if verse in out[ch]:
                    raise ValueError(f'duplicate verse {n.get("sid")}')
                out[ch][verse] = {'h': pending[:], 's': []}
                pending.clear()
            elif t == 'note' or t == 'ms' or t == 'figure':
                continue
            elif t == 'book':
                continue
            elif t == 'para':
                if m in SKIP_PARAS:
                    continue
                if m in HEADINGS:
                    h = WS.sub(' ', text_of(n)).strip()
                    if h:
                        pending.append(h)
                    continue
                brk = True
                walk(n.get('content', []))
                brk = True
            elif t == 'char' and m == word_marker:
                k = n.get('content', [])
                if not all(isinstance(x, str) for x in k):
                    raise ValueError(f'nested markup in {m} at {ch}:{verse}: {k!r}')
                put(('w', ''.join(k), {a: b for a, b in n.items() if a not in ('type', 'marker', 'content')}))
            elif t == 'char' and m == 'add':
                put(('add', text_of(n)))
            elif t == 'char' and m in ('wj', 'nd', 'qs', 'it', 'sc', 'bk', 'tl', 'em', 'bd', 'pn', 'k', 'sls'):
                walk(n.get('content', []))  # formatting only
            elif t == 'optbreak':
                continue
            else:
                raise ValueError(f'unknown USJ node type={t!r} marker={m!r} at chapter {ch} verse {verse}')
    walk(usj['content'])
    return out


MARKS = re.compile(r'\. \. \.|[\[\]]|(?<!\S)-(?!\S)|\s+')
PLACEHOLDERS = ('-', 'vvv')  # full_strongs spans for original words with no English of their own; int omits them


def spans(segs):
    """Ordered English spans as (kind, english, seg). full_strongs conventions are mapped explicitly:
    placeholder spans are dropped and spans inside [ ] are translator-supplied, like int `add`."""
    out, inside = [], False
    for s in segs:
        if isinstance(s, str):
            for c in s:
                inside = True if c == '[' else False if c == ']' else inside
        elif not (s[0] == 'w' and s[1] in PLACEHOLDERS):
            out.append(('add' if s[0] == 'add' or inside else 'w', s[1], s))
    return out


def prose(segs):
    """Verse text with only whitespace, `[ ]`, `. . .` reorder marks, bare `-` and placeholders removed, for exact comparison."""
    return MARKS.sub('', ''.join(s if isinstance(s, str) else '' if s[1] in PLACEHOLDERS else s[1] for s in segs))


def read_zip(data):
    """Zip of USJ books -> {USFM code: usj}."""
    books = {}
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        for name in z.namelist():
            if not name.lower().endswith('.usj'):
                continue
            usj = json.loads(z.read(name).decode('utf-8-sig'))
            code = next((n.get('code') for n in usj['content'] if isinstance(n, dict) and n.get('type') == 'book'), None)
            if code not in USFM or code in books:
                raise ValueError(f'{name}: unexpected or duplicate book code {code!r}')
            books[code] = usj
    if len(books) != 66:
        raise ValueError(f'expected 66 books, found {len(books)}: missing {sorted(set(USFM) - set(books))}')
    return books


def strong_key(s):
    """'H430' -> 'H0430'; None for anything that is not a single plain Strong's number."""
    m = re.fullmatch(r'([GH])(\d{1,4})([a-z]?)', s or '')
    return f'{m.group(1)}{int(m.group(2)):04d}' if m else None


def build_chapter(osis, ch, iv, sv, resolve, stats):
    """Merge one chapter of int (iv) and full_strongs (sv) parses into output verses."""
    out = {}
    for v in sorted(iv):
        segs = iv[v]['s']
        # strip whitespace at verse ends; collapse internal whitespace runs in prose strings
        cleaned, prev = [], ''
        for s in segs:
            if isinstance(s, str):
                s = WS.sub(' ', s)
                if prev.endswith(' '):  # whitespace runs collapse across segment boundaries too
                    s = s.lstrip(' ')
                if not s:
                    continue
            cleaned.append(s)
            prev = s if isinstance(s, str) else s[1]
        while cleaned and isinstance(cleaned[0], str) and not cleaned[0].strip():
            cleaned.pop(0)
        while cleaned and isinstance(cleaned[-1], str) and not cleaned[-1].strip():
            cleaned.pop()
        if cleaned and isinstance(cleaned[0], str):
            cleaned[0] = cleaned[0].lstrip()
        if cleaned and isinstance(cleaned[-1], str):
            cleaned[-1] = cleaned[-1].rstrip()
        words = [s for s in cleaned if not isinstance(s, str) and s[0] == 'w']
        other = sv.get(v)
        paired = None
        if other is not None and prose(cleaned) == prose(other['s']):
            mine, theirs = spans(cleaned), spans(other['s'])
            n = min(len(mine), len(theirs))
            head = next((i for i in range(n) if mine[i][:2] != theirs[i][:2]), n)
            tail = next((i for i in range(n - head) if mine[-1 - i][:2] != theirs[-1 - i][:2]), n - head)
            # pair only the common prefix and suffix of the two ordered streams; a differing middle stays unpaired
            both = list(zip(mine[:head], theirs[:head])) + list(zip(mine[len(mine) - tail:], theirs[len(theirs) - tail:]))
            paired = {id(a[2]): b[2] for a, b in both if a[0] == 'w'}
            if len(paired) < len(words):
                stats['partial'].append(f'{osis}.{ch}.{v}')
        elif words:
            stats['unpaired'].append(f'{osis}.{ch}.{v}')
        segout = []
        for s in cleaned:
            if isinstance(s, str):
                if LETTER.search(s):
                    segout.append({'e': s, 'u': 1})  # English the source leaves without any alignment
                    stats['unaligned'] += 1
                else:
                    segout.append(s)
                continue
            if s[0] == 'add':
                if not LETTER.search(s[1]):
                    segout.append(s[1])  # a supplied quotation mark is punctuation, not a word to preview
                    continue
                segout.append({'e': s[1], 'a': 1})
                stats['supplied'] += 1
                continue
            seg = {'e': s[1]}
            orig = s[2].get('gloss', '').strip()
            if orig:
                seg['o'] = orig
                stats['aligned'] += 1
            else:
                seg['u'] = 1
                stats['unaligned'] += 1
            if paired is not None and id(s) in paired:
                raw = paired[id(s)][2].get('strong', '')
                key = strong_key(raw)
                if key:
                    seg['s'] = key
                    stats['strong'] += 1
                    lex = resolve(key)
                    if lex:
                        seg['k'] = lex
                        stats['lex'] += 1
                elif raw:
                    stats['odd_strong'].add(raw)
            segout.append(seg)
        # displayed whitespace: runs collapse across segment boundaries (span words themselves are unchanged)
        final, last = [], ''
        for seg in segout:
            t = WS.sub(' ', seg if isinstance(seg, str) else seg['e'])
            t = t.lstrip(' ') if last.endswith(' ') else t
            if isinstance(seg, str):
                if t:
                    final.append(t)
            else:
                seg['e'] = t
                final.append(seg)
            last = t or last
        if final and isinstance(final[-1], str):
            final[-1] = final[-1].rstrip()
            if not final[-1]:
                final.pop()
        for i, strip in ((0, str.lstrip), (-1, str.rstrip)):  # e.g. numbers, which the publisher pads as " 245 "
            if final and isinstance(final[i], dict):
                final[i]['e'] = strip(final[i]['e'])
        verse = {'s': final}
        if iv[v]['h']:
            verse['h'] = iv[v]['h']
        # one-to-many the source marks: original words with no English of their own; the source does not say
        # which English span absorbs them, so they are kept per verse, not attached to a guessed span
        extra = [strong_key(s[2].get('strong')) for s in (other or {'s': []})['s'] if not isinstance(s, str) and s[0] == 'w' and s[1] in PLACEHOLDERS]
        if any(extra):
            verse['x'] = list(dict.fromkeys(k for k in extra if k))
            stats['placeholders'] += len(verse['x'])
        out[str(v)] = verse
        stats['verses'] += 1
    return out


def norm_word(w):
    """Original-language word for exact comparison: NFC, case-folded, punctuation (maqaf, sof pasuq, elision) removed."""
    return ''.join(c for c in unicodedata.normalize('NFC', w).casefold() if not unicodedata.category(c).startswith(('P', 'Z')))


def step_keys(files, step, resolve, stats):
    """Occurrence-specific local keys where a Strong's number has several local entries.

    `step` is STEP TAGNT/TAHOT words by chapter ({'John.16': {'13': [{'w', 's'}, ...]}}). A span gets the key only
    when, in the same verse, every STEP word with the same original form and Strong's base resolves to one key."""
    for (osis, ch), verses in files.items():
        for vn, toks in step.get(f'{osis}.{ch}', {}).items():
            verse = verses.get(vn)
            if not verse:
                continue
            keys = {}
            for t in toks:
                if t.get('s'):
                    keys.setdefault((norm_word(t['w']), t['s'][:5]), set()).add(resolve(t['s']))
            for seg in verse['s']:
                if isinstance(seg, dict) and 's' in seg and 'k' not in seg:
                    ks = keys.get((norm_word(seg['o']), seg['s']), set())
                    if len(ks) == 1 and None not in ks and next(iter(ks))[:5] == seg['s']:
                        seg['k'] = next(iter(ks))
                        stats['lex'] += 1
                        stats['lex_step'] += 1


def build(out=OUT, int_zip=None, strongs_zip=None, lex=None, step=None):
    int_books = read_zip(int_zip if int_zip is not None else asset('int'))
    str_books = read_zip(strongs_zip if strongs_zip is not None else asset('strongs'))
    if lex is None:
        progress = load_json(DATA / 'progress.json', None)
        if progress is None:
            raise SystemExit('data/progress.json missing: run python3 scripts/import_data.py first')
        lex = {}
        for c in progress['lexicon']['chunks']:
            lex.update(load_json(DATA / 'lex' / f'{c}.json', {}))
    resolve = resolver(lex)
    books = load_json(DATA / 'books.json', [])
    kjv_counts = {b['id']: b['v'] for b in books}
    stats = {'verses': 0, 'aligned': 0, 'supplied': 0, 'unaligned': 0, 'strong': 0, 'lex': 0, 'lex_step': 0,
             'placeholders': 0, 'unpaired': [], 'partial': [], 'odd_strong': set()}
    files, versification = {}, {}
    for code, osis in zip(USFM, OSIS):
        iv_book = parse_book(int_books[code], 'rb')
        sv_book = parse_book(str_books[code], 'w')
        for ch in sorted(iv_book):
            files[(osis, ch)] = build_chapter(osis, ch, iv_book[ch], sv_book.get(ch, {}), resolve, stats)
            want = kjv_counts.get(osis, [])
            have = {int(v) for v in files[(osis, ch)] if v != '0'}
            if ch <= len(want):
                missing = sorted(set(range(1, want[ch - 1] + 1)) - have)
                extra = sorted(have - set(range(1, want[ch - 1] + 1)))
                if missing or extra:
                    versification[f'{osis}.{ch}'] = {'missing': missing, 'extra': extra}
            else:
                versification[f'{osis}.{ch}'] = {'extra_chapter': True}
    if len(files) != 1189:
        raise ValueError(f'expected 1189 chapters, parsed {len(files)}')
    if step is None:  # pinned STEP files, verified against scripts/sources.lock.json by import_data.fetch
        step, by_src = {}, {}
        for osis, ch in files:
            by_src.setdefault(token_source(osis), []).append(f'{osis}.{ch}')
        for src, chaps in by_src.items():
            step.update(parse_step_words(fetch(src), chaps))
    step_keys(files, step, resolve, stats)
    index = {
        'source': 'Berean Standard Bible (BSB), BSB-publishing/bsb2usfm release ' + RELEASE,
        'repo': 'https://github.com/BSB-publishing/bsb2usfm',
        'assets': {k: {'url': BASE_URL + n, 'sha256': s} for k, (n, s) in ASSETS.items()},
        'license': 'BSB text dedicated to the public domain (release UNLICENSE); conversion software MIT, not used here',
        'credit': 'Berean Standard Bible', 'credit_url': 'https://bereanbible.com',
        'books': 66, 'chapters': len(files),
        **{k: stats[k] for k in ('verses', 'aligned', 'supplied', 'unaligned', 'strong', 'lex', 'lex_step', 'placeholders')},
        'unpaired': stats['unpaired'], 'partial': stats['partial'], 'odd_strong': sorted(stats['odd_strong']),
        'versification': versification,
    }
    tmp = out.with_name(out.name + '.new')
    if tmp.exists():
        shutil.rmtree(tmp)
    for (osis, ch), verses in files.items():
        write_atomic(tmp / osis / f'{ch}.json', verses)
    write_atomic(tmp / 'index.json', index)
    old = out.with_name(out.name + '.old')
    if old.exists():
        shutil.rmtree(old)
    if out.exists():
        os.replace(out, old)
    os.replace(tmp, out)
    if old.exists():
        shutil.rmtree(old)
    return index


def main():
    idx = build()
    print(f"context: {idx['books']} books, {idx['chapters']} chapters, {idx['verses']} verses; "
          f"{idx['aligned']} aligned spans, {idx['supplied']} supplied, {idx['unaligned']} unaligned; "
          f"Strong's on {idx['strong']} ({idx['lex']} with local definitions, {idx['lex_step']} of them by STEP occurrence); "
          f"{idx['placeholders']} untranslated-word numbers kept per verse; {len(idx['unpaired'])} verses unpaired, {len(idx['partial'])} partly paired; "
          f"versification differences in {len(idx['versification'])} chapters; odd strong values {idx['odd_strong'][:10]}")


if __name__ == '__main__':
    main()
