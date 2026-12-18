import json, re, sys, tempfile, unicodedata, unittest, zipfile
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import import_context as ctx  # noqa: E402

OUT = ROOT / 'data' / 'context'


def usj(*content):
    return {'type': 'USJ', 'content': [{'type': 'book', 'code': 'GEN', 'content': []}, {'type': 'chapter', 'number': '1'}, *content]}


def para(*content, marker='p'):
    return {'type': 'para', 'marker': marker, 'content': list(content)}


def v(n):
    return {'type': 'verse', 'marker': 'v', 'number': str(n)}


def rb(e, o):
    return {'type': 'char', 'marker': 'rb', 'gloss': o, 'content': [e]}


def w(e, s):
    return {'type': 'char', 'marker': 'w', 'strong': s, 'content': [e]}


def nfc(s):  # accent order differs between keyboards
    return unicodedata.normalize('NFC', s)


def text(segs):
    return ''.join(s if isinstance(s, str) else s['e'] for s in segs)


def load(osis, ch):
    return json.loads((OUT / osis / f'{ch}.json').read_text('utf-8'))


def find(segs, e, nth=0):
    return [s for s in segs if isinstance(s, dict) and s['e'] == e][nth]


def lex_entry(key):
    return json.loads((ROOT / 'data' / 'lex' / f'{key[:3]}.json').read_text('utf-8')).get(key)


class Parse(unittest.TestCase):
    def test_headings_notes_breaks_and_supplied(self):
        book = ctx.parse_book(usj(
            para('Section', marker='s1'),
            para(' ', v(1), rb('In', 'Ἐν'), ' ', {'type': 'char', 'marker': 'add', 'content': ['the']}, ' ', rb('beginning', 'ἀρχῇ'),
                 {'type': 'note', 'marker': 'f', 'content': ['not prose']}, ','),
            para(rb('was', 'ἦν'), '.', marker='q1'),
            para('(John 1:1)', marker='r'),
        ), 'rb')
        verse = book[1][1]
        self.assertEqual(verse['h'], ['Section'])
        self.assertNotIn(0, book[1], 'a heading or leading space must not create a verse 0')
        self.assertEqual(ctx.prose(verse['s']), 'Inthebeginning,was.')
        out = ctx.build_chapter('John', 1, book[1], {}, lambda k: None, self.stats())
        self.assertEqual(text(out['1']['s']), 'In the beginning, was.')
        self.assertEqual(find(out['1']['s'], 'the'), {'e': 'the', 'a': 1})
        self.assertEqual(find(out['1']['s'], 'In'), {'e': 'In', 'o': 'Ἐν'})

    def test_unknown_markup_fails_loudly(self):
        with self.assertRaises(ValueError):
            ctx.parse_book(usj(para(' ', v(1), {'type': 'char', 'marker': 'zzz', 'content': ['x']})), 'rb')
        with self.assertRaises(ValueError):
            ctx.parse_book(usj(para(' ', v(1), v(1))), 'rb')

    @staticmethod
    def stats():
        return {'verses': 0, 'aligned': 0, 'supplied': 0, 'unaligned': 0, 'strong': 0, 'lex': 0, 'lex_step': 0,
                'placeholders': 0, 'unpaired': [], 'partial': [], 'odd_strong': set()}


