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
- Original rights: U.S. public domain from January 1, 2027. Contributor-owned
  restoration work is CC0; see `LICENSE.md` for the separate scopes.
- After processing changes, regenerate and compare RGB fingerprints, inspect
  affected musical content, run `python -m unittest discover -s tests`, and
  verify final files with `python scripts/restore.py --verify`.

# Keep the repository simple

- Work directly on `main`. Do not create extra branches, tags or GitHub Releases
  for this book; ordinary commits record its history.
- Keep preservation data and reviewed indexes. Generated reader bundles are
  OpenPsalm integration work, not a release process for this repository.

# Future GitHub Pages request — January 1, 2027

- The owner plans to request the page on January 1, 2027. Keep GitHub Pages
  disabled until that request; do not schedule automatic publication.
- When requested, build a small static project page in `docs/` on `main` and
  use that directory for GitHub Pages. This project summary is allowed here;
  OpenPsalm website changes remain separate. No framework or release workflow
  is needed.
- Reuse the concise project description in README.md: the 1931 songbook, the
  preserved original scan, 84 restored reading views and the limits of repairs.
- Make the main link “Read the story on OpenPsalm”, pointing to
  `https://openpsalm.com/blog/20270101-church-and-revival-songs`.
  The owner expects that article to become available January 1, 2027; check
  the link when building the page.
- Retain the University and Casiday Long credit, link the full acknowledgments
  and license, and provide a secondary link to the repository/source PDF.
  Keep the public explanation short and leave technical details in this repo.
