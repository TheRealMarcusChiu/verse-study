import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync, existsSync } from 'node:fs';

const read = p => readFileSync(new URL(`../${p}`, import.meta.url), 'utf8');
const books = JSON.parse(read('data/books.json'));
const index = JSON.parse(read('data/context/index.json'));
const chap = (b, c) => JSON.parse(read(`data/context/${b}/${c}.json`));

test('context data covers every chapter the app can request; missing verses are recorded, not invented', () => {
  for (const b of books) b.v.forEach((n, i) => {
    const c = i + 1, data = chap(b.id, c), gaps = index.versification[`${b.id}.${c}`]?.missing || [];
    for (let v = 1; v <= n; v++) assert.ok(data[v] || gaps.includes(v), `${b.id}.${c}.${v}`);
  });
  assert.ok(chap('Gen', 1)['1'] && chap('Rev', 22)['21'], 'first and last verses');
});

test('John 16:12-14 is flowing BSB prose with its section heading in chapter 16', () => {
  const j = chap('John', 16), prose = v => j[v].s.map(s => typeof s === 'string' ? s : s.e).join('');
  assert.equal(prose(14), 'He will glorify Me by taking from what is Mine and disclosing it to you.');
  assert.deepEqual(j[5].h, ['The Promise of the Holy Spirit']);
  const spirit = j[13].s.find(s => s.e === 'Spirit');
  assert.equal(spirit.o, 'Πνεῦμα');
  assert.equal(spirit.s, 'G4151');
  assert.equal(spirit.k, 'G4151G', 'occurrence-specific local definition');
  assert.ok(j[13].x.includes('G3756'), 'οὐ without English of its own is kept for the verse');
});

test('preview never inserts a null/undefined child (replaceChildren stringifies them)', () => {
  const js = read('app.js');
  for (const [, args] of js.matchAll(/replaceChildren\(([^;]*)\);/g))
    assert.ok(!/\.\.\.kids(?!\.filter)/.test(args), `unfiltered spread: ${args}`);
  assert.match(js, /pop\.replaceChildren\(\.\.\.kids\.filter\(Boolean\)\)/);
});

test('context words are their own control, separate from the original-word .tok links', () => {
  const js = read('app.js');
  assert.match(js, /class: s\.a \? 'cw add' : s\.o \? 'cw' : 'cw un', tabindex: '0', role: 'button'/);
  assert.equal((js.match(/closest\('\.tok'\)/g) || []).length, 3, 'existing .tok hover/focus handlers unchanged');
  assert.doesNotMatch(js, /'tok cw'|'cw tok'/);
  assert.match(js, /getJSON\(`data\/context\/\$\{k\}\.json`\)/);
  assert.match(js, /if \(my !== seq\) return;\n    const items/, 'stale responses are dropped');
});

test('the private publisher cache is not part of the site', () => {
  assert.match(read('.gitignore'), /^\.cache\/$/m);
  assert.ok(!existsSync(new URL('../data/context/BSB_int_usj.zip', import.meta.url)));
});