class Pairing(unittest.TestCase):
    def build(self, int_content, str_content, lex=None, verse=False):
        iv = ctx.parse_book(usj(para(' ', v(1), *int_content)), 'rb')[1]
        sv = ctx.parse_book(usj(para(' ', v(1), *str_content)), 'w')[1]
        stats = Parse.stats()
        resolve = ctx.resolver(lex or {})
        out = ctx.build_chapter('Gen', 1, iv, sv, resolve, stats)['1']
        return (out if verse else out['s']), stats

    def test_placeholder_strongs_are_kept_per_verse_not_attached(self):
        verse, stats = self.build(
            [rb('He will not speak', 'λαλήσει')],
            [w('-', 'G1565'), ' ', w('vvv', 'G3756'), ' ', w('He will not speak', 'G2980'), ' ', w('-', 'G1565')], verse=True)
        self.assertEqual(verse['x'], ['G1565', 'G3756'])
        self.assertEqual(find(verse['s'], 'He will not speak'), {'e': 'He will not speak', 'o': 'λαλήσει', 's': 'G2980'})
        self.assertEqual(stats['placeholders'], 2)

    def test_punctuation_only_supplied_is_prose(self):
        segs, _ = self.build([{'type': 'char', 'marker': 'add', 'content': ['“']}, rb('I', 'ἐγώ')], [])
        self.assertEqual(segs[0], '“')

    def test_placeholders_brackets_and_reorder_marks_are_explicit(self):
        segs, stats = self.build(
            [rb('God', 'אֱלֹהִים'), ' ', rb('saw', 'וַיַּרְא'), ' ', {'type': 'char', 'marker': 'add', 'content': ['it was']}, ' ', rb('good', 'טוֹב'), '.'],
            [w('God', 'H430'), ' ', w('-', 'H853'), ' ', w('vvv', 'H3808'), ' ', w('saw', 'H7200'), '. . . [', w('it was', 'H2896'), '] ', w('good', 'H2896'), '.'],
            {'H0430G': {}, 'H7200': {}})
        self.assertEqual(find(segs, 'God'), {'e': 'God', 'o': 'אֱלֹהִים', 's': 'H0430', 'k': 'H0430G'})
        self.assertEqual(find(segs, 'saw')['s'], 'H7200')
        self.assertEqual(find(segs, 'good')['s'], 'H2896')
        self.assertNotIn('k', find(segs, 'good'), 'no local entry: no link, never a guess')
        self.assertEqual(find(segs, 'it was'), {'e': 'it was', 'a': 1}, 'bracketed Strong’s tag is not attached to supplied words')
        self.assertEqual(stats['unpaired'] + stats['partial'], [])

    def test_repeated_words_keep_their_own_occurrence(self):
        segs, _ = self.build(
            [rb('the', 'τὸν'), ' ', rb('world', 'κόσμον'), ' ', rb('and', 'καὶ'), ' ', rb('the', 'τὸ'), ' ', rb('world', 'κόσμου')],
            [w('the', 'G3588'), ' ', w('world', 'G2889'), ' ', w('and', 'G2532'), ' ', w('the', 'G3588'), ' ', w('world', 'G2889')])
        self.assertEqual([(s['o'], s['s']) for s in segs if isinstance(s, dict)],
                         [('τὸν', 'G3588'), ('κόσμον', 'G2889'), ('καὶ', 'G2532'), ('τὸ', 'G3588'), ('κόσμου', 'G2889')])

    def test_differing_middle_stays_unpaired(self):
        segs, stats = self.build(
            [rb('A', 'α'), ' ', rb('B', 'β'), ' ', rb('C', 'γ'), ' ', rb('D', 'δ')],
            [w('A', 'G1'), ' ', w('B C', 'G2'), ' ', w('D', 'G4')])
        self.assertEqual(stats['partial'], ['Gen.1.1'])
        self.assertEqual([s.get('s') for s in segs if isinstance(s, dict)], ['G0001', None, None, 'G0004'])
        self.assertEqual([s['o'] for s in segs if isinstance(s, dict)], ['α', 'β', 'γ', 'δ'], 'originals always come from int')

    def test_prose_difference_pairs_nothing(self):
        segs, stats = self.build([rb('A', 'α'), ' ', rb('B', 'β'), '.'], [w('A', 'G1'), ' ', w('B', 'G2'), '!'])
        self.assertEqual(stats['unpaired'], ['Gen.1.1'])
        self.assertFalse(any('s' in s for s in segs if isinstance(s, dict)))

    def test_unaligned_prose_is_marked_not_mapped(self):
        segs, stats = self.build([rb('you will', 'ἐρωτήσετε'), ' ask ', rb('Me', 'ἐμὲ')], [])
        self.assertEqual(find(segs, ' ask '), {'e': ' ask ', 'u': 1})
        self.assertEqual(stats['unaligned'], 1)


