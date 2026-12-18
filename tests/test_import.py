import json, sys, tempfile, unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / 'scripts'))
import import_data as imp  # noqa: E402

TAGNT = '\n'.join([
    'TAGNT header text',
    '# Jhn.16.13\tὅταν',
    'Word & Type\tGreek\tEnglish translation\tdStrongs = Grammar\tDictionary form =  Gloss\teditions',
    'Jhn.16.13#01=NKO\tὅταν (hotan)\tWhen\tG3752=CONJ\tὅταν=when\tNA28+TR',
    'Jhn.16.13#02=k\tἂν (an)\tmaybe\tG0302=PRT\tἄν=maybe\tTR',
    'Jhn.16.14[16.13]#01=NKO\tκέκριται.¶ (kekritai)\thas been judged\tG9999=V-RPI-3S\tx=y\tNA28',
    'Mat.1.1#01=NKO\tΒίβλος (Biblos)\t[The] book\tG0976=N-NSF\tβίβλος=book\tNA28',
])
TAHOT = '\n'.join([
    'Eng (Heb) Ref & Type\tHebrew\tTransliteration\tTranslation\tdStrongs\tGrammar',
    'Gen.1.1#01=L\tבְּ/רֵאשִׁ֖ית\tbe./re.Shit\tin/ beginning\tH9003/{H7225G}\tHR/Ncfsa',
    'Gen.1.1#02=L\tבָּרָ֣א\tba.Ra\'\the created\tH1254A\tHVqp3ms',
])


def fixture_books():
    return [{'id': o, 'name': n, 'nt': i >= imp.NT_START, 'v': [13] * (16 if o == 'John' else 1)}
            for i, (o, n, _) in enumerate(imp.BOOKS)]


def make_out(tmp, done=None):
    out = Path(tmp)
    books = fixture_books()
    imp.write_atomic(out / 'books.json', books)
    imp.write_atomic(out / 'lex' / 'G37.json', {'G3752': {'l': 'ὅταν', 't': 'hotan', 'g': 'when', 'm': 'G:Conj', 'd': 'whenever'}})
    imp.write_atomic(out / 'lex' / 'G03.json', {'G0302': {'l': 'ἄν', 't': 'an', 'g': 'ever', 'm': 'G:Prt', 'd': ''}})
    imp.write_atomic(out / 'lex' / 'H72.json', {'H7225G': {'l': 'רֵאשִׁית', 't': 'reshit', 'g': 'beginning', 'm': 'H:N', 'd': ''}})
    imp.write_atomic(out / 'progress.json', {
        'lexicon': {'chunks': ['G03', 'G37', 'H72']},
        'tokens': {'chapters': done or {}, 'queue_total': len(imp.full_queue(books)), 'version': imp.TOKENS_VERSION}})
    return out


def fake_fetch(key):
    return TAGNT if key.startswith('tagnt') else TAHOT


