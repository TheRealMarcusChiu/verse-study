import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createRequire } from 'node:module';
import { readFileSync } from 'node:fs';

const require = createRequire(import.meta.url);
const read = p => readFileSync(new URL(`../${p}`, import.meta.url), 'utf8');
const { VERSIONS } = require('../app.js');
const manifest = JSON.parse(read('scripts/parallel.sources.json'));

test('seven parallel rows: KJV, ASV, BSB from Context, then every pinned edition in manifest order', () => {
  assert.deepEqual(VERSIONS.map(([c]) => c), ['BSB', ...manifest.editions.map(e => e.code)]);
  assert.equal(VERSIONS.length + 2, 7);
  const js = read('app.js');
  assert.match(js, /\['KJV', 'King James Version'\], \['ASV', 'American Standard Version'\]/);
});

test('row anchors are unique and never collide with section anchors', () => {
  const js = read('app.js');
  const sections = [...js.matchAll(/sec\('(\w+)'/g)].map(m => m[1]);
  const rows = ['kjv', 'asv', ...VERSIONS.map(([c]) => c.toLowerCase())];
  const all = [...rows, ...sections, 'main', 'pop', 'book', 'chap', 'verse', 'q', 'go', 'qerr'];
  assert.equal(new Set(all).size, all.length);
});

test('parallel data for the default verse is on the KJV grid for every edition', () => {
  const books = JSON.parse(read('data/books.json'));
  const john = JSON.parse(read('data/parallel/John.json'));
  const b = books.find(x => x.id === 'John');
  for (const e of manifest.editions) {
    assert.deepEqual(john[e.code].v.map(c => c.length), b.v, e.code);
    assert.ok(john[e.code].v[15][12].length > 20, e.code);
  }
  const ctx = JSON.parse(read('data/context/John/16.json'));
  assert.ok(ctx['13'].s.length > 0, 'BSB row reuses the Context chapter');
});

test('added rows load lazily from local data and handle stale pages and failures', () => {
  const js = read('app.js');
  assert.match(js, /getJSON\(`data\/parallel\/\$\{r\.b\.id\}\.json`\)/);
  assert.match(js, /if \(my === seq\) rows\[i\]\.replaceWith/);
  assert.match(js, /could not be loaded .* Reload to try again/);
  assert.match(js, /is not in the \$\{VERSIONS\[i\]\[1\]\} source text/);
});

test('empty KJV/ASV verses say so explicitly instead of a blank or em dash', () => {
  const js = read('app.js');
  const rows = js.slice(js.indexOf("const parallel = sec('parallel'"), js.indexOf("const context = sec('context'"));
  assert.ok(rows.includes("['KJV', 'King James Version']"), 'parallel-row region found');
  assert.doesNotMatch(rows, /verse\(tr, r\.c, r\.v\) \|\| |'—'/);  // only the parallel rows; source-word fallbacks elsewhere are fine
  assert.match(js, /verse\(tr, r\.c, r\.v\) \? el\('p', null, verse\(tr, r\.c, r\.v\)\) : el\('p', \{ class: 'note' \}, `This verse is not in the \$\{name\} source text\.`\)/);
  const rom = JSON.parse(read('data/text/Rom.json'));
  assert.equal(rom.ASV[15][23], '', 'Romans 16:24 is absent from the ASV source, so the absence note is exercised');
  assert.ok(rom.KJV[15][23].length > 0);
});