class StepKeys(unittest.TestCase):
    """Several local entries for one Strong's number: the same-verse STEP word with the identical original form decides."""
    lex = {'G4151G': {}, 'G4151H': {}, 'G2316G': {}, 'G2316H': {}}

    def run_keys(self, segs, toks):
        files = {('John', 16): {'13': {'s': segs}}}
        stats = Parse.stats()
        ctx.step_keys(files, {'John.16': {'13': toks}}, ctx.resolver(self.lex), stats)
        return segs, stats

    def test_identical_form_and_base_gives_occurrence_key(self):
        segs, stats = self.run_keys([{'e': 'Spirit', 'o': 'Πνεῦμα', 's': 'G4151'}, ','],
                                    [{'w': 'πνεῦμα,', 's': 'G4151G'}, {'w': 'ἀληθείας', 's': 'G0225'}])
        self.assertEqual(segs[0]['k'], 'G4151G')
        self.assertEqual(stats['lex_step'], 1)

    def test_conflicting_or_missing_step_words_give_no_key(self):
        segs, _ = self.run_keys([{'e': 'God', 'o': 'θεός', 's': 'G2316'}, {'e': 'Spirit', 'o': 'πνεῦμα', 's': 'G4151'}],
                                [{'w': 'θεός', 's': 'G2316G'}, {'w': 'θεός', 's': 'G2316H'}, {'w': 'πνοή', 's': 'G4151G'}])
        self.assertNotIn('k', segs[0], 'two STEP senses for the same form: never pick one')
        self.assertNotIn('k', segs[1], 'different original form: no join')

    def test_existing_unique_key_and_unpaired_spans_untouched(self):
        segs, stats = self.run_keys([{'e': 'x', 'o': 'πνεῦμα', 's': 'G4151', 'k': 'G4151H'}, {'e': 'y', 'o': 'πνεῦμα'}],
                                    [{'w': 'πνεῦμα', 's': 'G4151G'}])
        self.assertEqual(segs[0]['k'], 'G4151H')
        self.assertNotIn('k', segs[1])
        self.assertEqual(stats['lex_step'], 0)