class ParserTests(unittest.TestCase):
    def test_parse_ref(self):
        self.assertEqual(imp.parse_ref('John.16.13'), ('John', 16, 13))
        self.assertEqual(imp.parse_ref('1John.1.1'), ('1John', 1, 1))
        for bad in ['John 16:13', 'Foo.1.1', 'John.x.1', '', 'John.16']:
            with self.assertRaises(ValueError, msg=bad):
                imp.parse_ref(bad)

    def test_xrefs_drop_invalid_and_nonpositive(self):
        kjv = {b: [] for b in imp.OSIS}
        kjv['John'] = [['a'] * 3]
        kjv['Gen'] = [['a'] * 2]
        text = 'From Verse\tTo Verse\tVotes\n' + '\n'.join([
            'John.1.1\tGen.1.1-Gen.1.2\t5', 'John.1.1\tGen.1.2\t9', 'John.1.1\tGen.1.1\t-3',
            'John.1.1\tGen.9.9\t4', 'Nope.1.1\tGen.1.1\t4', 'John.1.2\tbroken', 'John.1.3\tGen.1.1\tx'])
        out, stats = imp.parse_xrefs(text, kjv)
        self.assertEqual(out['John'], {'1:1': [['Gen.1.2', 9], ['Gen.1.1-Gen.1.2', 5]]})
        self.assertEqual(stats, {'kept': 2, 'nonpositive': 1, 'invalid': 4})

    def test_clean_strips_markup(self):
        self.assertEqual(imp.clean('<b>λόγος</b>,<BR />word &amp; <script>x</script>'), 'λόγος,\nword & x')

    def test_lexicon_and_resolver(self):
        lex = imp.parse_lexicon('\n'.join([
            'eStrong\tdStrong\tuStrong\tGreek\tTranslit\tMorph\tGloss\tMeaning',
            'G0001\tG0001G =\tG0001G\tα\tAlpha\tG:N-LI\tAlpha\t<b>Α</b> letter',
            'G0001\tG0001H =\tG0001H\tἆ\ta\tG:INJ\tah!\tinterj.',
            'G0002\tG0002 = the Greek of\tH0175\tἈαρών\tAarōn\tN:N-M-P\tAaron\tname',
            'G0003\tbad\tx\ty\tz\tm\tg\td',
            'short\trow']))
        self.assertEqual(sorted(lex), ['G0001G', 'G0001H', 'G0002'])
        self.assertEqual(lex['G0001G']['d'], 'Α letter')
        resolve = imp.resolver(lex)
        self.assertEqual(resolve('G0002'), 'G0002')
        self.assertIsNone(resolve('G0001'))  # ambiguous: two senses, never guessed
        self.assertEqual(resolve('G0002G'), 'G0002')  # single sense for the base number
        self.assertIsNone(resolve('G9999'))

    def test_step_words_greek(self):
        out = imp.parse_step_words(TAGNT, ['John.16'])
        words = out['John.16']['13']
        self.assertEqual([w['w'] for w in words], ['ὅταν', 'ἂν', 'κέκριται.'])  # [16.13] KJV versification wins; ¶ stripped
        self.assertEqual(words[0], {'w': 'ὅταν', 't': 'hotan', 'g': 'When', 's': 'G3752', 'm': 'CONJ', 'e': 'NKO'})
        self.assertEqual(words[1]['e'], 'k')
        self.assertNotIn('Matt.1', out)

    def test_step_words_hebrew_root_and_prefix(self):
        w = imp.parse_step_words(TAHOT, ['Gen.1'])['Gen.1']['1']
        self.assertEqual(w[0], {'w': 'בְּרֵאשִׁ֖ית', 't': 'be.re.Shit', 'g': 'in beginning', 's': 'H7225G', 'o': ['H9003'], 'm': 'HR/Ncfsa'})
        self.assertEqual(w[1]['s'], 'H1254A')

    def test_step_words_malformed(self):
        with self.assertRaisesRegex(ValueError, 'unknown STEPBible book'):
            imp.parse_step_words(TAGNT + '\nXyz.1.1#01=NKO\ta (a)\tb\tG0001=X\tx\ty', ['John.16'])
        with self.assertRaisesRegex(ValueError, 'unrecognised'):
            imp.parse_step_words(TAGNT + '\nJhn.1.1<x>#01=NKO\ta (a)\tb\tG0001=X\tx\ty', ['John.16'])
        with self.assertRaisesRegex(ValueError, 'before header'):
            imp.parse_step_words(TAGNT.split('\n', 3)[3], ['John.16'])


