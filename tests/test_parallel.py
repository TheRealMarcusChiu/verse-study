import hashlib, json, random, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import import_parallel as par  # noqa: E402

OUT = ROOT / 'data' / 'parallel'
BOOKS = json.loads((ROOT / 'data' / 'books.json').read_text('utf-8'))
MAN = json.loads(par.MANIFEST.read_text('utf-8'))
PRIVATE = Path('/root/.hermes/tasks/verse-study/parallel/source-cache')
CACHES = [d for d in (PRIVATE, par.CACHE) if all((d / f'{e["code"]}.json').exists() for e in MAN['editions'])]

# two-book grid keeps synthetic sources small: Gen 2 chapters (3, 2 verses), Ps 1 chapter (2 verses)
GRID = [{'id': 'Gen', 'v': [3, 2]}, {'id': 'Ps', 'v': [2]}]


def src(*books):
    return {'books': [{'name': n, 'chapters': [{'chapter': c, 'verses': [{'verse': v, 'chapter': c, 'text': t} for v, t in vs]}
                                               for c, vs in chs]} for n, chs in books]}


GEN = ('Genesis', [(1, [(1, 'a'), (2, 'b'), (3, 'c')]), (2, [(1, 'd'), (2, 'e')])])
PS = ('Psalms', [(1, [(0, 'title'), (1, 'x'), (2, 'y')])])


class BookMap(unittest.TestCase):
    def test_canonical_and_variant_names(self):
        for name, osis in [('Genesis', 'Gen'), ('I Samuel', '1Sam'), ('1 Samuel', '1Sam'), ('III John', '3John'),
                           ('Psalm', 'Ps'), ('Psalms', 'Ps'), ('Song of Songs', 'Song'), ('Song of Solomon', 'Song'),
                           ('Revelation of John', 'Rev'), ('Revelation', 'Rev'), ('Phlm', 'Phlm')]:
            self.assertEqual(par.NAMES.get(par.norm(name)), osis, name)
        self.assertEqual(len(set(par.NAMES.values())), 66)

    def test_order_independent(self):
        a = par.parse_edition(src(GEN, PS), GRID)
        self.assertEqual(a, par.parse_edition(src(PS, GEN), GRID))
        self.assertEqual(a[0]['Gen'], [['a', 'b', 'c'], ['d', 'e']])

    def test_unknown_duplicate_and_missing_books_fail(self):
        for bad in [src(GEN, PS, ('Gospel of Thomas', [])), src(GEN, PS, ('Genesis', [])), src(GEN)]:
            with self.assertRaises(ValueError):
                par.parse_edition(bad, GRID)

    def test_deuterocanon_skipped_and_listed(self):
        _, _, st = par.parse_edition(src(GEN, ('Tobit', [(1, [(1, 'z')])]), PS), GRID)
        self.assertEqual(st['skipped_books'], ['Tobit'])


class Verses(unittest.TestCase):
    def test_missing_outside_and_title(self):
        gen = ('Genesis', [(1, [(1, 'a'), (3, 'c'), (4, 'extra')]), (2, [(1, 'd'), (2, '  ')]), (3, [(1, 'far')])])
        text, titles, st = par.parse_edition(src(gen, PS), GRID)
        self.assertEqual(text['Gen'], [['a', '', 'c'], ['d', '']])
        self.assertEqual(st['missing'], ['Gen.1.2', 'Gen.2.2'])
        self.assertEqual(st['outside'], ['Gen.1.4', 'Gen.3.1'])
        self.assertEqual(titles, {'Ps': {'1': 'title'}})
        self.assertEqual(st['verses'], 5)

    def test_duplicate_verse_bad_fields_and_markup_fail(self):
        dup = ('Genesis', [(1, [(1, 'a'), (1, 'again')]), (2, [])])
        tag = ('Genesis', [(1, [(1, '<i>a</i>')]), (2, [])])
        for bad in [src(dup, PS), src(tag, PS)]:
            with self.assertRaises(ValueError):
                par.parse_edition(bad, GRID)
        s = src(GEN, PS)
        s['books'][0]['chapters'][0]['verses'][0]['chapter'] = 2
        with self.assertRaises(ValueError):
            par.parse_edition(s, GRID)

    def test_joined_words_counted_not_changed(self):
        gen = ('Genesis', [(1, [(1, 'In the beginningGod created')]), (2, [])])
        text, _, st = par.parse_edition(src(gen, PS), GRID)
        self.assertEqual((st['glued'], text['Gen'][0][0]), (1, 'In the beginningGod created'))


