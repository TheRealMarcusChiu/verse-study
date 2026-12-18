import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';

const require = createRequire(import.meta.url);
const read = p => readFileSync(new URL(`../${p}`, import.meta.url), 'utf8');
const { parseRef, neighbor, xrefLabel } = require('../app.js');
const books = JSON.parse(read('data/books.json'));
const progress = JSON.parse(read('data/progress.json'));
const at = (r) => r.error || `${r.b.id}.${r.c}.${r.v}`;

test('parseRef accepts common reference spellings', () => {
  for (const s of ['John 16:13', 'john 16 13', 'Jn 16:13', 'John.16.13', '  JOHN16:13 ', 'jhn 16.13'])
    assert.equal(at(parseRef(s, books)), 'John.16.13', s);
  assert.equal(at(parseRef('1 John 1:1', books)), '1John.1.1');
  assert.equal(at(parseRef('1Cor 13', books)), '1Cor.13.1');
  assert.equal(at(parseRef('Song of Solomon 2:1', books)), 'Song.2.1');
  assert.equal(at(parseRef('Psalm 23:1', books)), 'Ps.23.1');
  assert.equal(at(parseRef('Gen 1', books)), 'Gen.1.1');
});

test('parseRef rejects malformed, unknown, ambiguous and out-of-range input', () => {
  for (const s of ['', '16:13', 'John', 'Foo 1:1', 'jo 1:1', 'John 22:1', 'John 0:1', 'John 16:34', 'Gen 1:1-3', '<img src=x onerror=alert(1)> 1'])
    assert.ok(parseRef(s, books).error, s);
});

test('prev/next cross chapter and book boundaries and stop at the ends', () => {
  const r = s => parseRef(s, books);
  assert.equal(neighbor(books, r('Gen 1:1'), -1), null);
  assert.equal(neighbor(books, r('Rev 22:21'), 1), null);
  assert.equal(at(neighbor(books, r('John 16:33'), 1)), 'John.17.1');
  assert.equal(at(neighbor(books, r('John 17:1'), -1)), 'John.16.33');
  assert.equal(at(neighbor(books, r('Mal 4:6'), 1)), 'Matt.1.1');
  assert.equal(at(neighbor(books, r('Matt 1:1'), -1)), 'Mal.4.6');
});

test('cross-reference labels resolve to internal routes', () => {
  assert.equal(xrefLabel('John.1.1-John.1.3', books).text, 'John 1:1–3');
  assert.equal(xrefLabel('Gen.1.1-Gen.2.3', books).text, 'Genesis 1:1–2:3');
  assert.equal(xrefLabel('Ps.23.1', books).text, 'Psalms 23:1');
  assert.equal(xrefLabel('Foo.1.1', books), null);
  const john = JSON.parse(read('data/xref/John.json'));
  for (const [key, refs] of Object.entries(john))
    for (const [s] of refs) assert.ok(xrefLabel(s, books), `${key} -> ${s}`);
  assert.ok(john['16:13'].length > 0);
});

test('index.html: language, viewport, labelled controls, relative (subpath-safe) URLs', () => {
  const html = read('index.html');
  assert.match(html, /<html lang="en">/);
  assert.match(html, /name="viewport"/);
  assert.match(html, /<label for="q">/);
  assert.equal((html.match(/<select /g) || []).length, (html.match(/<label>[^<]*<select /g) || []).length);
  for (const [, url] of html.matchAll(/(?:href|src)="([^"]*)"/g))
    assert.ok(!/^(\/|https?:)/.test(url), `absolute URL breaks subpath hosting: ${url}`);
  assert.match(html, /<main id="main"/);
});

test('header stacks chooser, search, then brand; verse jump links all have targets', () => {
  const html = read('index.html');
  assert.ok(html.indexOf('class="pick"') < html.indexOf('id="go"') && html.indexOf('id="go"') < html.indexOf('class="brand"'));
  const js = read('app.js');
  const ids = ['kjv', 'asv', ...[...js.matchAll(/sec\('(\w+)'/g)].map(m => m[1])];
  assert.match(js, /id: tr\.toLowerCase\(\)/);
  const jumps = [...js.matchAll(/href: '#(\w+)'/g)].map(m => m[1]);
  assert.equal(jumps.length, 6);
  for (const id of jumps) assert.ok(ids.includes(id), id);
});

test('blue text meets WCAG AA 4.5:1 on every light background it sits on', () => {
  const css = read('style.css');
  const lum = hex => {
    const c = hex.match(/\w\w/g).map(x => parseInt(x, 16) / 255).map(v => v <= 0.03928 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4);
    return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2];
  };
  const ratio = (a, b) => (Math.max(lum(a), lum(b)) + 0.05) / (Math.min(lum(a), lum(b)) + 0.05);
  assert.doesNotMatch(css, /[^-]color: #008ae6/i, 'bright brand blue is for backgrounds/borders only');
  const blues = new Set([...css.matchAll(/[^-]color: (#0066aa)/gi)].map(m => m[1]));
  assert.ok(blues.size === 1);
  for (const bg of ['ffffff', 'd9eefc', 'f4f4f4', 'eeeeee', 'f2f8fd'])
    assert.ok(ratio('0066aa', bg) >= 4.5, `#0066aa on #${bg}: ${ratio('0066aa', bg).toFixed(2)}`);
});

test('app.js never inserts HTML and only fetches relative data paths', () => {
  const js = read('app.js');
  assert.doesNotMatch(js, /innerHTML|outerHTML|insertAdjacentHTML|document\.write|eval\(/);
  for (const [, p] of js.matchAll(/getJSON\(`?'?([^`'),]+)/g)) assert.ok(p.startsWith('data/'), p);
  assert.doesNotMatch(js, /fetch\(['"`]\//);
});

test('every lexicon chunk the app may request exists', () => {
  for (const c of progress.lexicon.chunks) assert.ok(read(`data/lex/${c}.json`).length > 2, c);
});

test('pages deploy publishes only site assets, data and notices', () => {
  const yml = read('.github/workflows/pages.yml');
  assert.match(yml, /cp -r index\.html style\.css app\.js \.nojekyll data NOTICES\.md LICENSE _site\//);
  assert.match(yml, /path: _site/);
  const enrich = read('.github/workflows/enrich.yml');
  assert.match(enrich, /concurrency:\s*\n\s*group: enrich/);
  assert.match(enrich, /git diff --cached --quiet/);
  assert.doesNotMatch(enrich, /--force|-f origin/);
  assert.match(enrich, /uses: \.\/\.github\/workflows\/pages\.yml/);
});