class BatchTests(unittest.TestCase):
    def test_batch_writes_flags_and_is_deterministic(self):
        with tempfile.TemporaryDirectory() as a, tempfile.TemporaryDirectory() as b, \
                mock.patch.object(imp, 'fetch', fake_fetch):
            self.assertEqual(imp.run_batch(1, make_out(a)), ['John.16'])
            imp.run_batch(1, make_out(b))
            for rel in ['tokens/John/16.json', 'progress.json']:
                self.assertEqual((Path(a) / rel).read_bytes(), (Path(b) / rel).read_bytes())
            toks = json.loads((Path(a) / 'tokens/John/16.json').read_text())['13']
            self.assertEqual([t.get('x') for t in toks], [None, None, 1])  # G9999 has no lexicon entry
            self.assertEqual(toks[1]['s'], 'G0302')
            p = json.loads((Path(a) / 'progress.json').read_text())
            self.assertEqual(p['tokens']['chapters']['John.16'], {'words': 3, 'unresolved': 1, 'extra_verses': []})

            before = (Path(a) / 'tokens/John/16.json').stat().st_mtime_ns
            self.assertEqual(imp.run_batch(1, Path(a)), ['Gen.1'])  # done chapters are not redone
            self.assertEqual((Path(a) / 'tokens/John/16.json').stat().st_mtime_ns, before)
            self.assertTrue((Path(a) / 'tokens/Gen/1.json').exists())

    def test_failed_fetch_keeps_last_good_data(self):
        with tempfile.TemporaryDirectory() as t:
            out = make_out(t)
            before = (out / 'progress.json').read_bytes()
            with mock.patch.object(imp, 'fetch', side_effect=OSError('network down')):
                with self.assertRaises(OSError):
                    imp.run_batch(5, out)
            self.assertEqual((out / 'progress.json').read_bytes(), before)
            self.assertFalse((out / 'tokens').exists())

    def test_missing_chapter_in_source_fails_without_writing(self):
        with tempfile.TemporaryDirectory() as t, mock.patch.object(imp, 'fetch', lambda k: TAGNT):
            out = make_out(t)
            before = (out / 'progress.json').read_bytes()
            with self.assertRaisesRegex(ValueError, 'Gen.1: no words'):
                imp.run_batch(2, out)
            self.assertEqual((out / 'progress.json').read_bytes(), before)
            self.assertFalse((out / 'tokens').exists())

    def test_complete_corpus_stops(self):
        with tempfile.TemporaryDirectory() as t:
            done = {c: {} for c in imp.full_queue(fixture_books())}
            out = make_out(t, done)
            with mock.patch.object(imp, 'fetch', side_effect=AssertionError('must not download')):
                self.assertEqual(imp.run_batch(5, out), [])
            self.assertTrue(json.loads((out / 'progress.json').read_text())['tokens']['complete'])

    def test_lock_mismatch_refuses(self):
        with tempfile.TemporaryDirectory() as t:
            cache, lock = Path(t) / 'c', Path(t) / 'lock.json'
            cache.mkdir()
            (cache / 'kjv.txt').write_text('changed')
            lock.write_text(json.dumps({'kjv': {'url': imp.SOURCES['kjv'], 'sha256': '0' * 64, 'bytes': 1}}))
            with mock.patch.object(imp, 'CACHE', cache), mock.patch.object(imp, 'LOCK', lock):
                with self.assertRaises(SystemExit):
                    imp.fetch('kjv')


DATA = ROOT / 'data'