class Pins(unittest.TestCase):
    def test_manifest_hard_pins_every_asset(self):
        codes = [e['code'] for e in MAN['editions']]
        self.assertEqual(codes, ['NHEB', 'Webster', 'YLT', 'Rotherham'])
        for e in MAN['editions']:
            for kind in ('json', 'readme'):
                self.assertRegex(e[kind]['sha256'], r'^[0-9a-f]{64}$')
                self.assertIn(f'/{MAN["rev"]}/sources/en/{e["code"]}/', e[kind]['url'])

    def test_checksum_mismatch_refused_and_never_cached(self):
        ed = {'code': 'X', 'json': {'url': 'https://example.invalid/X.json', 'sha256': hashlib.sha256(b'good').hexdigest()}}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(par, 'CACHE', Path(d) / 'cache'):
            given = Path(d) / 'given'
            given.mkdir()
            (given / 'X.json').write_bytes(b'tampered')
            with self.assertRaises(SystemExit):
                par.asset(ed, 'json', given)
            with mock.patch.object(par, 'download', return_value=b'tampered'), self.assertRaises(SystemExit):
                par.asset(ed, 'json')
            self.assertFalse((Path(d) / 'cache' / 'X.json').exists())
            with mock.patch.object(par, 'download', return_value=b'good'):
                self.assertEqual(par.asset(ed, 'json'), b'good')
            self.assertEqual((Path(d) / 'cache' / 'X.json').read_bytes(), b'good')
            (given / 'X.json').write_bytes(b'good')
            with mock.patch.object(par, 'download', side_effect=AssertionError('no download when cached')):
                self.assertEqual(par.asset(ed, 'json', given), b'good')


class Generated(unittest.TestCase):
    def test_every_book_on_kjv_grid(self):
        index = json.loads((OUT / 'index.json').read_text('utf-8'))
        codes = [e['code'] for e in MAN['editions']]
        self.assertEqual([e['code'] for e in index['editions']], codes)
        for b in BOOKS:
            d = json.loads((OUT / f'{b["id"]}.json').read_text('utf-8'))
            self.assertEqual(sorted(d), sorted(codes), b['id'])
            for code in codes:
                self.assertEqual([len(c) for c in d[code]['v']], b['v'], f'{code} {b["id"]}')
        total = sum(sum(b['v']) for b in BOOKS)
        for e in index['editions']:
            self.assertEqual(e['verses'] + len(e['missing']), total, e['code'])
            self.assertGreater(e['verses'], total * 0.99, e['code'])
        john = json.loads((OUT / 'John.json').read_text('utf-8'))
        for code in codes:
            self.assertIn('Spirit', john[code]['v'][15][12], code)

    def test_missing_verses_are_really_empty(self):
        index = json.loads((OUT / 'index.json').read_text('utf-8'))
        for e in index['editions']:
            for ref in e['missing'][:50]:
                o, c, v = ref.split('.')
                d = json.loads((OUT / f'{o}.json').read_text('utf-8'))
                self.assertEqual(d[e['code']]['v'][int(c) - 1][int(v) - 1], '', ref)

    @unittest.skipUnless(CACHES, 'pinned source files not cached')
    def test_rebuild_is_byte_identical(self):
        with tempfile.TemporaryDirectory() as d:
            par.build(CACHES[0], Path(d))
            for p in sorted(OUT.iterdir()):
                self.assertEqual((Path(d) / p.name).read_bytes(), p.read_bytes(), p.name)
            self.assertEqual(sorted(x.name for x in Path(d).iterdir()), sorted(x.name for x in OUT.iterdir()))

    @unittest.skipUnless(CACHES, 'pinned source files not cached')
    def test_sample_verses_match_raw_source(self):
        rng = random.Random(1)
        for e in MAN['editions']:
            raw = json.loads((CACHES[0] / f'{e["code"]}.json').read_text('utf-8-sig'))
            for book in rng.sample(raw['books'], 5):
                o = par.NAMES.get(par.norm(book['name']))
                if o is None:
                    continue
                d = json.loads((OUT / f'{o}.json').read_text('utf-8'))[e['code']]['v']
                ch = rng.choice(book['chapters'])
                for v in ch['verses']:
                    c, n = ch['chapter'], v['verse']
                    if 0 < c <= len(d) and 0 < n <= len(d[c - 1]):
                        self.assertEqual(d[c - 1][n - 1], v['text'].strip(), f'{e["code"]} {o}.{c}.{n}')


if __name__ == '__main__':
    unittest.main()
