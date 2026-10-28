# Songbook preservation

- This is book data, not website code. Do not change or deploy OpenPsalm here.
- Preserve `original/` byte for byte; its PDF digest is in `metadata/book.json`.
- Keep one ordered native AVIF per reading view in `pages/`. IDs and source
  mappings live in `metadata/pages.json`; song numbers are not page numbers.
- Track the PDF, final AVIFs, required donor sources and reproducible recipe in
  Git. Keep generated PNGs, extraction caches and experiments out of commits.
- Never invent missing notation or lyrics. Record exact source regions for
  repairs; retain partial-fragment and source-wear limitations.
- Preserve the University credit and staff/source acknowledgments.
- Original rights: U.S. public domain from January 1, 2027; see `LICENSE.md`
  for the Public Domain Mark scope. Contributor-owned restoration work is CC0.
- After processing changes, regenerate and compare RGB fingerprints, inspect
  affected musical content, run `python -m unittest discover -s tests`, and
  verify final files with `python scripts/restore.py --verify`.
