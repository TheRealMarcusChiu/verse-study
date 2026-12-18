#!/usr/bin/env python3
"""Additional parallel translations -> data/parallel/. Python stdlib only.

  python3 scripts/import_parallel.py [--cache-dir DIR]

Every edition's JSON and README are pinned by URL and SHA-256 in scripts/parallel.sources.json. A file is taken
from --cache-dir if it is there, else from .cache/parallel/ (downloaded when missing), and refused unless it
matches the pin; nothing is ever re-pinned from a download. Source books are matched to the site's 66 books by
name, never by position: unknown or duplicate books, duplicate verses and inconsistent chapter fields stop the
import, and recognised deuterocanonical books are skipped and listed. Verses outside the KJV numbering the site
uses are not shown and are listed in data/parallel/index.json, as are the KJV verses an edition lacks.
Output: one compact JSON file per book with all editions, then index.json last.
"""
import argparse, hashlib, json, os, re
from pathlib import Path
from import_data import BOOKS, DATA, ROOT, download, load_json, write_atomic

MANIFEST = ROOT / 'scripts' / 'parallel.sources.json'
CACHE = ROOT / '.cache' / 'parallel'
OUT = DATA / 'parallel'

ROMAN = {'i': '1', 'ii': '2', 'iii': '3', 'iv': '4', 'first': '1', 'second': '2', 'third': '3'}


def norm(name):
    """'I Samuel' / '1 Samuel' / '1Sam' -> '1samuel' / '1sam'."""
    w = re.sub(r'[^a-z0-9]+', ' ', name.lower()).split()
    if w and w[0] in ROMAN:
        w[0] = ROMAN[w[0]]
    return ''.join(w)


NAMES = {**{o.lower(): o for o, _, _ in BOOKS}, **{norm(n): o for o, n, _ in BOOKS},
         'psalm': 'Ps', 'songofsongs': 'Song', 'canticles': 'Song', 'revelationofjohn': 'Rev',
         'therevelation': 'Rev', 'actsoftheapostles': 'Acts'}
DEUTERO = {norm(n) for n in [
    'Tobit', 'Judith', 'Wisdom', 'Wisdom of Solomon', 'Sirach', 'Ecclesiasticus', 'Baruch', 'Letter of Jeremiah',
    'Epistle of Jeremiah', 'I Maccabees', 'II Maccabees', 'III Maccabees', 'IV Maccabees', 'I Esdras', 'II Esdras',
    'Prayer of Manasseh', 'Prayer of Manasses', 'Additions to Esther', 'Esther (Greek)', 'Additions to Daniel',
    'Prayer of Azariah', 'Song of the Three Young Men', 'Song of Three Children', 'Susanna', 'Bel and the Dragon',
    'Psalm 151', 'Psalms of Solomon', 'Odes', 'Laodiceans']}
TAG_RE = re.compile(r'</?[A-Za-z][^>]*>')
GLUE_RE = re.compile(r'[a-z][A-Z][a-z]')  # e.g. "beginningGod": counted and reported, not fixed


def asset(ed, kind, cache_dir=None):
    pin = ed[kind]
    name = ed['code'] + ('.json' if kind == 'json' else '-README.md')
    given = Path(cache_dir) / name if cache_dir else None
    path = given if given and given.exists() else CACHE / name
    cached = path.exists()
    if cached:
        data = path.read_bytes()
    else:
        print(f'download {pin["url"]}', flush=True)
        data = download(pin['url'])
    if hashlib.sha256(data).hexdigest() != pin['sha256']:
        raise SystemExit(f'{ed["code"]} {kind}: {path if cached else pin["url"]} does not match the sha256 pinned in '
                         f'{MANIFEST.name}; refusing to import')
    if not cached:
        CACHE.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + '.tmp')
        tmp.write_bytes(data)
        os.replace(tmp, path)
    return data