class ShippedDataTests(unittest.TestCase):
    """Full-corpus joins over the committed data/ directory."""

    @classmethod
    def setUpClass(cls):
        cls.books = json.loads((DATA / 'books.json').read_text())
        cls.progress = json.loads((DATA / 'progress.json').read_text())
        cls.verses = {b['id']: b['v'] for b in cls.books}
        cls.lex = {}
        for c in cls.progress['lexicon']['chunks']:
            cls.lex.update(json.loads((DATA / 'lex' / f'{c}.json').read_text()))

    def exists(self, ref):
        b, c, v = imp.parse_ref(ref)
        return c <= len(self.verses[b]) and v <= self.verses[b][c - 1]

    def test_base_text_complete(self):
        self.assertEqual([b['id'] for b in self.books], imp.OSIS)
        self.assertEqual((self.progress['base']['chapters'], self.progress['base']['verses']), (1189, 31102))
        for b in self.books:
            text = json.loads((DATA / 'text' / f"{b['id']}.json").read_text())
            self.assertEqual([len(c) for c in text['KJV']], b['v'], b['id'])
            self.assertTrue(all(all(v for v in c) for c in text['KJV']), b['id'])
        john = json.loads((DATA / 'text' / 'John.json').read_text())
        self.assertTrue(john['KJV'][15][12].startswith('Howbeit when he, the Spirit of truth, is come'))

    def test_all_cross_references_resolve(self):
        total = 0
        for b in self.books:
            for key, refs in json.loads((DATA / 'xref' / f"{b['id']}.json").read_text()).items():
                c, v = map(int, key.split(':'))
                self.assertLessEqual(v, self.verses[b['id']][c - 1])
                for target, votes in refs:
                    self.assertGreater(votes, 0)
                    for end in target.split('-'):
                        self.assertTrue(self.exists(end), target)
                    total += 1
        self.assertEqual(total, self.progress['xref']['kept'])

    def test_lexicon_chunks_match_files(self):
        self.assertEqual(sorted(p.stem for p in (DATA / 'lex').glob('*.json')), self.progress['lexicon']['chunks'])
        for k, e in self.lex.items():
            self.assertRegex(k, imp.KEY_RE)
            self.assertTrue(e['g'] or e['d'], f'{k} {e}')  # a few source rows lack a lemma (e.g. G2199H); the UI labels that
            self.assertNotRegex(e['d'], r'<[a-zA-Z/]')

    def test_tokens_join_lexicon(self):
        done = self.progress['tokens']['chapters']
        self.assertEqual(self.progress['tokens']['version'], imp.TOKENS_VERSION)
        files = {f'{p.parent.name}.{p.stem}' for p in (DATA / 'tokens').glob('*/*.json')}
        self.assertEqual(files, set(done))
        for chap, stats in done.items():
            book, c = chap.split('.')
            toks = json.loads((DATA / 'tokens' / book / f'{c}.json').read_text())
            unresolved = 0
            for v, words in toks.items():
                self.assertTrue(0 <= int(v) <= self.verses[book][int(c) - 1] or int(v) in stats['extra_verses'], chap)
                for t in words:
                    self.assertTrue(t['w'], chap)
                    if t.get('x'):
                        unresolved += bool(t['s'])
                    else:
                        self.assertIn(t['s'], self.lex, f'{chap}:{v}')
            self.assertEqual(unresolved, stats['unresolved'], chap)
        print(f"\n  tokens: {len(done)} chapters, {sum(s['words'] for s in done.values())} words, "
              f"{sum(s['unresolved'] for s in done.values())} without a lexicon entry", file=sys.stderr)

    def test_john_16_13_greek(self):
        words = json.loads((DATA / 'tokens/John/16.json').read_text())['13']
        self.assertEqual(len(words), 29)
        self.assertEqual(words[0]['w'], 'ὅταν')
        self.assertEqual([w['s'] for w in words[4:6]], ['G3588', 'G4151G'])  # τὸ πνεῦμα
        self.assertTrue(all(w['s'] in self.lex and not w.get('x') for w in words))
        self.assertEqual(self.lex['G4151G']['l'], 'πνεῦμα')

    def test_genesis_1_1_hebrew(self):
        words = json.loads((DATA / 'tokens/Gen/1.json').read_text())['1']
        self.assertEqual(len(words), 7)
        self.assertEqual(words[0]['s'], 'H7225G')
        self.assertEqual(words[0]['o'], ['H9003'])
        self.assertTrue(all(w['s'] in self.lex for w in words))


if __name__ == '__main__':
    unittest.main()
