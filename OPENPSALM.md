# OpenPsalm 3.0.0 private reader candidate

The original PDF, native AVIFs and restoration recipe remain unchanged.
`metadata/openpsalm-manifest.json` implements the v1 consumer contract in the
OpenPsalm `develop/3.0.0` branch. It describes 84 surviving scan views and eight
explicit absence markers; an absence marker does not assert a physical leaf
count and has no generated image. The cleaned PDF contains only the 84 surviving
views in their established order.

`metadata/entries.json` records 111 indexed appearances: 109 numbered entries
plus Watching You inside the front cover and the exposed Are You Washed in the
Blood fragment. Nineteen numbered titles in the printed index have no surviving
music scan. No. 107 is absent from both surviving music and the printed index;
its title and existence are not invented. The repeated No. 91 index mention is
not treated as another musical appearance. Repeated captures of Nos. 2 and 3
remain linked to their original single appearances. The index page itself is
not falsely mapped as musical content.

All entries currently have an explicit empty OpenPsalm work mapping. Titles alone
are not sufficient to link arrangements or translations. Reviewed mappings can
be added in a new manifest revision without changing any page or entry URL.
`metadata/index-review.json` records review scope and exceptions. Missing-source
positions are in `metadata/missing-content.json`.

The reader profile supplies AVIF and JPEG thumbnail/reading/native variants.
Native AVIF bytes reuse the existing reviewed preservation images. New responsive
images and the cleaned PDF derive independently from regenerated, fingerprint-
checked lossless PNGs. Every cleaned-PDF embedded image is checked against the
same recorded RGB fingerprint. Both PDFs and responsive images are reader-bundle
Release assets; lossless masters and unchanged originals are retained separately.
Toolchain/settings and binary inventory accompany the candidate release.

The consumer manifest binds the already accepted U.S. rights decision to the
original PDF hash. The owner confirmed an earliest instant of January 1, 2027,
midnight America/Chicago (06:00 UTC). State remains ready, with no release action.
The website announcement remains draft. Neither the date nor this branch makes
anything public; final review and explicit manual publication remain required.

## Reader metadata revision 2

The literal-heading audit is in `metadata/heading-review.json`. Entry titles
now retain visible heading capitalization and punctuation; the previous normalized
titles remain alternate search terms. Music and images are unchanged. Missing
headings use the printed index, and the clipped end of No. 12 remains explicit.
Stable book/page/entry IDs and all memberships are unchanged.
