#!/usr/bin/env python3
"""Verse Study importer. Python stdlib only.

  python3 scripts/import_data.py            base text, cross refs, lexicons, seed chapters
  python3 scripts/import_data.py --batch N  add original-language tokens for the next N queued chapters

Downloads are pinned to upstream commit SHAs, cached in .cache/ and checked against
scripts/sources.lock.json (sha256 recorded on first download, verified afterwards).
Every output file is written atomically and progress.json is written last, so a failed
run leaves the last good data untouched.
"""
import argparse, csv, hashlib, html, io, json, os, re, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / 'data'
CACHE = ROOT / '.cache'
LOCK = ROOT / 'scripts' / 'sources.lock.json'

SM_REV = '59b18c5af5845728c275d5b7178ad0d024172b1f'
STEP_REV = '5de0a47f35f0fc13dfe1430d104e5db8a4285f9c'
SM = f'https://raw.githubusercontent.com/scrollmapper/bible_databases/{SM_REV}/'
STEP = f'https://raw.githubusercontent.com/STEPBible/STEPBible-Data/{STEP_REV}/'
q = urllib.parse.quote

SOURCES = {
    'kjv': SM + 'formats/csv/KJV.csv',
    'asv': SM + 'formats/csv/ASV.csv',
    'xref': SM + 'sources/extras/cross_references.txt',
    'tbesg': STEP + q('Lexicons/TBESG - Translators Brief lexicon of Extended Strongs for Greek - STEPBible.org CC BY.txt'),
    'tbesh': STEP + q('Lexicons/TBESH - Translators Brief lexicon of Extended Strongs for Hebrew - STEPBible.org CC BY.txt'),
    'tagnt-mat-jhn': STEP + q('Translators Amalgamated OT+NT/TAGNT Mat-Jhn - Translators Amalgamated Greek NT - STEPBible.org CC-BY.txt'),
    'tagnt-act-rev': STEP + q('Translators Amalgamated OT+NT/TAGNT Act-Rev - Translators Amalgamated Greek NT - STEPBible.org CC-BY.txt'),
    'tahot-gen-deu': STEP + q('Translators Amalgamated OT+NT/TAHOT Gen-Deu - Translators Amalgamated Hebrew OT - STEPBible.org CC BY.txt'),
    'tahot-jos-est': STEP + q('Translators Amalgamated OT+NT/TAHOT Jos-Est - Translators Amalgamated Hebrew OT - STEPBible.org CC BY.txt'),
    'tahot-job-sng': STEP + q('Translators Amalgamated OT+NT/TAHOT Job-Sng - Translators Amalgamated Hebrew OT - STEPBible.org CC BY.txt'),
    'tahot-isa-mal': STEP + q('Translators Amalgamated OT+NT/TAHOT Isa-Mal - Translators Amalgamated Hebrew OT - STEPBible.org CC BY.txt'),
}

# Shown on the site's About page and mirrored in NOTICES.md.
CREDITS = [
    {'name': 'King James Version (1769) and American Standard Version (1901)', 'use': 'English base text',
     'license': 'Public domain texts (KJV: Crown rights apply in the UK); MIT-licensed packaging by scrollmapper',
     'repo': 'https://github.com/scrollmapper/bible_databases', 'rev': SM_REV},
    {'name': 'OpenBible.info Cross References', 'use': 'Cross references',
     'license': 'CC BY (www.openbible.info), via scrollmapper/bible_databases',
     'repo': 'https://www.openbible.info/labs/cross-references/', 'rev': SM_REV},
    {'name': 'STEP Bible TAGNT / TAHOT (Translators Amalgamated Greek NT / Hebrew OT)', 'use': 'Original-language words, Strong\'s tags, morphology, word glosses',
     'license': 'CC BY 4.0. Credit: STEP Bible (www.STEPBible.org); data created by Tyndale House Cambridge',
     'repo': 'https://github.com/STEPBible/STEPBible-Data', 'rev': STEP_REV},
    {'name': 'STEP Bible TBESG / TBESH (Translators Brief lexicons of Extended Strongs)', 'use': 'Greek and Hebrew definitions',
     'license': 'CC BY 4.0. Attributed to Tyndale House and STEPBible.org; source: STEPBible.github.io/STEPBible-Data',
     'repo': 'https://github.com/STEPBible/STEPBible-Data', 'rev': STEP_REV},
]

