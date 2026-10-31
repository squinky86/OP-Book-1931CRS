# Reproducing the restored pages

The source PDF assembles the University scans in reading order, preserving the
embedded JPEG streams without recompression. It is the preservation reference.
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
It is separate from the 84 reading views. The lower fragments are partial
because other leaves cover them; covered or missing passages are not recreated.
The physical origin of the exposed *Are You Washed* fragment is unverified.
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

Run commands from the repository root:

```bash
# Verify the distributed files against their recorded checksums.
python scripts/restore.py --verify

# Reconstruct lossless PNG masters under .build/masters/.
python scripts/restore.py --restore-only

# Reconstruct and encode AVIF pages under .build/pages/.
python scripts/restore.py

# Process selected reading-view numbers or choose an output directory.
python scripts/restore.py --only 4 6 7 64
python scripts/restore.py --output /tmp/restored-pages

python -m unittest discover -s tests
```

The runner verifies source inputs and reconstructed RGB fingerprints. The
recorded geometry makes image reconstruction reproducible; different codec
versions can produce different AVIF bytes. The distributed file hashes remain
the reference for verifying this release.

AVIF encoding uses **speed 0**, the encoder’s maximum-effort setting, at native
restored dimensions. Ordinary views use quality 35; views from PDF captures
1, 2, 26, 42 and 43 use quality 45 for fine markings and text. Gray images use
monochrome encoding; color images use 4:2:0 chroma. These lossy settings balance
detail and file size based on visual comparisons; they do not promise the
mathematically smallest possible files or replace the preserved PDF.
