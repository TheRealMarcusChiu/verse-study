import { test } from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';

const read = p => readFileSync(new URL(`../${p}`, import.meta.url), 'utf8');

test('index.html links the relative SVG favicon', () => {
  assert.ok(read('index.html').includes('<link rel="icon" href="./favicon.svg" type="image/svg+xml" sizes="any">'));
});

test('favicon.svg is a self-contained SVG with a title', () => {
  const svg = read('favicon.svg');
  assert.match(svg, /^<svg xmlns="http:\/\/www\.w3\.org\/2000\/svg"/);
  assert.match(svg, /<title>[^<]+<\/title>/);
  assert.match(svg, /<\/svg>\s*$/);
  assert.doesNotMatch(svg, /href=|url\(|@import|<script/i);
});

test('Pages build packages favicon.svg but no private files', () => {
  const copies = read('.github/workflows/pages.yml').split('\n')
    .filter(l => /^\s*cp\s/.test(l)).join(' ').split(/\s+/);
  assert.ok(copies.includes('favicon.svg'));
  for (const p of ['scripts', 'tests', 'cache', 'source', '.github', '.'])
    assert.ok(!copies.includes(p), p);
});