BOOKS = [  # (OSIS id used by OpenBible, display name, STEPBible abbreviation)
    ('Gen', 'Genesis', 'Gen'), ('Exod', 'Exodus', 'Exo'), ('Lev', 'Leviticus', 'Lev'), ('Num', 'Numbers', 'Num'),
    ('Deut', 'Deuteronomy', 'Deu'), ('Josh', 'Joshua', 'Jos'), ('Judg', 'Judges', 'Jdg'), ('Ruth', 'Ruth', 'Rut'),
    ('1Sam', '1 Samuel', '1Sa'), ('2Sam', '2 Samuel', '2Sa'), ('1Kgs', '1 Kings', '1Ki'), ('2Kgs', '2 Kings', '2Ki'),
    ('1Chr', '1 Chronicles', '1Ch'), ('2Chr', '2 Chronicles', '2Ch'), ('Ezra', 'Ezra', 'Ezr'), ('Neh', 'Nehemiah', 'Neh'),
    ('Esth', 'Esther', 'Est'), ('Job', 'Job', 'Job'), ('Ps', 'Psalms', 'Psa'), ('Prov', 'Proverbs', 'Pro'),
    ('Eccl', 'Ecclesiastes', 'Ecc'), ('Song', 'Song of Solomon', 'Sng'), ('Isa', 'Isaiah', 'Isa'), ('Jer', 'Jeremiah', 'Jer'),
    ('Lam', 'Lamentations', 'Lam'), ('Ezek', 'Ezekiel', 'Ezk'), ('Dan', 'Daniel', 'Dan'), ('Hos', 'Hosea', 'Hos'),
    ('Joel', 'Joel', 'Jol'), ('Amos', 'Amos', 'Amo'), ('Obad', 'Obadiah', 'Oba'), ('Jonah', 'Jonah', 'Jon'),
    ('Mic', 'Micah', 'Mic'), ('Nah', 'Nahum', 'Nam'), ('Hab', 'Habakkuk', 'Hab'), ('Zeph', 'Zephaniah', 'Zep'),
    ('Hag', 'Haggai', 'Hag'), ('Zech', 'Zechariah', 'Zec'), ('Mal', 'Malachi', 'Mal'),
    ('Matt', 'Matthew', 'Mat'), ('Mark', 'Mark', 'Mrk'), ('Luke', 'Luke', 'Luk'), ('John', 'John', 'Jhn'),
    ('Acts', 'Acts', 'Act'), ('Rom', 'Romans', 'Rom'), ('1Cor', '1 Corinthians', '1Co'), ('2Cor', '2 Corinthians', '2Co'),
    ('Gal', 'Galatians', 'Gal'), ('Eph', 'Ephesians', 'Eph'), ('Phil', 'Philippians', 'Php'), ('Col', 'Colossians', 'Col'),
    ('1Thess', '1 Thessalonians', '1Th'), ('2Thess', '2 Thessalonians', '2Th'), ('1Tim', '1 Timothy', '1Ti'),
    ('2Tim', '2 Timothy', '2Ti'), ('Titus', 'Titus', 'Tit'), ('Phlm', 'Philemon', 'Phm'), ('Heb', 'Hebrews', 'Heb'),
    ('Jas', 'James', 'Jas'), ('1Pet', '1 Peter', '1Pe'), ('2Pet', '2 Peter', '2Pe'), ('1John', '1 John', '1Jn'),
    ('2John', '2 John', '2Jn'), ('3John', '3 John', '3Jn'), ('Jude', 'Jude', 'Jud'), ('Rev', 'Revelation', 'Rev'),
]
OSIS = [b[0] for b in BOOKS]
STEP_TO_OSIS = {b[2]: b[0] for b in BOOKS}
NT_START = OSIS.index('Matt')
SEED = ['John.16', 'Gen.1']
KEY_RE = re.compile(r'^[GH]\d{4}[A-Za-z]?$')