class Assets(unittest.TestCase):
    def test_hash_mismatch_refuses(self):
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / 'BSB_int_usj.zip').write_bytes(b'tampered')
            with mock.patch.object(ctx, 'CACHE', Path(tmp)), self.assertRaises(SystemExit):
                ctx.asset('int')

    def test_zip_needs_all_66_books(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'x.zip'
            with zipfile.ZipFile(p, 'w') as z:
                z.writestr('01GEN.usj', json.dumps(usj()))
            with self.assertRaisesRegex(ValueError, 'expected 66 books'):
                ctx.read_zip(p.read_bytes())


class Corpus(unittest.TestCase):
    index = json.loads((OUT / 'index.json').read_text('utf-8'))
    books = json.loads((ROOT / 'data' / 'books.json').read_text('utf-8'))

    def test_index_provenance_and_coverage(self):
        i = self.index
        self.assertEqual((i['books'], i['chapters']), (66, 1189))
        self.assertEqual({k: (v['url'], v['sha256']) for k, v in i['assets'].items()},
                         {k: (ctx.BASE_URL + n, s) for k, (n, s) in ctx.ASSETS.items()})
        self.assertIn('public domain', i['license'])
        self.assertGreater(i['aligned'], 380000)
        self.assertGreater(i['strong'] / i['aligned'], 0.9)
        for b in self.books:
            for c in range(1, len(b['v']) + 1):
                self.assertTrue((OUT / b['id'] / f'{c}.json').exists(), f'{b["id"]}.{c}')

    def test_john_16_13_spirit_is_pneuma(self):
        ch = load('John', 16)
        self.assertEqual(text(ch['13']['s']), 'However, when the Spirit of truth comes, He will guide you into all truth. For He will not '
                         'speak on His own, but He will speak what He hears, and He will declare to you what is to come.')
        spirit = find(ch['13']['s'], 'Spirit')
        self.assertEqual((spirit['o'], spirit['s']), ('Πνεῦμα', 'G4151'))
        local = sorted(k for k in json.loads((ROOT / 'data' / 'lex' / 'G41.json').read_text('utf-8')) if k[:5] == 'G4151')
        self.assertIn('G4151G', local)
        self.assertGreater(len(local), 1, 'G4151 has several local senses, so the key must come from the occurrence')
        self.assertEqual(lex_entry('G4151G')['l'], 'πνεῦμα')
        self.assertEqual(spirit['k'], 'G4151G')
        step = json.loads((ROOT / 'data' / 'tokens' / 'John' / '16.json').read_text('utf-8'))['13']
        self.assertEqual([t['s'] for t in step if ctx.norm_word(t['w']) == ctx.norm_word('πνεῦμα')], ['G4151G'], 'STEP tags this occurrence G4151G')
        self.assertIn('G3756', ch['13']['x'], 'οὐ (vvv) kept as an untranslated word of the verse')
        self.assertEqual(text(ch['31']['s']), '“ Do you finally believe?” Jesus replied.')  # source spacing kept as is
        self.assertEqual(ch['1']['s'][0], '“')
        self.assertEqual(find(ch['13']['s'], 'truth')['o'], 'ἀληθείᾳ')
        self.assertEqual(find(ch['13']['s'], 'of truth')['o'], 'ἀληθείας')
        self.assertEqual([find(ch['13']['s'], 'He will speak')['o'], find(ch['13']['s'], 'He will not speak')['o']], ['λαλήσει', 'λαλήσει'])
        self.assertEqual(ch['5']['h'], ['The Promise of the Holy Spirit'])
        self.assertEqual(find(ch['12']['s'], 'to hear it'), {'e': 'to hear it', 'a': 1})

    def test_genesis_1_1_hebrew(self):
        ch = load('Gen', 1)
        self.assertEqual(text(ch['1']['s']), 'In the beginning God created the heavens and the earth.')
        self.assertEqual(ch['1']['h'], ['The Creation'])
        self.assertEqual({k: nfc(find(ch['1']['s'], k)['o']) for k in ('In the beginning', 'God')},
                         {'In the beginning': nfc('בְּרֵאשִׁ֖ית'), 'God': nfc('אֱלֹהִ֑ים')})
        self.assertEqual([find(ch['1']['s'], k)['s'] for k in ('In the beginning', 'God', 'created')], ['H7225', 'H0430', 'H1254'])
        self.assertEqual(find(ch['1']['s'], 'God')['k'], 'H0430G')
        self.assertEqual(ch['1']['x'], ['H0853'], 'the first אֵת has no English of its own')

    def test_first_and_last_verses(self):
        self.assertTrue(load('Gen', 1)['1']['s'])
        self.assertTrue(text(load('Rev', 22)['21']['s']).startswith('The grace of the Lord Jesus'))

    def test_every_segment_is_well_formed(self):
        keys = set()
        for f in (ROOT / 'data' / 'lex').glob('*.json'):
            keys.update(json.loads(f.read_text('utf-8')))
        by_base = {}
        for k in keys:
            by_base.setdefault(k[:5], []).append(k)
        for f in OUT.glob('*/*.json'):
            for vn, verse in json.loads(f.read_text('utf-8')).items():
                for s in verse['s']:
                    if isinstance(s, str):
                        self.assertFalse(re.search(r'[^\W\d_]', s), f'{f}:{vn} unmarked English {s!r}')
                        continue
                    self.assertTrue(s['e'].strip(), f'{f}:{vn}')
                    self.assertEqual(sum(k in s for k in ('o', 'a', 'u')), 1, f'{f}:{vn} {s}')
                    if 's' in s:
                        self.assertIn('o', s)
                        self.assertRegex(s['s'], r'^[GH]\d{4}$')
                    if 'k' in s:
                        self.assertIn(s['k'], keys)
                        self.assertEqual(s['k'][:5], s['s'])
                    elif 's' in s:  # no link only when the local lexicon has no entry or several for that number
                        self.assertNotEqual(len(by_base.get(s['s'], [])), 1, f'{f}:{vn} {s}')


@unittest.skipUnless((ctx.CACHE / ctx.ASSETS['int'][0]).exists(), 'pinned BSB assets not cached; run scripts/import_context.py')
class SourceEquality(unittest.TestCase):
    """Re-derive every verse straight from the cached publisher files, independently of the importer's walker."""

    @staticmethod
    def walk(nodes, out, state, marker):
        """Collect per verse the ordered stream: plain strings and (english, gloss-or-strong) spans."""
        for n in nodes:
            if isinstance(n, str):
                if state['v']:
                    out[state['v']].append(n)
                continue
            t, m = n.get('type'), n.get('marker')
            if t == 'chapter':
                state['c'], state['v'] = int(n['number']), None
            elif t == 'verse':
                state['v'] = (state['c'], int(n['number']))
                out[state['v']] = []
            elif t == 'para' and m not in ctx.HEADINGS | ctx.SKIP_PARAS:
                if state['v']:
                    out[state['v']].append(' ')
                SourceEquality.walk(n.get('content', []), out, state, marker)
            elif t == 'char' and m == marker:
                out[state['v']].append((''.join(n['content']), n.get('gloss') or n.get('strong')))
            elif t == 'char':
                SourceEquality.walk(n.get('content', []), out, state, marker)

    def source(self, key, marker):
        books = ctx.read_zip(ctx.asset(key))
        out = {}
        for code, osis in zip(ctx.USFM, ctx.OSIS):
            out[osis] = {}
            self.walk(books[code]['content'], out[osis], {'c': None, 'v': None}, marker)
        return out

    @staticmethod
    def strongs(stream):
        """(english, Strong's) of real (non-placeholder, non-[bracketed]) spans in source order, zero-padded."""
        out, inside = [], False
        for x in stream:
            if isinstance(x, str):
                for c in x:
                    inside = c == '[' or (inside and c != ']')
            elif x[0] not in ('-', 'vvv') and not inside:
                out.append((x[0], f'{x[1][0]}{int(x[1][1:]):04d}'))
        return out

    def test_prose_originals_and_strongs_match_source(self):
        int_src, str_src = self.source('int', 'rb'), self.source('strongs', 'w')
        skip = set(Corpus.index['unpaired']) | set(Corpus.index['partial'])
        verses = paired = 0
        for f in OUT.glob('*/*.json'):
            osis, ch = f.parent.name, int(f.stem)
            for vn, verse in json.loads(f.read_text('utf-8')).items():
                verses += 1
                if vn == '0':  # text before verse 1 (none in v5.24); covered by the parser unit test
                    continue
                ref, src = f'{osis}.{ch}.{vn}', int_src[osis][(ch, int(vn))]
                flat = ''.join(x if isinstance(x, str) else x[0] for x in src)
                self.assertEqual(text(verse['s']), ' '.join(flat.split()), f'{ref} prose (exact, whitespace runs collapsed)')
                mine = [s for s in verse['s'] if isinstance(s, dict) and 'o' in s]
                self.assertEqual([(' '.join(s['e'].split()), s['o']) for s in mine],
                                 [(' '.join(x[0].split()), x[1]) for x in src if not isinstance(x, str) and x[1]], f'{ref} originals')
                theirs = self.strongs(str_src[osis].get((ch, int(vn)), []))
                if ref not in skip and mine and [s['e'] for s in mine] == [e for e, _ in theirs]:
                    # identical span streams: every aligned span carries exactly the Strong's at its own position
                    self.assertEqual([s['s'] for s in mine], [s for _, s in theirs], f'{ref} Strong’s')
                    paired += 1
        self.assertEqual(verses, Corpus.index['verses'])
        self.assertGreater(paired, 25000)


if __name__ == '__main__':
    unittest.main()