def parse_edition(src, books):
    """scrollmapper {books:[{name, chapters:[{chapter, verses:[{verse, chapter, text}]}]}]} ->
    ({osis: [[text]]} on the site's KJV verse grid ('' = absent), {osis: {chapter: verse-0 title}}, stats)."""
    grid = {b['id']: b['v'] for b in books}
    out = {o: [[''] * n for n in vs] for o, vs in grid.items()}
    titles, seen, refs, skipped, outside, unknown, glued = {}, set(), set(), [], [], [], []
    for book in src['books']:
        key = norm(book['name'])
        if key in DEUTERO:
            skipped.append(book['name'])
            continue
        o = NAMES.get(key)
        if o is None or o not in grid:
            unknown.append(book['name'])
            continue
        if o in seen:
            raise ValueError(f'duplicate book {book["name"]!r} ({o})')
        seen.add(o)
        for ch in book['chapters']:
            c = ch['chapter']
            for v in ch['verses']:
                n, text = v['verse'], v['text'].strip()
                if type(c) is not int or type(n) is not int or v.get('chapter', c) != c:
                    raise ValueError(f'{o} {c}: bad chapter/verse fields {str(v)[:120]}')
                ref = f'{o}.{c}.{n}'
                if ref in refs:
                    raise ValueError(f'duplicate verse {ref}')
                refs.add(ref)
                if TAG_RE.search(text):
                    raise ValueError(f'{ref}: markup in text {text[:80]!r}')
                if GLUE_RE.search(text):
                    glued.append(ref)
                if not 0 < c <= len(grid[o]) or not 0 <= n <= grid[o][c - 1]:
                    outside.append(ref)
                elif n == 0:  # Psalm superscription numbered as verse 0: shown before verse 1
                    if text:
                        titles.setdefault(o, {})[str(c)] = text
                else:
                    out[o][c - 1][n - 1] = text
    if unknown:
        raise ValueError(f'unknown book names: {unknown}')
    if seen != set(grid):
        raise ValueError(f'books missing from source: {sorted(set(grid) - seen)}')
    missing = [f'{o}.{c}.{n}' for o, chs in out.items() for c, vs in enumerate(chs, 1) for n, t in enumerate(vs, 1) if not t]
    stats = {'verses': sum(sum(vs) for vs in grid.values()) - len(missing), 'missing': missing, 'outside': outside, 'skipped_books': skipped,
             'titles': sum(len(t) for t in titles.values()), 'glued': len(glued), 'glued_examples': glued[:10]}
    return out, titles, stats


def build(cache_dir=None, out=OUT):
    man = load_json(MANIFEST, None)
    books = load_json(DATA / 'books.json', None)
    if man is None or books is None:
        raise SystemExit('missing scripts/parallel.sources.json or data/books.json')
    eds, index = {}, []
    for ed in man['editions']:
        for kind in ('json', 'readme'):
            if f'/{man["rev"]}/' not in ed[kind]['url']:
                raise SystemExit(f'{ed["code"]} {kind}: URL is not pinned to revision {man["rev"]}')
        readme = asset(ed, 'readme', cache_dir).decode('utf-8-sig')
        if 'public domain' not in readme.lower():
            raise SystemExit(f'{ed["code"]}: edition README does not state Public Domain; refusing to import')
        text, titles, stats = parse_edition(json.loads(asset(ed, 'json', cache_dir).decode('utf-8-sig')), books)
        eds[ed['code']] = (text, titles)
        index.append({'code': ed['code'], 'name': ed['name'], 'license': ed['license'], 'readme': ed['readme']['url'],
                      'url': ed['json']['url'], 'sha256': ed['json']['sha256'], **stats})
        print(f'{ed["code"]}: {stats["verses"]} verses, {len(stats["missing"])} missing, {len(stats["outside"])} outside '
              f'KJV numbering, {stats["titles"]} verse-0 titles, {stats["glued"]} with joined words, skipped {stats["skipped_books"]}', flush=True)
    # all parsed: now write (each file atomic; index last)
    for b in books:
        o = b['id']
        write_atomic(out / f'{o}.json', {code: {'v': t[o], **({'t': ti[o]} if o in ti else {})} for code, (t, ti) in eds.items()})
    write_atomic(out / 'index.json', {'repo': man['repo'], 'rev': man['rev'], 'editions': index})
    return index


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--cache-dir', help='directory holding pre-downloaded <CODE>.json and <CODE>-README.md files')
    build(ap.parse_args(argv).cache_dir)


if __name__ == '__main__':
    main()