def tahot_file(osis):
    i = OSIS.index(osis)
    return 'tahot-gen-deu' if i < 5 else 'tahot-jos-est' if i < 17 else 'tahot-job-sng' if i < 22 else 'tahot-isa-mal'


def token_source(osis):
    i = OSIS.index(osis)
    if i < NT_START:
        return tahot_file(osis)
    return 'tagnt-mat-jhn' if osis in ('Matt', 'Mark', 'Luke', 'John') else 'tagnt-act-rev'


# ---------- download + cache + lock ----------

def load_json(path, default):
    return json.loads(path.read_text('utf-8')) if path.exists() else default


def write_atomic(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    tmp.write_text(json.dumps(obj, ensure_ascii=False, separators=(',', ':'), sort_keys=True) + '\n', 'utf-8')
    os.replace(tmp, path)


def download(url, attempts=4):
    for i in range(attempts):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': 'verse-study-importer'})
            with urllib.request.urlopen(req, timeout=180) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code < 500 or i == attempts - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if i == attempts - 1:
                raise
        time.sleep(5 * 2 ** i)


def fetch(key):
    url = SOURCES[key]
    path = CACHE / f'{key}.txt'
    if not path.exists():
        print(f'download {key}', flush=True)
        data = download(url)
        CACHE.mkdir(exist_ok=True)
        tmp = path.with_name(path.name + '.tmp')
        tmp.write_bytes(data)
        os.replace(tmp, path)
    data = path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    lock = load_json(LOCK, {})
    pinned = lock.get(key)
    if pinned and (pinned['url'] != url or pinned['sha256'] != digest):
        raise SystemExit(f'{key}: {path} does not match {LOCK.name} (url or sha256); refusing to import')
    if not pinned:
        lock[key] = {'url': url, 'sha256': digest, 'bytes': len(data)}
        LOCK.write_text(json.dumps(lock, indent=1, sort_keys=True) + '\n', 'utf-8')
    return data.decode('utf-8-sig')


# ---------- parsers ----------

def parse_csv_bible(text):
    """scrollmapper CSV (Book,Chapter,Verse,Text) -> {osis: [[verse text]]}. Books mapped by canonical order."""
    out, names = {}, []
    for row in csv.DictReader(io.StringIO(text)):
        name = row['Book']
        if name not in names:
            names.append(name)
        if len(names) > len(OSIS):
            raise ValueError(f'more than 66 books: {name}')
        book = out.setdefault(OSIS[names.index(name)], [])
        ch, v = int(row['Chapter']), int(row['Verse'])
        while len(book) < ch:
            book.append([])
        verses = book[ch - 1]
        while len(verses) < v:
            verses.append('')
        verses[v - 1] = row['Text'].strip()
    if len(names) != 66 or not names[0].lower().startswith('gen') or not names[42].lower().startswith('john'):
        raise ValueError(f'unexpected book order: {names[:3]}... ({len(names)} books)')
    return out


REF_RE = re.compile(r'^([1-3]?[A-Za-z]+)\.(\d+)\.(\d+)$')


def parse_ref(ref):
    """'John.16.13' -> ('John', 16, 13); raises ValueError on malformed or unknown book."""
    m = REF_RE.match(ref.strip())
    if not m or m.group(1) not in OSIS:
        raise ValueError(f'bad reference: {ref!r}')
    return m.group(1), int(m.group(2)), int(m.group(3))


def verse_exists(text, ref):
    b, c, v = ref
    return 0 < c <= len(text[b]) and 0 < v <= len(text[b][c - 1]) and bool(text[b][c - 1][v - 1])


def parse_xrefs(text, kjv):
    """OpenBible TSV -> ({osis: {'c:v': [[target, votes]]}}, stats). Drops non-positive votes and refs not in KJV."""
    out = {b: {} for b in OSIS}
    stats = {'kept': 0, 'nonpositive': 0, 'invalid': 0}
    for line in text.splitlines()[1:]:
        cells = line.split('\t')
        try:
            src, dst, votes = cells[0], cells[1], int(cells[2])
            a = parse_ref(src)
            ends = [parse_ref(x) for x in dst.split('-')]
            if len(ends) > 2 or not all(verse_exists(kjv, r) for r in [a] + ends):
                raise ValueError(line)
        except (ValueError, IndexError):
            stats['invalid'] += 1
            continue
        if votes <= 0:
            stats['nonpositive'] += 1
            continue
        out[a[0]].setdefault(f'{a[1]}:{a[2]}', []).append([dst, votes])
        stats['kept'] += 1
    for book in out.values():
        for refs in book.values():
            refs.sort(key=lambda r: -r[1])
    return out, stats


TAG_RE = re.compile(r'<[^>]*>')
BR_RE = re.compile(r'<\s*br\s*/?\s*>', re.I)


def clean(s):
    """Lexicon markup -> plain text (the site inserts text only, never HTML)."""
    s = TAG_RE.sub('', BR_RE.sub('\n', s))
    s = html.unescape(s)
    return '\n'.join(' '.join(line.split()) for line in s.split('\n')).strip()


def parse_lexicon(text):
    """TBESG/TBESH rows (eStrong, dStrong, uStrong, lemma, translit, morph, gloss, meaning) -> {dStrong: entry}."""
    out = {}
    for line in text.splitlines():
        cells = line.split('\t')
        if len(cells) < 8 or not KEY_RE.match(cells[0].strip()):
            continue
        key = cells[1].split('=')[0].strip()
        if not KEY_RE.match(key):
            continue
        out.setdefault(key, {'l': cells[3].strip(), 't': cells[4].strip(), 'm': cells[5].strip(),
                             'g': clean(cells[6]), 'd': clean(cells[7])})
    return out


def resolver(lex):
    """Token dStrong -> lexicon key: exact match, else the single entry sharing its base number (never guesses between several)."""
    by_base = {}
    for k in lex:
        by_base.setdefault(k[:5], []).append(k)

    def resolve(s):
        if s in lex:
            return s
        cands = by_base.get(s[:5], [])
        return cands[0] if len(cands) == 1 else None
    return resolve


TOKENS_VERSION = 2  # bump when token output changes; done chapters are then re-imported
# Ref & Type, e.g. Jhn.16.13#01=NKO, Mat.17.15[17.14]#01=NKO (KJV verse in []), Gen.31.55(32.1)#01=L
WORD_RE = re.compile(r'^([1-3]?[A-Z][a-z]{1,2})\.(\d+)\.(\d+)((?:\[[^\]]*\]|\([^)]*\)|\{[^}]*\})*)#(\d+)=(.*)$')
LOOSE_RE = re.compile(r'^[1-3]?[A-Z][a-z]{1,2}\.\d+\.\d+\S*#')
KJV_RE = re.compile(r'\[(\d+)\.(\d+)\]')
STRONG_RE = re.compile(r'[GH]\d{4}[A-Za-z]?')


def find_col(cols, *prefixes):
    for p in prefixes:
        for name, i in cols.items():
            if name.lower().startswith(p.lower()):
                return i
    raise ValueError(f'column {prefixes} not found in header {list(cols)}')


def parse_step_words(text, chapters):
    """STEPBible TAGNT/TAHOT -> {'John.16': {'13': [token, ...]}} for the requested chapters only."""
    want, out, cols, unknown = set(chapters), {}, None, set()
    for line in text.splitlines():
        cells = line.split('\t')
        head = cells[0].strip()
        if head in ('Word & Type', 'Eng (Heb) Ref & Type'):
            cols = {c.strip(): i for i, c in enumerate(cells)}
            continue
        m = WORD_RE.match(head)
        if not m:
            if LOOSE_RE.match(head):
                raise ValueError(f'unrecognised word reference: {head!r}')
            continue
        osis = STEP_TO_OSIS.get(m.group(1))
        if osis is None:
            unknown.add(m.group(1))
            continue
        ch, v = int(m.group(2)), int(m.group(3))
        if '[' in m.group(4):  # TAGNT: NRSV numbering with the KJV verse in square brackets
            kjv = KJV_RE.search(m.group(4))
            if not kjv:
                raise ValueError(f'unrecognised KJV versification: {head!r}')
            ch, v = int(kjv.group(1)), int(kjv.group(2))
        chap = f'{osis}.{ch}'
        if chap not in want:
            continue
        if cols is None:
            raise ValueError(f'word row before header: {line[:120]!r}')
        greek = 'Greek' in cols
        word = cells[find_col(cols, 'Greek', 'Hebrew')].strip()
        if greek:
            w = re.match(r'^(.*?)\s*\(([^)]*)\)\s*$', word)
            word, translit = (w.group(1), w.group(2)) if w else (word, '')
            strongs, _, morph = cells[find_col(cols, 'dStrongs')].partition('=')
        else:
            translit = cells[find_col(cols, 'Transliteration')].strip()
            strongs, morph = cells[find_col(cols, 'dStrongs')], cells[find_col(cols, 'Grammar')]
        gloss = cells[find_col(cols, 'English translation', 'Translation')].strip()
        # TAHOT marks the root word's Strong's in braces; prefixes/suffixes carry their own numbers
        main = re.search(r'\{([GH]\d{4}[A-Za-z]?)\}', strongs)
        main = main.group(1) if main else (STRONG_RE.findall(strongs) or [None])[0]
        tok = {'w': re.sub(r'[/\\¶]', '', word).strip(), 't': translit.replace('/', ''),
               'g': ' '.join(gloss.replace('/', ' ').split()), 's': main, 'm': morph.strip()}
        others = [s for s in STRONG_RE.findall(strongs) if s != tok['s']]
        if others:
            tok['o'] = others
        if greek:
            tok['e'] = m.group(6).strip()
        out.setdefault(chap, {}).setdefault(str(v), []).append(tok)
    if unknown:
        raise ValueError(f'unknown STEPBible book abbreviations: {sorted(unknown)}')
    return out


# ---------- build steps ----------

def full_queue(books):
    counts = {b['id']: len(b['v']) for b in books}
    order = SEED + [f'John.{c}' for c in range(1, counts['John'] + 1)]
    order += [f'{b}.{c}' for b in OSIS[NT_START:] + OSIS[:NT_START] for c in range(1, counts[b] + 1)]
    seen, out = set(), []
    for c in order:
        if c not in seen:
            seen.add(c)
            out.append(c)
    return out


def build_base(out=DATA):
    kjv, asv = parse_csv_bible(fetch('kjv')), parse_csv_bible(fetch('asv'))
    xrefs, xstats = parse_xrefs(fetch('xref'), kjv)
    lex = {**parse_lexicon(fetch('tbesg')), **parse_lexicon(fetch('tbesh'))}
    if not any(k.startswith('G') for k in lex) or not any(k.startswith('H') for k in lex):
        raise ValueError('lexicon parse produced no Greek or Hebrew entries')
    for key in sorted({token_source(b) for b in OSIS}):  # pin every hash and validate every row reference up front
        parse_step_words(fetch(key), [])
    books = [{'id': o, 'name': n, 'nt': i >= NT_START, 'v': [len(ch) for ch in kjv[o]]} for i, (o, n, _) in enumerate(BOOKS)]
    chunks = {}
    for k, e in lex.items():
        chunks.setdefault(k[:3], {})[k] = e
    # all computed: now write (each file atomic; progress last)
    for o in OSIS:
        write_atomic(out / 'text' / f'{o}.json', {'KJV': kjv[o], 'ASV': asv.get(o, [])})
        write_atomic(out / 'xref' / f'{o}.json', xrefs[o])
    for c, entries in chunks.items():
        write_atomic(out / 'lex' / f'{c}.json', entries)
    write_atomic(out / 'books.json', books)
    progress = load_json(out / 'progress.json', {})
    progress.update({
        'sources': CREDITS,
        'base': {'translations': ['KJV', 'ASV'], 'books': len(books), 'chapters': sum(len(b['v']) for b in books),
                 'verses': sum(sum(b['v']) for b in books)},
        'xref': xstats,
        'lexicon': {'greek': sum(k.startswith('G') for k in lex), 'hebrew': sum(k.startswith('H') for k in lex),
                    'chunks': sorted(chunks)},
    })
    progress.setdefault('tokens', {'chapters': {}})
    progress['tokens']['queue_total'] = len(full_queue(books))
    write_atomic(out / 'progress.json', progress)
    return progress


def run_batch(n, out=DATA):
    """Import tokens for the next n queued chapters. Returns the chapters added (empty when the corpus is complete)."""
    books = load_json(out / 'books.json', None)
    progress = load_json(out / 'progress.json', None)
    if books is None or progress is None:
        raise SystemExit('base data missing: run python3 scripts/import_data.py first')
    done = progress['tokens']['chapters']
    stale = list(done) if progress['tokens'].get('version') != TOKENS_VERSION else []
    todo = stale + [c for c in full_queue(books) if c not in done][:n]
    progress['tokens']['version'] = TOKENS_VERSION
    if not todo:
        progress['tokens']['complete'] = True
        write_atomic(out / 'progress.json', progress)
        print('token corpus complete: nothing to do')
        return []
    lex = {}
    for c in progress['lexicon']['chunks']:
        lex.update(load_json(out / 'lex' / f'{c}.json', {}))
    resolve = resolver(lex)
    verses = {b['id']: b['v'] for b in books}
    by_source = {}
    for c in todo:
        by_source.setdefault(token_source(c.split('.')[0]), []).append(c)
    results = {}
    for src, chaps in by_source.items():
        results.update(parse_step_words(fetch(src), chaps))
    stats = {}
    for c in todo:
        osis, ch = c.split('.')
        vs = results.get(c, {})
        if not vs:
            raise ValueError(f'{c}: no words found in {token_source(osis)}')
        words = unresolved = 0
        for v, toks in vs.items():
            for t in toks:
                words += 1
                key = resolve(t['s']) if t['s'] else None
                if t['s'] and key is None:
                    unresolved += 1
                if key:
                    t['s'] = key
                else:
                    t['x'] = 1  # no local lexicon entry: the site shows "pending" instead of a link
        stats[c] = {'words': words, 'unresolved': unresolved,
                    'extra_verses': sorted(int(v) for v in vs if int(v) > verses[osis][int(ch) - 1])}
    for c in todo:
        osis, ch = c.split('.')
        write_atomic(out / 'tokens' / osis / f'{ch}.json', results[c])
    done.update(stats)
    progress['tokens']['complete'] = len(done) >= progress['tokens']['queue_total']
    write_atomic(out / 'progress.json', progress)
    print(f'imported {len(todo)} chapters ({len(stale)} re-imported): {", ".join(todo)} ({len(done)}/{progress["tokens"]["queue_total"]})')
    return todo


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--batch', type=int, metavar='N', help='add tokens for the next N queued chapters')
    args = ap.parse_args(argv)
    if args.batch is not None:
        if args.batch < 1:
            ap.error('--batch must be positive')
        run_batch(args.batch)
        return
    p = build_base()
    print(f"base: {p['base']} xref: {p['xref']} lexicon: G{p['lexicon']['greek']} H{p['lexicon']['hebrew']}")
    missing = [c for c in SEED if c not in p['tokens']['chapters']]
    if missing:
        run_batch(len(missing))


if __name__ == '__main__':
    main()
