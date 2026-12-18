# Verse Study

A static, verse-by-verse Bible study site: parallel KJV/ASV text, context, OpenBible.info cross references,
and Greek/Hebrew words (STEP Bible TAGNT/TAHOT) whose hover/focus preview links to a local lexicon page
(STEP Bible TBESG/TBESH). Plain HTML/CSS/JS, no framework, no backend, no tracking.

Links are hash routes, so it works under any subpath (e.g. GitHub Pages `/verse-study/`):
`#/John.16.13`, `#/lex/G4151G`, `#/about`.

## Data

```
python3 scripts/import_data.py            # base text, cross refs, lexicons, seed chapters (John 16, Genesis 1)
python3 scripts/import_data.py --batch 5  # add original-language words for the next 5 queued chapters
```

Downloads are pinned to upstream commits, cached in `.cache/` (git-ignored) and verified against
`scripts/sources.lock.json`. Output files are written atomically and `data/progress.json` (the
machine-readable checkpoint) last, so a failed run keeps the last good data. The base text, cross references
and lexicons are complete; original-language words are added chapter by chapter (John first, then the rest
of the NT, then the OT) by `.github/workflows/enrich.yml`, which runs daily, tests, commits only real changes,
deploys, and stops on its own once all 1189 chapters are imported.

Sources and licenses: [NOTICES.md](NOTICES.md).

### Context passage (Berean Standard Bible)

```
python3 scripts/import_context.py         # all 66 books into data/context/
```

The Context panel shows the previous, current and next verse as flowing Berean Standard Bible prose with
section headings. Each English word or phrase previews the Hebrew/Greek word the BSB publisher aligned it to.
The data comes from the BSB-publishing/bsb2usfm v5.24 release (`BSB_int_usj.zip` for the English-to-original
alignment, `BSB_full_strongs_usj.zip` for Strong's numbers), pinned by URL and SHA-256 in
`scripts/import_context.py`. It is separate from `sources.lock.json` and the daily STEP queue.
Strong's numbers are paired by position only where both files give the same English spans and verse text.
They then link to the local STEP lexicon entry: the only one for that number, or else the one STEP tags for the
same original word in the same verse (if STEP is not unambiguous, all entries are listed). Untranslated original
words are listed per verse. Words the translators supplied, and English the publisher left unaligned, say so
instead of guessing.

### More parallel translations

```
python3 scripts/import_parallel.py                 # downloads into .cache/parallel/ if needed
python3 scripts/import_parallel.py --cache-dir DIR  # or reads pre-downloaded <CODE>.json / <CODE>-README.md from DIR
```

Parallel Verses shows KJV and ASV, then the Berean Standard Bible (from the Context data, no extra copy), the New
Heart English Bible, Webster's Bible Translation, Young's Literal Translation and Rotherham's Emphasised Bible
(public-domain JSON from scrollmapper/bible_databases). Every file is pinned by URL and SHA-256 in
`scripts/parallel.sources.json` and refused if it differs. Books are matched by name, not position; verses are
placed at the site's KJV numbering, and verses an edition lacks are shown as absent, never filled in.
Coverage per edition is in `data/parallel/index.json` and on the About page.

## Tests

```
python3 -m unittest discover -s tests -v
node --test
```

## Local preview

Serve the directory with any static file server, e.g. `python3 -m http.server 8765`, and open
http://127.0.0.1:8765/.
