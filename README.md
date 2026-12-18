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

## Tests

```
python3 -m unittest discover -s tests -v
node --test
```

## Local preview

Serve the directory with any static file server, e.g. `python3 -m http.server 8765`, and open
http://127.0.0.1:8765/.
