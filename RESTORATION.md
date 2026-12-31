# Reproducing the restored pages

The source PDF assembles the University scans in reading order, preserving the
embedded JPEG streams without recompression. It is the preservation reference.
At the owner's request, four additional spreads received November 3, 2026,
were inserted into that PDF. The current PDF has 47 captures; the supplied
[four-spread attachment](restoration/sources/M2198.S53_S58_1931_additional_pages.pdf)
is retained byte for byte. [source-assembly.json](metadata/source-assembly.json)
records the prior PDF's Git commit and digest, insertion order and all 47 native
JPEG digests. All 43 earlier scan streams and all 84 earlier restored RGB
fingerprints and AVIF bytes are unchanged; later sequential filenames move to
make room for the eight added reading views. Stable page IDs remain unchanged.

| Added PDF page | Current source capture | Reading views | Printed songs |
| --- | --- | --- | --- |
| 1 | 14 | 26–27 | 24, Consider Him (continues above 25); 25, Follow On |
| 2 | 20 | 38–39 | 38, You Can’t Do Wrong and Get By; 39, Because He Loved Me So |
| 3 | 26 | 50–51 | 50, Worthy Art Thou; 51, In the Service of My King |
| 4 | 33 | 64–65 | 64, Someone Still Cares; 65, By and By |

Each added native image is rotated 90 degrees clockwise before cropping.
Coordinates in the recipe refer to that upright 2200 × 1700 image. All 76
staff bands were checked against source overlays. Binding wear, the crease
through No. 64's refrain and worn printing remain; no donor repairs were made
to these eight views.

This extraction recipe
expects one embedded JPEG per PDF view; other PDF layouts need an adapted
extraction step. The AVIF pages are
reading derivatives made from its embedded scan images using recorded crops,
paper cleanup, staff-based geometry correction and localized source-pixel
repairs. [restoration/recipe.json.gz](restoration/recipe.json.gz) records the
parameters; [metadata/donors.json](metadata/donors.json) identifies borrowed
regions and their historical sources.

Reading views 4 and 5 contain *Wonderful Jesus* (No. 2) and *I Will Trade
the Old Cross For a Crown* (No. 3), from PDF capture 3. Reading view 6 begins
*Sing to Me of Heaven* (No. 4); view 7 contains its conclusion and
*Hold to the Saviour’s Hand* (No. 5), from PDF capture 4. The latter capture's
native image is turned 90 degrees clockwise before applying the recorded crops;
crop and geometry coordinates refer to that upright image. The supplied
[single-spread PDF](restoration/sources/M2198.S53_S58_1931_Page4-5.pdf) is also
retained byte for byte.

The [supporting capture](restoration/sources/crs-overlapping-leaves.jpg) retains
overlapping leaves and the exposed lower fragments of *Are You Washed in the
Blood* and *I’ll Be Satisfied*, including partial verses along the torn edges.
Its native JPEG is preserved without recompression; source regions and the
reviewed selection recipes remain in the metadata and recipe's `supporting_views`.
It is separate from the 92 reading views. The lower fragments are partial
because other leaves cover them; covered or missing passages are not recreated.
The OpenPsalm maintainer identifies *Are You Washed in the Blood* as an unnumbered
bonus song placed before *Watching You* and the numbered songs.
*I’ll Be Satisfied* differs from the complete *I’ll Be Satisfied Then*, No. 16,
elsewhere in the book.

The *Wonderful Jesus* reading view (view 4) uses locally matching
musical regions and the words “hold His” from *The Blessed Way* (1925),
corroborated by earlier printings. Its
different D.S./Fine instructions are excluded. *The Lord’s Supper* uses its own
preceding clef/key and a small matching region from the Daily hymnbook to
recover concealed bass material. Original visible noteheads remain intact.
No notation or lyrics are generated. Source abrasion, worn printing and some
binding-related losses remain; the restored images are documented composites.

Use Python 3.11 or newer (tested with 3.14.4). Install the Python dependencies
and provide Poppler’s `pdfimages` plus ImageMagick’s `magick` with AVIF encoding
support:

```bash
python -m pip install -r requirements.txt
pdfimages -v
magick -list format
```

The recorded encoder environment is ImageMagick 7.1.2-18 with libheif 1.21.2.
Reproduction also depends on the Python package versions in `requirements.txt`.

To reproduce the November source-PDF insertion separately, use `qpdf` and
the recorded predecessor from this repository's Git history:

```bash
mkdir -p .build
git show 935aad3b5c0b7f56aecf5bc264b41e63dde17983:original/M2198.S53_S58_1931.pdf > .build/source-before-november.pdf
qpdf .build/source-before-november.pdf --stream-data=preserve --object-streams=preserve --pages \
  . 1-13 restoration/sources/M2198.S53_S58_1931_additional_pages.pdf 1 \
  . 14-18 restoration/sources/M2198.S53_S58_1931_additional_pages.pdf 2 \
  . 19-23 restoration/sources/M2198.S53_S58_1931_additional_pages.pdf 3 \
  . 24-29 restoration/sources/M2198.S53_S58_1931_additional_pages.pdf 4 \
  . 30-43 -- .build/reassembled-source.pdf
```

The page order and embedded JPEG digests are the assembly invariants; PDF
wrapper bytes can depend on the qpdf version. The distributed PDF's exact
digest is recorded separately in `book.json` and `source-assembly.json`.

Run commands from the repository root:

```bash
# Verify the distributed files against their recorded checksums.
python scripts/restore.py --verify

# Reconstruct lossless PNG masters under .build/masters/.
python scripts/restore.py --restore-only

# Reconstruct and encode AVIF pages under .build/pages/.
python scripts/restore.py

# Process selected reading-view numbers or choose an output directory.
python scripts/restore.py --only 4 6 7 26 27 38 39 50 51 64 65 72
python scripts/restore.py --output /tmp/restored-pages

python -m unittest discover -s tests
```

The runner verifies source inputs and reconstructed RGB fingerprints. The
recorded geometry makes image reconstruction reproducible; different codec
versions can produce different AVIF bytes. The distributed file hashes remain
the reference for verifying this release.

AVIF encoding uses **speed 0**, the encoder’s maximum-effort setting, at native
restored dimensions. Ordinary views use quality 35; views from PDF captures
1, 2, 29, 46 and 47 use quality 45 for fine markings and text. Gray images use
monochrome encoding; color images use 4:2:0 chroma. These lossy settings balance
detail and file size based on visual comparisons; they do not promise the
mathematically smallest possible files or replace the preserved PDF.
